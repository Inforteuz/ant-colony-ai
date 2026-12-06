import json

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend import code_change
from backend.app import create_app
from backend.security import hash_password

PASSWORD = "code-change-test-password"


def test_parser_accepts_complete_blocks_and_rejects_risky_paths():
    text = "Sarlavha\n<<<FILE src/a.py>>>\nprint(1)\n<<<END>>>\n<<<FILE new.md>>>\nhi\n<<<END>>>"
    summary, files = code_change.parse_proposal(text)
    assert summary == "Sarlavha" and [f[0] for f in files] == ["src/a.py", "new.md"]
    assert files[0][1] == "print(1)\n"
    assert code_change.parse_proposal("oddiy javob") is None
    for bad in (".github/workflows/x.yml", "../x", ".env", "/etc/passwd", "a//b"):
        with pytest.raises(ValueError):
            code_change.parse_proposal(f"t\n<<<FILE {bad}>>>\nx\n<<<END>>>")
    with pytest.raises(ValueError):
        code_change.parse_proposal(
            "t\n" + "<<<FILE a.py>>>\nx\n<<<END>>>\n<<<FILE a.py>>>\ny\n<<<END>>>"
        )


def test_pr_request_detection_and_path_extraction():
    assert code_change.PR_REQUEST.search("README.md ga o‘zgarish kiritib PR och")
    assert code_change.PR_REQUEST.search("pull request tayyorla")
    assert not code_change.PR_REQUEST.search("PR haqida nima deysan?")
    assert code_change.requested_paths("src/app.py va README.md ni o‘zgartir") == [
        "src/app.py",
        "README.md",
    ]


def test_approval_opens_draft_pull_request_without_touching_default_branch(tmp_path):
    calls = []

    def github(request):
        calls.append((request.method, request.url.path))
        path, method = request.url.path, request.method
        if path == "/repos/o/r" and method == "GET":
            return httpx.Response(200, json={"full_name": "o/r", "default_branch": "main"})
        if path == "/repos/o/r/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "abc"}})
        if path == "/repos/o/r/git/refs":
            body = json.loads(request.content)
            assert body["ref"].startswith("refs/heads/pixel-team/")
            return httpx.Response(201, json={})
        if path.startswith("/repos/o/r/contents/") and method == "GET":
            return httpx.Response(404, json={})
        if path.startswith("/repos/o/r/contents/") and method == "PUT":
            assert json.loads(request.content)["branch"].startswith("pixel-team/")
            return httpx.Response(201, json={})
        if path == "/repos/o/r/pulls":
            assert json.loads(request.content)["draft"] is True
            return httpx.Response(201, json={"html_url": "https://github.com/o/r/pull/9"})
        raise AssertionError((method, path))

    app = create_app(
        tmp_path,
        hash_password(PASSWORD),
        github_transport=httpx.MockTransport(github),
    )
    db = app.state.db
    key = Fernet((tmp_path / "provider.key").read_bytes())
    db.save_setting(
        "github:default",
        {"repository": "o/r", "encrypted_token": key.encrypt(b"tok").decode()},
    )
    with db.connect() as conn:
        proposal = code_change.save(
            conn, db, "default", "developer", "Sarlavha", [("a.txt", "x\n")]
        )
    with TestClient(app, base_url="http://127.0.0.1:8090") as client:
        token = client.post("/api/auth/login", json={"password": PASSWORD}).json()[
            "csrf_token"
        ]
        client.headers["X-CSRF-Token"] = token
        listed = client.get("/api/projects/default/proposals").json()
        assert listed[0]["files"] == ["a.txt"] and listed[0]["status"] == "proposed"
        result = client.post(f"/api/proposals/{proposal}/approve")
        assert result.json()["pr_url"] == "https://github.com/o/r/pull/9"
        assert client.post(f"/api/proposals/{proposal}/approve").status_code == 409
    assert ("PUT", "/repos/o/r/contents/a.txt") in calls
    assert not any(m == "PUT" and "heads/main" in p for m, p in calls)


def test_approval_without_token_keeps_proposal_pending(tmp_path):
    app = create_app(tmp_path, hash_password(PASSWORD))
    db = app.state.db
    db.save_setting("github:default", {"repository": "o/r"})
    with db.connect() as conn:
        proposal = code_change.save(conn, db, "default", "developer", "T", [("a.txt", "x\n")])
    with TestClient(app, base_url="http://127.0.0.1:8090") as client:
        client.headers["X-CSRF-Token"] = client.post(
            "/api/auth/login", json={"password": PASSWORD}
        ).json()["csrf_token"]
        assert client.post(f"/api/proposals/{proposal}/approve").status_code == 422
        assert client.get("/api/projects/default/proposals").json()[0]["status"] == "proposed"
        assert client.post(f"/api/proposals/{proposal}/reject").status_code == 200


def test_developer_reply_with_file_blocks_becomes_a_pending_proposal(tmp_path):
    seen = []

    def model(request):
        seen.append(json.loads(request.content))
        text = "Salom qo‘shildi\n<<<FILE hello.txt>>>\nsalom\n<<<END>>>"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 9},
            },
        )

    def github(request):
        return httpx.Response(404, json={})

    app = create_app(
        tmp_path,
        hash_password(PASSWORD),
        llm_transport=httpx.MockTransport(model),
        github_transport=httpx.MockTransport(github),
    )
    key = Fernet((tmp_path / "provider.key").read_bytes())
    app.state.db.save_setting(
        "provider", {"encrypted_key": key.encrypt(b"k").decode(), "model": "m"}
    )
    app.state.db.save_setting("github:default", {"repository": "o/r"})
    with TestClient(app, base_url="http://127.0.0.1:8090") as client:
        client.headers["X-CSRF-Token"] = client.post(
            "/api/auth/login", json={"password": PASSWORD}
        ).json()["csrf_token"]
        client.post(
            "/api/messages",
            json={"project_id": "default", "text": "@developer hello.txt yarat, PR och"},
        )
        import time

        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            listed = client.get("/api/projects/default/proposals").json()
            if listed:
                break
            time.sleep(0.05)
        assert listed[0]["files"] == ["hello.txt"] and listed[0]["status"] == "proposed"
        assert seen[0]["max_tokens"] == code_change.PR_OUTPUT_TOKENS
        assert any("<<<FILE" in m["content"] for m in seen[0]["messages"])

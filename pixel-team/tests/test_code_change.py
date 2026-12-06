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


def test_watchdog_reports_once_then_recovery():
    from backend import watchdog

    host = {
        "ram_total_gib": 8.0,
        "ram_available_gib": 0.3,
        "disk_total_gib": 100.0,
        "disk_available_gib": 50.0,
    }
    found = watchdog.problems(host, False)
    assert set(found) == {"ram", "health"}
    messages, state = watchdog.decide({}, found, 1000)
    assert len(messages) == 2
    assert watchdog.decide(state, found, 1100)[0] == []
    assert len(watchdog.decide(state, found, 1000 + watchdog.REPEAT_AFTER)[0]) == 2
    assert "me’yorga" in watchdog.decide(state, {}, 2000)[0][0]
    assert watchdog.problems({**host, "ram_available_gib": 4.0}, True) == {}


def test_telegram_tasdiq_and_rad_commands(tmp_path, monkeypatch):
    import asyncio
    import time

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")

    def github(request):
        p, m = request.url.path, request.method
        if p == "/repos/o/r":
            return httpx.Response(200, json={"full_name": "o/r", "default_branch": "main"})
        if p.endswith("/git/ref/heads/main"):
            return httpx.Response(200, json={"object": {"sha": "a"}})
        if m == "GET":
            return httpx.Response(404, json={})
        if p.endswith("/pulls"):
            return httpx.Response(201, json={"html_url": "https://github.com/o/r/pull/1"})
        return httpx.Response(201, json={})

    app = create_app(tmp_path, github_transport=httpx.MockTransport(github))
    bridge, db = app.state.telegram, app.state.db
    key = Fernet((tmp_path / "provider.key").read_bytes())
    db.save_setting(
        "github:default",
        {"repository": "o/r", "encrypted_token": key.encrypt(b"t").decode()},
    )
    with db.connect() as conn:
        code_change.save(conn, db, "default", "developer", "Birinchi", [("a.txt", "x\n")])
        code_change.save(conn, db, "default", "developer", "Ikkinchi", [("b.txt", "y\n")])

    def send(update_id, text):
        bridge.accept_updates(
            [
                {
                    "update_id": update_id,
                    "message": {
                        "chat": {"id": -700, "type": "group"},
                        "from": {"id": 123},
                        "date": int(time.time()),
                        "message_id": update_id,
                        "text": text,
                    },
                }
            ]
        )

    async def run():
        async with httpx.AsyncClient() as client:
            for n, text in ((1, "/tasdiq"), (2, "/rad")):
                send(n, text)
                with db.connect() as conn:
                    row = conn.execute(
                        "SELECT * FROM telegram_inbox WHERE message_id=?", (n,)
                    ).fetchone()
                await bridge.handle(client, dict(row))

    asyncio.run(run())
    with db.connect() as conn:
        statuses = {
            r["title"]: r["status"]
            for r in conn.execute("SELECT title,status FROM code_proposals")
        }
        notes = [r["text"] for r in conn.execute("SELECT text FROM telegram_outbox")]
    assert statuses == {"Birinchi": "rejected", "Ikkinchi": "opened"} or statuses == {
        "Birinchi": "opened",
        "Ikkinchi": "rejected",
    }
    assert any("pull/1" in n for n in notes) and any("Rad etildi" in n for n in notes)


def test_cut_off_chat_answer_is_retried_once_with_more_room(tmp_path):
    import time

    seen = []

    def model(request):
        body = json.loads(request.content)
        seen.append(body["max_tokens"])
        cut = len(seen) == 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "Hali tugamagan gap, davomi"},
                        "finish_reason": "length" if cut else "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 9},
            },
        )

    app = create_app(tmp_path, hash_password(PASSWORD), llm_transport=httpx.MockTransport(model))
    key = Fernet((tmp_path / "provider.key").read_bytes())
    app.state.db.save_setting(
        "provider", {"encrypted_key": key.encrypt(b"k").decode(), "model": "m"}
    )
    with TestClient(app, base_url="http://127.0.0.1:8090") as client:
        client.headers["X-CSRF-Token"] = client.post(
            "/api/auth/login", json={"password": PASSWORD}
        ).json()["csrf_token"]
        client.post("/api/messages", json={"project_id": "default", "text": "Salom"})
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and len(seen) < 2:
            time.sleep(0.05)
    assert len(seen) == 2 and seen[1] > seen[0]


def test_reply_to_another_bots_message_is_routed_by_its_quoted_words(tmp_path, monkeypatch):
    import time

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    app = create_app(tmp_path)
    bridge, db = app.state.telegram, app.state.db
    with db.connect() as conn:
        outbox = db.id()
        conn.execute(
            "INSERT INTO telegram_outbox VALUES (?,?,?,?,?,'sent',?,NULL)",
            (outbox, "devops", -700, 1, "Studio o‘lchoviga ko‘ra, RAM 7.57 GiB dan 2.60 GiB band", time.time()),
        )
    reply = {
        "reply_to_message": {
            "message_id": 999,
            "text": "Studio o'lchoviga ko'ra, RAM 7.57 GiB dan 2.60 GiB band (34%)",
        }
    }
    assert bridge.replied_agent(reply) == "devops"
    assert bridge.replied_agent({"reply_to_message": {"message_id": 5, "text": "Boshqa matn"}}) is None


def test_pull_request_turn_is_blocked_when_repository_is_not_connected(tmp_path):
    import time

    seen = []

    def model(request):
        seen.append(json.loads(request.content))
        text = "Tayyor.\n<<<FILE README.md>>>\nO'ylab topilgan\n<<<END>>>"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 9},
            },
        )

    app = create_app(tmp_path, hash_password(PASSWORD), llm_transport=httpx.MockTransport(model))
    key = Fernet((tmp_path / "provider.key").read_bytes())
    app.state.db.save_setting(
        "provider", {"encrypted_key": key.encrypt(b"k").decode(), "model": "m"}
    )
    with TestClient(app, base_url="http://127.0.0.1:8090") as client:
        client.headers["X-CSRF-Token"] = client.post(
            "/api/auth/login", json={"password": PASSWORD}
        ).json()["csrf_token"]
        client.post(
            "/api/messages",
            json={"project_id": "default", "text": "@developer README.md ni o'zgartirib PR och"},
        )
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and not seen:
            time.sleep(0.05)
        time.sleep(0.4)
        assert client.get("/api/projects/default/proposals").json() == []
    assert "Do NOT produce file blocks" in json.dumps(seen[0])


def test_file_requests_count_as_proposals_and_empty_repo_gets_first_commit(tmp_path):
    assert code_change.wants_pull_request("o'zing readme.md yarat")
    assert code_change.wants_pull_request("src/app.py ni o'zgartir")
    assert not code_change.wants_pull_request("Bugun ob-havo qanday?")
    calls = []

    def github(request):
        p, m = request.url.path, request.method
        calls.append((m, p))
        if p == "/repos/o/r" and m == "GET":
            return httpx.Response(200, json={"full_name": "o/r", "default_branch": "main"})
        if p.endswith("/git/ref/heads/main"):
            return httpx.Response(409, json={"message": "Git Repository is empty."})
        if m == "PUT":
            assert "branch" not in json.loads(request.content)
            return httpx.Response(201, json={})
        raise AssertionError((m, p))

    app = create_app(tmp_path, github_transport=httpx.MockTransport(github))
    db = app.state.db
    key = Fernet((tmp_path / "provider.key").read_bytes())
    db.save_setting(
        "github:default",
        {"repository": "o/r", "encrypted_token": key.encrypt(b"t").decode()},
    )
    import asyncio

    with db.connect() as conn:
        proposal = code_change.save(conn, db, "default", "developer", "README", [("README.md", "# x\n")])
    url = asyncio.run(code_change.approve(db, app.state.runtime.github, proposal))
    assert "github.com/o/r" in url and ("PUT", "/repos/o/r/contents/README.md") in calls


def test_reply_context_survives_when_another_bots_copy_arrives_first(tmp_path, monkeypatch):
    import time

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    app = create_app(tmp_path)
    bridge, db = app.state.telegram, app.state.db
    base = {
        "chat": {"id": -700, "type": "supergroup"},
        "from": {"id": 123},
        "date": int(time.time()),
        "message_id": 9,
        "text": "Kimlar bo'sh",
    }
    quoted = {"message_id": 4, "from": {"id": 1, "is_bot": True}, "text": "Shu yerdaman"}
    bridge.accept_updates([{"update_id": 1, "message": base}], "qa")
    bridge.accept_updates(
        [{"update_id": 2, "message": {**base, "reply_to_message": quoted}}], "supervisor"
    )
    with db.connect() as conn:
        rows = conn.execute("SELECT payload FROM telegram_inbox").fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0]["payload"])["reply_to_message"]["text"] == "Shu yerdaman"


def test_who_is_here_gets_a_local_roster_reply_without_a_model_call(tmp_path, monkeypatch):
    import asyncio
    import time

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    app = create_app(tmp_path)
    bridge, db = app.state.telegram, app.state.db
    bridge.accept_updates(
        [
            {
                "update_id": 1,
                "message": {
                    "chat": {"id": -700, "type": "group"},
                    "from": {"id": 123},
                    "date": int(time.time()),
                    "message_id": 5,
                    "text": "Hey, kim bor?",
                },
            }
        ]
    )

    async def run():
        async with httpx.AsyncClient() as client:
            with db.connect() as conn:
                row = dict(conn.execute("SELECT * FROM telegram_inbox").fetchone())
            await bridge.handle(client, row)

    asyncio.run(run())
    with db.connect() as conn:
        text = conn.execute("SELECT text FROM telegram_outbox").fetchone()["text"]
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert "Jamoa holati" in text and "Developer" in text

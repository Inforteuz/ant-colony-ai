import asyncio
import base64

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.security import hash_password


def test_project_github_connects_public_repo_and_keeps_credentials_out_of_agent_evidence(
    tmp_path,
):
    calls = []

    def upstream(request):
        assert request.method == "GET" and request.url.host == "api.github.com"
        path = request.url.path
        calls.append(path)
        if request.headers.get("Authorization") == "Bearer invalid":
            return httpx.Response(401, json={})
        if path.endswith("/commits"):
            return httpx.Response(
                200, json=[{"sha": "deadbeef", "commit": {"message": "Example commit"}}]
            )
        if path.endswith("/pulls"):
            return httpx.Response(200, json=[{"number": 1, "title": "Example PR"}])
        if path.endswith("/actions/runs"):
            return httpx.Response(
                200,
                json={
                    "workflow_runs": [
                        {"name": "CI", "head_branch": "main", "conclusion": "success"}
                    ]
                },
            )
        if path.endswith("/contents/README.md"):
            source = base64.b64encode(b"Example repository file").decode()
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "size": 23,
                    "encoding": "base64",
                    "content": source,
                },
            )
        assert path == "/repos/Inforteuz/pixel-agents-team"
        return httpx.Response(
            200,
            json={"full_name": "Inforteuz/pixel-agents-team", "default_branch": "main"},
        )

    password = "test-github-owner-password-44"
    app = create_app(
        tmp_path,
        hash_password(password),
        github_transport=httpx.MockTransport(upstream),
    )
    client = TestClient(app, base_url="http://127.0.0.1:8090")
    url = "/api/projects/default/github"
    assert client.get(url).status_code == 401
    auth = client.post("/api/auth/login", json={"password": password}).json()
    client.headers["X-CSRF-Token"] = auth["csrf_token"]
    repo = {"repository": "Inforteuz/pixel-agents-team"}
    assert client.put(url, json={**repo, "token": "invalid"}).status_code == 422
    assert client.get(url).json() is None
    assert client.put(url, json=repo).json() == {**repo, "authenticated": False}
    snapshot = client.get(url).json()
    assert snapshot["branch"] == "main" and snapshot["ci"]["state"] == "success"
    assert snapshot["commits"][0]["sha"] == "deadbeef"
    before = len(calls)
    github = app.state.runtime.github
    evidence = asyncio.run(github.evidence("default", "GitHub fayl: README.md"))
    assert "Example repository file" in evidence and "invalid" not in evidence
    assert len(calls) == before + 1
    assert asyncio.run(github.evidence("other", "GitHub repo holati")).startswith(
        "No GitHub repository"
    )
    assert asyncio.run(github.evidence("default", "Oddiy savol")) == ""

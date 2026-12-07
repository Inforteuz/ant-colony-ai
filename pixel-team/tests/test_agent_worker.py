import json
import time

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from agent.worker import create_worker
from backend.app import create_app
from backend.security import hash_password
from tests_support import tarball

PASSWORD = "agent-worker-test-password"


def agent(workdir, prompt, key):
    assert key == "model-key" and "Task from the owner" in prompt
    (workdir / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (workdir / ".env").write_text("SECRET=1\n")
    (workdir / "leak").symlink_to("/etc/passwd")
    return {"exit_code": 0, "result": "Tuzatdim.", "requests": 3, "tokens": 1200}


def test_task_runs_and_only_safe_changed_files_become_a_pending_proposal(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("backend.coder.POLL_SECONDS", 0.05)
    worker = create_worker(tmp_path / "work", runner=agent, own=lambda *_: None)
    archive = tarball({"r-1/calc.py": b"def add(a, b):\n    return a - b\n", "r-1/keep.txt": b"x"})

    def github(request):
        if request.url.path == "/repos/o/r/tarball":
            return httpx.Response(302, headers={"location": "https://codeload.github.com/o/r"})
        return httpx.Response(200, content=archive)

    with TestClient(worker) as broker:

        def forward(request):
            response = broker.request(
                request.method, request.url.path, content=request.content, headers=request.headers
            )
            return httpx.Response(response.status_code, content=response.content)

        app = create_app(
            tmp_path / "studio",
            hash_password(PASSWORD),
            github_transport=httpx.MockTransport(github),
            agent_transport=httpx.MockTransport(forward),
        )
        key = Fernet((tmp_path / "studio/provider.key").read_bytes())
        db = app.state.db
        db.save_setting("provider", {"encrypted_key": key.encrypt(b"model-key").decode(), "model": "m"})
        db.save_setting("github:default", {"repository": "o/r"})
        with TestClient(app, base_url="http://127.0.0.1:8090") as client:
            client.headers["X-CSRF-Token"] = client.post(
                "/api/auth/login", json={"password": PASSWORD}
            ).json()["csrf_token"]
            client.post(
                "/api/messages",
                json={"project_id": "default", "text": "@developer /kod add funksiyasini tuzat"},
            )
            deadline = time.monotonic() + 5
            proposals = []
            while time.monotonic() < deadline and not proposals:
                time.sleep(0.05)
                proposals = client.get("/api/projects/default/proposals").json()
            time.sleep(0.2)
            replies = [
                m["text"]
                for m in client.get("/api/studio").json()["messages"]
                if m["sender"] == "developer"
            ]
    assert proposals[0]["files"] == ["calc.py"] and proposals[0]["status"] == "proposed"
    assert "Tuzatdim." in replies[-1] and "leak" not in json.dumps(proposals)
    assert ".env" in replies[-1]  # reported as not included
    assert list((tmp_path / "work").iterdir()) == []


def test_every_agent_report_keeps_the_inbox_link_for_correct_reply_quoting(tmp_path):
    import asyncio

    app = create_app(tmp_path, hash_password(PASSWORD))
    db, runtime = app.state.db, app.state.runtime

    class Done:
        configured = True
        running = set()

        def admit(self, db):
            return True

        async def run(self, db, github, project, prompt, key, report):
            await report("Hisobot")

    runtime.coder = Done()
    key = Fernet((tmp_path / "provider.key").read_bytes())
    db.save_setting("provider", {"encrypted_key": key.encrypt(b"k").decode(), "model": "m"})
    with db.connect() as conn:
        conn.execute("INSERT INTO messages VALUES ('m1','default','owner','/kod ish',1)")
        conn.execute(
            "INSERT INTO telegram_inbox(bot_id,update_id,payload,status,created_at,chat_id,message_id) "
            "VALUES ('1',1,'{}','done',1,-700,5)"
        )
        runtime.queue(conn, "default", "developer", "message", "m1", allow_unconfigured=True)
        job = dict(conn.execute("SELECT * FROM jobs").fetchone())
        conn.execute("INSERT INTO telegram_routes VALUES (?,?,?,NULL,NULL)", (job["id"], -700, 5))
        conn.execute("INSERT INTO telegram_job_sources VALUES (?,1)", (job["id"],))

    async def run():
        assert runtime.start_coder(job)
        await asyncio.gather(*list(runtime.coder.running))

    asyncio.run(run())
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT o.text,d.inbox_id FROM telegram_outbox o "
            "LEFT JOIN telegram_delivery_context d ON d.outbox_id=o.id"
        ).fetchall()
    assert len(rows) == 2 and all(row["inbox_id"] == 1 for row in rows)

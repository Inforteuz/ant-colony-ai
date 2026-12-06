import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.runner_service import create_runner
from backend.security import hash_password


def test_owner_approval_runs_registered_pipeline_and_serves_sandboxed_preview(tmp_path):
    demo = str(Path(__file__).resolve().parents[1] / "deploy/demo_site.py")
    manifest = {
        "projects": {
            "default": {
                "name": "Staging",
                "preview": True,
                "actions": {
                    action: {
                        "title": action,
                        "role": role,
                        "argv": [sys.executable, demo, action],
                        "accepts_source": action == "prepare",
                    }
                    for action, role in (
                        ("prepare", "developer"),
                        ("test", "qa"),
                        ("build", "devops"),
                        ("publish", "devops"),
                        ("rollback", "devops"),
                    )
                },
            }
        }
    }
    runner = create_runner(manifest, tmp_path / "runner", timeout=5)
    password = "runner-test-password-long"
    url = "/api/projects/default/runner"
    with TestClient(runner) as broker:

        def forward(req):
            response = broker.request(
                req.method, req.url.path, content=req.content, headers=req.headers
            )
            return httpx.Response(
                response.status_code, content=response.content, headers=response.headers
            )

        adapter = httpx.MockTransport(forward)
        app = create_app(
            tmp_path / "studio", hash_password(password), runner_transport=adapter
        )
        with TestClient(app, base_url="http://127.0.0.1:8090") as owner:
            payload = {"action": "prepare", "request_id": str(uuid4())}
            assert owner.post(url + "/runs", json=payload).status_code == 401
            csrf = owner.post("/api/auth/login", json={"password": password}).json()[
                "csrf_token"
            ]
            assert owner.post(url + "/runs", json=payload).status_code == 403
            owner.headers["X-CSRF-Token"] = csrf
            assert (
                owner.post(url + "/runs", json={**payload, "argv": ["ls"]}).status_code
                == 422
            )
            assert (
                owner.post(
                    url + "/runs", json={**payload, "action": "shell"}
                ).status_code
                == 422
            )
            other = owner.post("/api/projects", json={"name": "Other"}).json()["id"]
            assert (
                owner.post(
                    f"/api/projects/{other}/runner/runs", json=payload
                ).status_code
                == 404
            )
            assert owner.get(url + "/preview").status_code == 404

            def run(action, source=None, request_id=None):
                key = request_id or str(uuid4())
                result = owner.post(
                    url + "/runs",
                    json={"action": action, "request_id": key, "source": source},
                )
                assert result.status_code == 202, result.text
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    row = next(
                        r for r in owner.get(url).json()["runs"] if r["id"] == key
                    )
                    if row["status"] != "running":
                        return row
                    time.sleep(0.025)
                raise AssertionError("Runner did not finish")

            assert run("prepare", "<script>alert(1)</script>")["status"] == "failed"
            assert (
                run("prepare", request_id=payload["request_id"])["role"] == "developer"
            )
            assert run("prepare", request_id=payload["request_id"])["status"] == "done"
            assert (
                owner.post(
                    url + "/runs", json={**payload, "action": "test"}
                ).status_code
                == 409
            )
            assert run("build")["status"] == "failed"
            assert run("test")["role"] == "qa"
            assert run("build")["status"] == "done"
            assert run("publish")["role"] == "devops"
            preview = owner.get(url + "/preview")
            assert "Staging ishlayapti" in preview.text
            assert (
                "sandbox; default-src 'none'"
                in preview.headers["Content-Security-Policy"]
            )
            draft = "<html><head><title>Updated</title></head><body><h1>Updated</h1></body></html>"
            assert run("prepare", draft)["status"] == "done"
            assert run("publish")["status"] == "failed"
            for step in ("test", "build", "publish"):
                assert run(step)["status"] == "done"
            assert "Updated" in owner.get(url + "/preview").text
            assert run("rollback")["status"] == "done"
            assert "Staging ishlayapti" in owner.get(url + "/preview").text


def make_tarball(entries):
    import io
    import tarfile

    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, content in entries.items():
            info = tarfile.TarInfo(name)
            if content is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                archive.addfile(info)
                continue
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return output.getvalue()


def check_manifest(script):
    return {
        "projects": {
            "default": {
                "name": "Checks",
                "actions": {
                    "pytest": {
                        "title": "Testlar",
                        "role": "qa",
                        "argv": [sys.executable, "-I", script],
                        "in_repo": True,
                        "auto": True,
                    }
                },
            }
        }
    }


def test_repo_snapshot_is_extracted_safely_and_auto_check_reports_output(tmp_path):
    import asyncio

    from backend.runner import RunnerClient

    script = tmp_path / "check.py"
    script.write_text("import sys;print(open('README.md').read());sys.exit(3)")
    runner = create_runner(check_manifest(str(script)), tmp_path / "state", timeout=5)
    with TestClient(runner) as broker:

        def forward(req):
            response = broker.request(
                req.method, req.url.path, content=req.content, headers=req.headers
            )
            return httpx.Response(response.status_code, content=response.content)

        client = RunnerClient("", httpx.MockTransport(forward))
        hostile = make_tarball({"repo-1/../../escape.txt": b"x"})
        assert broker.post("/projects/default/workspace", content=hostile).status_code == 422
        good = make_tarball(
            {"repo-1/README.md": b"salom repo", "repo-1/link": None}
        )
        assert broker.post("/projects/default/workspace", content=good).json() == {
            "files": 1
        }
        assert not (tmp_path / "state/projects/default/repo/link").exists()
        assert not (tmp_path / "state/projects/escape.txt").exists()
        result = asyncio.run(client.check("default", "qa", good))
        assert "failed, exit 3" in result and "salom repo" in result
        assert asyncio.run(client.check("default", "devops")) == ""

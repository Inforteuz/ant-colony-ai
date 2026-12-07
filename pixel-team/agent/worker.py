"""Local service that runs one sandboxed coding task at a time.

It listens on a Unix socket reachable only by the Studio account. Studio sends a
repository snapshot, the task and the model key; the GitHub token stays in Studio.
The key goes straight to the proxy's stdin and is never stored.
"""

import asyncio
import base64
import hashlib
import os
import shutil
import stat
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from backend.code_change import safe_path
from backend.runner_service import extract_snapshot

from .sandbox import run_task

IGNORED = {".git", "__pycache__", "node_modules", ".pytest_cache", "dist", "build"}
MAX_CHANGED = 20
MAX_CHANGED_CHARS = 100_000
SANDBOX_UID = 1000
INSTRUCTIONS = (
    "You are working alone in a copy of the owner's repository at /work. There is no internet, "
    "so do not install packages. Make the smallest complete change for the task, run the existing "
    "tests if any can run, and do not touch .github, .env or secrets. If the task is impossible here, "
    "change nothing and explain why. End with a short report in Uzbek (Latin script): what you "
    "changed, how you checked it, and anything you could not verify.\n\nTask from the owner:\n"
)


class TaskInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=6000)
    archive: str = Field(max_length=4_100_000)
    key: str = Field(min_length=1, max_length=500)


def read_files(root):
    """Regular files only. A link created by the agent is never followed."""
    found = {}
    for directory, names, files in os.walk(root, followlinks=False):
        names[:] = [n for n in names if n not in IGNORED]
        for name in files:
            path = Path(directory) / name
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CHANGED_CHARS * 4:
                continue
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as stream:
                found[path.relative_to(root).as_posix()] = stream.read()
    return found


def changed_files(before, after):
    files, skipped = [], []
    for name, content in sorted(after.items()):
        if before.get(name) == hashlib.sha256(content).hexdigest():
            continue
        try:
            text = content.decode("utf-8")
            safe_path(name)
        except (UnicodeDecodeError, ValueError):
            skipped.append(name)
            continue
        if len(files) >= MAX_CHANGED or len(text) > MAX_CHANGED_CHARS:
            skipped.append(name)
            continue
        files.append([name, text])
    skipped += [f"{name} (o‘chirilgan)" for name in sorted(set(before) - set(after))]
    return files, skipped


def create_worker(state_dir, *, runner=run_task, own=os.chown):
    state_dir = Path(state_dir)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    tasks = {}
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def execute(task_id, payload, workdir, before):
        try:
            outcome = runner(workdir, INSTRUCTIONS + payload.prompt, payload.key)
            files, skipped = changed_files(before, read_files(workdir))
            tasks[task_id] = {
                "status": "done" if outcome["exit_code"] == 0 else "failed",
                "report": outcome["result"],
                "files": files,
                "skipped": skipped[:20],
                "requests": outcome.get("requests", 0),
                "tokens": outcome.get("tokens", 0),
            }
        except Exception:  # the caller must always get a final state
            tasks[task_id] = {"status": "failed", "report": "", "files": [], "skipped": []}
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    @app.post("/tasks", status_code=202)
    async def submit(payload: TaskInput):
        if any(t["status"] == "running" for t in tasks.values()):
            raise HTTPException(409, "Agent boshqa vazifa ustida ishlayapti")
        task_id = uuid.uuid4().hex
        workdir = state_dir / task_id
        workdir.mkdir(mode=0o700)
        try:
            extract_snapshot(base64.b64decode(payload.archive, validate=True), workdir) if payload.archive else None
        except ValueError:
            shutil.rmtree(workdir, ignore_errors=True)
            raise HTTPException(422, "Repo arxivi xavfsiz emas yoki juda katta") from None
        before = {
            name: hashlib.sha256(content).hexdigest()
            for name, content in read_files(workdir).items()
        }
        for directory, names, files in os.walk(workdir):
            for name in [".", *names, *files]:
                own(os.path.join(directory, name), SANDBOX_UID, SANDBOX_UID)
        tasks[task_id] = {"status": "running"}
        while len(tasks) > 20:
            tasks.pop(next(iter(tasks)))
        asyncio.get_running_loop().run_in_executor(
            None, execute, task_id, payload, workdir, before
        )
        return {"id": task_id}

    @app.get("/tasks/{task_id}")
    async def status(task_id: str):
        if task_id not in tasks:
            raise HTTPException(404, "Vazifa topilmadi")
        return tasks[task_id]

    return app


def production():
    return create_worker(os.getenv("PIXEL_AGENT_STATE", "/srv/pixel-agent/work"))

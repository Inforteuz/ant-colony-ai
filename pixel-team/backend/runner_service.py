"""Run administrator-registered commands as the dedicated Linux account."""

import asyncio
import hashlib
import json
import os
import io
import shlex
import shutil
import signal
import sqlite3
import tarfile
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .runner import ACTION_ID, RunInput

LOG_LIMIT = 12_000
PREVIEW_LIMIT = 64_000
PROJECT_ID = r"^[a-zA-Z0-9_-]{1,64}$"
ARCHIVE_LIMIT = 3_000_000
EXTRACTED_LIMIT = 20_000_000
FILE_LIMIT = 2_000_000
FILE_COUNT_LIMIT = 3000


class Action(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    role: Literal["developer", "qa", "devops", "security"]
    argv: list[str] = Field(min_length=1, max_length=16)
    accepts_source: bool = False
    # Run inside the synchronized repository snapshot instead of the bare workspace.
    in_repo: bool = False
    # Agents may start this fixed, read-only action when the owner asks them to.
    auto: bool = False


def extract_snapshot(data, target):
    """Unpack a GitHub tarball: regular files only, strictly inside target."""
    files = total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive:
                parts = [p for p in member.name.split("/")[1:] if p]
                if not parts:
                    continue
                if member.name.startswith("/") or any(p in {".", ".."} for p in parts):
                    raise ValueError("path")
                if not (member.isdir() or member.isfile()):
                    continue  # links and devices are never extracted
                path = target.joinpath(*parts)
                if not path.resolve().is_relative_to(target.resolve()):
                    raise ValueError("path")
                if member.isdir():
                    path.mkdir(mode=0o700, parents=True, exist_ok=True)
                    continue
                files += 1
                total += member.size
                if (
                    files > FILE_COUNT_LIMIT
                    or member.size > FILE_LIMIT
                    or total > EXTRACTED_LIMIT
                ):
                    raise ValueError("limit")
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                content = archive.extractfile(member).read(FILE_LIMIT + 1)
                if len(content) != member.size:
                    raise ValueError("size")
                path.write_bytes(content)
                path.chmod(0o700 if member.mode & 0o100 else 0o600)
    except (tarfile.TarError, OSError, EOFError) as error:
        raise ValueError("archive") from error
    return files


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    preview: bool = False
    actions: dict[Annotated[str, Field(pattern=ACTION_ID)], Action]


class Configuration(BaseModel):
    projects: dict[Annotated[str, Field(pattern=PROJECT_ID)], Project]


async def run_command(action, directory, source, timeout):
    try:
        child = await asyncio.create_subprocess_exec(
            *action.argv,
            cwd=directory,
            env={
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
            stdin=asyncio.subprocess.PIPE
            if source is not None
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
    except (OSError, ValueError):
        return (
            "failed",
            None,
            "Buyruq boshlanmadi. Runner konfiguratsiyasini tekshiring.",
        )
    output = bytearray()

    async def read_output():
        while chunk := await child.stdout.read(4096):
            output.extend(chunk[: max(0, LOG_LIMIT - len(output))])
        return await child.wait()

    async def write_input():
        if child.stdin is not None:
            try:
                child.stdin.write(source.encode("utf-8"))
                await child.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                child.stdin.close()

    async def communicate():
        await write_input()
        return await read_output()

    async def stop():
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await child.communicate()

    try:
        code = await asyncio.wait_for(communicate(), timeout)
        return (
            "done" if code == 0 else "failed",
            code,
            output.decode("utf-8", "replace"),
        )
    except TimeoutError:
        await stop()
        return (
            "failed",
            None,
            output.decode("utf-8", "replace") + "\nBuyruq vaqti tugadi.",
        )
    except asyncio.CancelledError:
        await stop()
        raise


def create_runner(config, state_dir, *, timeout=45):
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_dir = state_dir.resolve()
    config = Configuration.model_validate(config)
    workspaces = {}
    for project_id, project in config.projects.items():
        work = state_dir / "projects" / project_id
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        if work.resolve() != work.absolute() or any(
            not Path(action.argv[0]).is_absolute()
            for action in project.actions.values()
        ):
            raise ValueError(
                "Runner requires real workspace paths and absolute executables"
            )
        workspaces[project_id] = work

    def connect():
        db = sqlite3.connect(state_dir / "runs.sqlite3")
        db.row_factory = sqlite3.Row
        return db

    with closing(connect()) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS runs(
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL, action TEXT NOT NULL,
                role TEXT NOT NULL, command TEXT NOT NULL, source_hash TEXT NOT NULL,
                status TEXT NOT NULL, log TEXT NOT NULL DEFAULT '', exit_code INTEGER,
                created_at REAL NOT NULL, finished_at REAL
            )
        """)
        db.execute(
            "CREATE INDEX IF NOT EXISTS runs_project ON runs(project_id, created_at)"
        )

    active = None

    def finish(run_id, status, code, log):
        with closing(connect()) as db, db:
            db.execute(
                "UPDATE runs SET status=?,exit_code=?,log=?,finished_at=? WHERE id=?",
                (status, code, log, time.time(), run_id),
            )

    @asynccontextmanager
    async def lifespan(app):
        with closing(connect()) as db, db:
            db.execute(
                "UPDATE runs SET status='interrupted', finished_at=? WHERE status='running'",
                (time.time(),),
            )
        try:
            yield
        finally:
            if active and not active.done():
                active.cancel()
                await asyncio.gather(active, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def project_for(project_id):
        project = config.projects.get(project_id)
        if not project:
            raise HTTPException(404, "Bu loyiha uchun runner biriktirilmagan")
        return project

    def preview_file(project_id):
        return workspaces[project_id] / "preview" / "index.html"

    @app.get("/projects/{project_id}")
    def snapshot(project_id: str):
        project = project_for(project_id)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT id,action,role,command,status,log,exit_code,created_at,finished_at "
                "FROM runs WHERE project_id=? ORDER BY created_at DESC LIMIT 20",
                (project_id,),
            ).fetchall()
        return {
            "name": project.name,
            "preview": project.preview and preview_file(project_id).is_file(),
            "actions": [
                {
                    "id": key,
                    "role": action.role,
                    "title": action.title,
                    "accepts_source": action.accepts_source,
                    "auto": action.auto,
                }
                for key, action in project.actions.items()
            ],
            "runs": [dict(row) for row in rows],
        }

    @app.post("/projects/{project_id}/workspace")
    async def sync_workspace(project_id: str, request: Request):
        project_for(project_id)
        if active and not active.done():
            raise HTTPException(409, "Runner boshqa ishni bajaryapti")
        data = await request.body()
        if not data or len(data) > ARCHIVE_LIMIT:
            raise HTTPException(422, "Repo arxivi hajmi noto‘g‘ri")
        staging = workspaces[project_id] / "repo.new"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(mode=0o700)
        try:
            count = extract_snapshot(data, staging)
        except ValueError:
            shutil.rmtree(staging, ignore_errors=True)
            raise HTTPException(422, "Repo arxivi xavfsiz emas yoki juda katta") from None
        final = workspaces[project_id] / "repo"
        shutil.rmtree(final, ignore_errors=True)
        staging.rename(final)
        return {"files": count}

    @app.post("/projects/{project_id}/runs", status_code=202)
    async def submit(project_id: str, payload: RunInput):
        nonlocal active
        project = project_for(project_id)
        action = project.actions.get(payload.action)
        if action is None or (payload.source is not None and not action.accepts_source):
            raise HTTPException(422, "Bu runner amali ruxsat etilmagan")
        run_id = str(payload.request_id)
        source_hash = hashlib.sha256((payload.source or "").encode()).hexdigest()
        with closing(connect()) as db, db:
            previous = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if previous:
                if (project_id, payload.action, source_hash) != tuple(
                    previous[k] for k in ("project_id", "action", "source_hash")
                ):
                    raise HTTPException(409, "So‘rov identifikatori band")
                return {"id": run_id}
            if active and not active.done():
                raise HTTPException(409, "Runner boshqa ishni bajaryapti")
            db.execute(
                "INSERT INTO runs(id,project_id,action,role,command,source_hash,status,created_at) "
                "VALUES (?,?,?,?,?,?,'running',?)",
                (
                    run_id,
                    project_id,
                    payload.action,
                    action.role,
                    shlex.join(action.argv),
                    source_hash,
                    time.time(),
                ),
            )
            db.execute(
                "DELETE FROM runs WHERE project_id=? AND id IN "
                "(SELECT id FROM runs WHERE project_id=? ORDER BY created_at DESC LIMIT -1 OFFSET 100)",
                (project_id, project_id),
            )

        async def execute():
            try:
                directory = workspaces[project_id]
                if action.in_repo:
                    directory = directory / "repo"
                    if not directory.is_dir():
                        finish(
                            run_id,
                            "failed",
                            None,
                            "Repo nusxasi hali yuklanmagan. GitHub ulanishini tekshiring.",
                        )
                        return
                finish(
                    run_id,
                    *await run_command(action, directory, payload.source, timeout),
                )
            except asyncio.CancelledError:
                finish(run_id, "interrupted", None, "Runner qayta ishga tushdi.")
                raise
            except (OSError, UnicodeError):
                finish(run_id, "failed", None, "Runner buyruq natijasini o‘qiy olmadi.")

        active = asyncio.create_task(execute())
        return {"id": run_id}

    @app.get("/projects/{project_id}/preview")
    def preview(project_id: str):
        project = project_for(project_id)
        path = preview_file(project_id)
        if not project.preview or not path.resolve().is_relative_to(
            workspaces[project_id]
        ):
            raise HTTPException(404, "Ko‘rib chiqish sahifasi mavjud emas")
        try:
            with path.open("rb") as stream:
                content = stream.read(PREVIEW_LIMIT + 1)
        except OSError:
            raise HTTPException(404, "Ko‘rib chiqish sahifasi hali chiqmagan") from None
        if len(content) > PREVIEW_LIMIT:
            raise HTTPException(422, "Ko‘rib chiqish fayli hajm limitidan oshdi")
        return HTMLResponse(content)

    return app


def production_runner():
    manifest = Path(os.environ["PIXEL_RUNNER_CONFIG"])
    state = Path(os.environ["PIXEL_RUNNER_STATE"])
    return create_runner(json.loads(manifest.read_text(encoding="utf-8")), state)

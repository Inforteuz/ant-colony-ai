"""Pixel Team API. No imports, runtime state or tooling from Ant Colony."""

import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import Database
from .llm_runtime import TextRuntime, DEFAULT_LIMITS
from .security import AuthStore, OwnerAccessMiddleware, SecuritySettings, auth_router

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class MessageInput(BaseModel):
    project_id: str
    text: str = Field(min_length=1, max_length=6000)


class TaskInput(BaseModel):
    project_id: str
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=6000)
    agent_id: str = "developer"


class AgentInput(BaseModel):
    model: str = Field(default="", max_length=160)
    persona: str = Field(default="", max_length=2000)
    enabled: bool = True


class ProviderInput(BaseModel):
    api_key: str = Field(default="", max_length=2000)
    model: str = Field(min_length=1, max_length=160)


class LimitsInput(BaseModel):
    paid_calls_enabled: bool = True
    monthly_call_limit: int = Field(default=100, ge=1, le=10000)
    monthly_token_limit: int = Field(default=250000, ge=1000, le=10000000)
    max_output_tokens: int = Field(default=512, ge=64, le=4096)


def create_app(data_dir=None, password_hash=None, llm_transport=None):
    data = Path(data_dir or os.getenv("PIXEL_DATA_DIR", str(ROOT / "data")))
    db = Database(data / "team.sqlite3")
    auth = AuthStore(data / "auth.sqlite3")
    settings = SecuritySettings(
        password_hash=password_hash
        if password_hash is not None
        else os.getenv("PIXEL_ADMIN_PASSWORD_HASH", ""),
        public_url=os.getenv("APP_PUBLIC_URL", "http://127.0.0.1:8090"),
        production=os.getenv("APP_ENV", "development") == "production",
    )

    @asynccontextmanager
    async def lifespan(app):
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="Pixel Team", version="0.3.0", lifespan=lifespan)
    app.state.db = db
    app.include_router(auth_router(settings, auth, ROOT / "web/dist"))
    app.add_middleware(OwnerAccessMiddleware, settings=settings, store=auth)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "127.0.0.1",
            "localhost",
            urlsplit(settings.public_url).hostname or "localhost",
        ],
    )

    def project_exists(project_id):
        with db.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM projects WHERE id=?", (project_id,)
            ).fetchone():
                raise HTTPException(404, "Loyiha topilmadi")

    # Initialize once before concurrent requests can save provider settings.
    key_file = data / "provider.key"
    if not key_file.exists():
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(Fernet.generate_key())
    provider_cipher = Fernet(key_file.read_bytes())
    runtime = TextRuntime(
        db,
        provider_cipher,
        llm_transport,
        deployment={
            "environment": os.getenv("APP_ENV", "development"),
            "public_url": settings.public_url,
            "server_host": os.getenv("PIXEL_SERVER_HOST", ""),
            "server_ip": os.getenv("PIXEL_SERVER_IP", ""),
        },
    )
    app.state.runtime = runtime
    app.router.routes[:] = [
        route
        for route in app.router.routes
        if getattr(route, "path", None) != "/health/ready"
    ]

    @app.get("/health/ready")
    def ready():
        try:
            with db.connect() as conn:
                conn.execute("SELECT 1 FROM jobs LIMIT 1")
            with auth.connect() as conn:
                conn.execute("SELECT 1 FROM auth_sessions LIMIT 1")
            healthy = (
                bool(settings.password_hash)
                and runtime.worker is not None
                and not runtime.worker.done()
            )
        except Exception:
            healthy = False
        return JSONResponse(
            {"status": "ready" if healthy else "not_ready"}, 200 if healthy else 503
        )

    @app.get("/api/studio")
    def studio(project_id: str = "default"):
        project_exists(project_id)
        snapshot = db.snapshot(project_id)
        provider = db.setting("provider", {})
        return {
            **snapshot,
            "integrations": {
                "provider": bool(provider.get("encrypted_key")),
                "model": provider.get("model", ""),
                "telegram": False,
                "github": False,
                "executor": runtime.enabled(),
            },
            "usage": runtime.usage(),
            "limits": runtime.limits(),
            "runtime": runtime.deployment_info(),
            "version": "0.3.0",
        }

    @app.post("/api/projects", status_code=201)
    def create_project(payload: ProjectInput):
        name = payload.name.strip()
        if not name:
            raise HTTPException(422, "Loyiha nomini yozing")
        project_id = db.id()
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO projects VALUES (?,?,?)", (project_id, name, time.time())
            )
            db.event(
                conn, "project_created", f"“{name}” loyihasi yaratildi.", project_id
            )
        return {"id": project_id, "name": name}

    @app.post("/api/messages", status_code=201)
    def message(payload: MessageInput):
        project_exists(payload.project_id)
        text = payload.text.strip()
        if not text:
            raise HTTPException(422, "Xabar bo‘sh bo‘lishi mumkin emas")
        mention = re.match(r"^@(supervisor|developer|qa|devops|security)\b", text, re.I)
        agent_id = mention.group(1).lower() if mention else "supervisor"
        message_id = db.id()
        with db.connect() as conn:
            agent = conn.execute(
                "SELECT enabled FROM agents WHERE id=?", (agent_id,)
            ).fetchone()
            if not agent["enabled"]:
                raise HTTPException(409, "Bu agent pauzada. Avval agentni yoqing.")
            conn.execute(
                "INSERT INTO messages VALUES (?,?,?,?,?)",
                (message_id, payload.project_id, "owner", text, time.time()),
            )
            db.event(
                conn,
                "message_saved",
                "Jamoa chatiga yangi xabar yozildi.",
                payload.project_id,
            )
            queued = runtime.queue(
                conn, payload.project_id, agent_id, "message", message_id
            )
        return {
            "id": message_id,
            "saved": True,
            "execution_started": False,
            "queued": queued,
        }

    @app.post("/api/tasks", status_code=201)
    def task(payload: TaskInput):
        project_exists(payload.project_id)
        title = payload.title.strip()
        if not title:
            raise HTTPException(422, "Vazifa nomini yozing")
        with db.connect() as conn:
            agent = conn.execute(
                "SELECT enabled FROM agents WHERE id=?", (payload.agent_id,)
            ).fetchone()
            if not agent:
                raise HTTPException(422, "Agent topilmadi")
            if not agent["enabled"]:
                raise HTTPException(409, "Bu agent pauzada. Avval agentni yoqing.")
            task_id = db.id()
            conn.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
                (
                    task_id,
                    payload.project_id,
                    title,
                    payload.description,
                    payload.agent_id,
                    "new",
                    time.time(),
                    time.time(),
                ),
            )
            db.event(
                conn,
                "task_created",
                f"“{title}” navbatga qo‘shildi.",
                payload.project_id,
            )
            queued = runtime.queue(
                conn, payload.project_id, payload.agent_id, "task", task_id
            )
        return {
            "id": task_id,
            "status": "new",
            "execution_started": False,
            "queued": queued,
        }

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str):
        with db.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise HTTPException(404, "Vazifa topilmadi")
            if task["status"] == "cancelled":
                return {"status": "cancelled"}
            conn.execute(
                "UPDATE tasks SET status=?,updated_at=? WHERE id=?",
                ("cancelled", time.time(), task_id),
            )
            db.event(
                conn,
                "task_cancelled",
                f"“{task['title']}” bekor qilindi.",
                task["project_id"],
            )
        runtime.cancel_task(task_id)
        return {"status": "cancelled"}

    @app.post("/api/limits")
    def update_limits(payload: LimitsInput):
        db.save_setting("limits", payload.model_dump())
        with db.connect() as conn:
            db.event(conn, "limits_updated", "AI chaqiruv limitlari yangilandi.")
            if payload.paid_calls_enabled:
                conn.execute(
                    "UPDATE jobs SET status='queued',error_code=NULL,updated_at=? WHERE status='paused' AND error_code='calls_paused'",
                    (time.time(),),
                )
        return {"saved": True}

    @app.post("/api/tasks/{task_id}/run")
    def retry_task(task_id: str):
        if not runtime.enabled():
            raise HTTPException(
                409, "AI provayderi ulanmagan yoki chaqiruvlar to‘xtatilgan"
            )
        with db.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise HTTPException(404, "Vazifa topilmadi")
            if task["status"] not in ("new", "paused", "error"):
                raise HTTPException(409, "Bu vazifani hozir qayta boshlash mumkin emas")
            runtime.queue(conn, task["project_id"], task["agent_id"], "task", task_id)
            conn.execute(
                "UPDATE jobs SET status='queued',error_code=NULL,updated_at=? WHERE source_kind='task' AND reference_id=? AND status IN ('paused','failed')",
                (time.time(), task_id),
            )
            conn.execute(
                "UPDATE tasks SET status='new',updated_at=? WHERE id=?",
                (time.time(), task_id),
            )
        return {"queued": True}

    @app.patch("/api/agents/{agent_id}")
    def update_agent(agent_id: str, payload: AgentInput):
        with db.connect() as conn:
            result = conn.execute(
                "UPDATE agents SET model=?,persona=?,enabled=? WHERE id=?",
                (payload.model, payload.persona, int(payload.enabled), agent_id),
            )
            if not result.rowcount:
                raise HTTPException(404, "Agent topilmadi")
            db.event(conn, "agent_updated", f"{agent_id} sozlamalari saqlandi.")
        return {"saved": True}

    @app.post("/api/provider")
    def save_provider(payload: ProviderInput):
        if not payload.model.strip():
            raise HTTPException(422, "Model ID bo‘sh bo‘lishi mumkin emas")
        old = db.setting("provider", {})
        encrypted = (
            provider_cipher.encrypt(payload.api_key.strip().encode()).decode()
            if payload.api_key.strip()
            else old.get("encrypted_key")
        )
        if not encrypted:
            raise HTTPException(422, "API kalitini kiriting")
        db.save_setting(
            "provider",
            {
                "encrypted_key": encrypted,
                "model": payload.model.strip(),
                "name": "DeepSeek",
            },
        )
        with db.connect() as conn:
            db.event(
                conn, "provider_saved", "DeepSeek konfiguratsiyasi shifrlanib saqlandi."
            )
        return {
            "saved": True,
            "connected": False,
            "message": "Konfiguratsiya saqlandi; tarmoq tekshiruvi bajarilmadi.",
        }

    @app.get("/")
    def index():
        index_file = ROOT / "web/dist/index.html"
        if not index_file.exists():
            raise HTTPException(503, "Frontend build kerak: cd web && npm run build")
        return FileResponse(index_file)

    assets = ROOT / "web/dist/assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/favicon.svg")
    def favicon():
        return FileResponse(ROOT / "web/public/favicon.svg")

    return app

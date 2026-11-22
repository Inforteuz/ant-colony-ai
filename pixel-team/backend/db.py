"""Additive SQLite migrations and small transactional persistence boundary."""

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

AGENTS = [
    (
        "supervisor",
        "Supervisor",
        "Jamoa yetakchisi",
        "#dcb677",
        "Reja, vazifalarni taqsimlash va umumiy natija.",
    ),
    (
        "developer",
        "Developer",
        "Dasturchi",
        "#97b5ef",
        "Kod, arxitektura va muammolarni tuzatish.",
    ),
    (
        "qa",
        "QA Engineer",
        "Sifat nazorati",
        "#b8a0e3",
        "Testlar, talablar va regressiyalarni tekshirish.",
    ),
    (
        "devops",
        "DevOps",
        "Infratuzilma",
        "#9bc3b0",
        "CI, build va xavfsiz chiqarishga tayyorlash.",
    ),
    (
        "security",
        "Security",
        "Xavfsizlik",
        "#de9695",
        "Kod, maxfiy kalitlar va ruxsatlarni tekshirish.",
    ),
]


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                db.executescript("""
                CREATE TABLE agents (id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                    color TEXT NOT NULL, description TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
                    persona TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE tasks (id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                    title TEXT NOT NULL, description TEXT NOT NULL, agent_id TEXT NOT NULL REFERENCES agents(id),
                    status TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
                CREATE TABLE messages (id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                    sender TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT REFERENCES projects(id),
                    kind TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE INDEX task_project ON tasks(project_id, created_at);
                CREATE INDEX message_project ON messages(project_id, created_at);
                PRAGMA user_version=1;
                """)
                db.executemany(
                    "INSERT INTO agents(id,name,role,color,description) VALUES (?,?,?,?,?)",
                    AGENTS,
                )
                db.execute(
                    "INSERT INTO projects VALUES (?,?,?)",
                    ("default", "Mening jamoam", time.time()),
                )
                self.event(
                    db, "project_created", "Shaxsiy ish maydoni yaratildi.", "default"
                )
        path.chmod(0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def event(self, db, kind, text, project_id=None):
        db.execute(
            "INSERT INTO events(project_id,kind,text,created_at) VALUES (?,?,?,?)",
            (project_id, kind, text, time.time()),
        )

    def setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE key=?", (key,)
            ).fetchone()
        return json.loads(row["value"]) if row else default

    def save_setting(self, key, value):
        with self.connect() as db:
            db.execute(
                "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )

    def snapshot(self, project_id):
        with self.connect() as db:
            return {
                "agents": [
                    dict(r) for r in db.execute("SELECT * FROM agents ORDER BY rowid")
                ],
                "projects": [
                    dict(r)
                    for r in db.execute("SELECT * FROM projects ORDER BY created_at")
                ],
                "tasks": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM tasks WHERE project_id=? ORDER BY created_at DESC LIMIT 200",
                        (project_id,),
                    )
                ],
                "messages": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM (SELECT * FROM messages WHERE project_id=? ORDER BY created_at DESC LIMIT 100) ORDER BY created_at",
                        (project_id,),
                    )
                ],
                "events": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM events WHERE project_id=? ORDER BY id DESC LIMIT 50",
                        (project_id,),
                    )
                ],
            }

    @staticmethod
    def id():
        return uuid.uuid4().hex

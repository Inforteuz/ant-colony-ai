"""Private consistent SQLite backups, with archive/extract/integrity verification."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile
from cryptography.fernet import Fernet

source = Path("/srv/pixel-team/data")
base = Path("/srv/backups/pixel-team")
base.mkdir(parents=True, exist_ok=True, mode=0o700)
base.chmod(0o700)
target = base / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
target.mkdir(mode=0o700)
for name in ["team.sqlite3", "auth.sqlite3"]:
    original = sqlite3.connect(source / name)
    destination = sqlite3.connect(target / name)
    try:
        original.backup(destination)
    finally:
        original.close()
        destination.close()
    (target / name).chmod(0o600)
shutil.copyfile(source / "provider.key", target / "provider.key")
shutil.copyfile("/etc/pixel-team.env", target / "service.env")
for name in ["provider.key", "service.env"]:
    (target / name).chmod(0o600)
archive = target / "runtime.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for name in ["team.sqlite3", "auth.sqlite3", "provider.key", "service.env"]:
        z.write(target / name, name)
archive.chmod(0o600)
with tempfile.TemporaryDirectory(prefix="pixel-restore-check-") as restored:
    root = Path(restored)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        z.extractall(root)
    for name in ["team.sqlite3", "auth.sqlite3"]:
        conn = sqlite3.connect(f"file:{root / name}?mode=ro", uri=True)
        try:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    conn = sqlite3.connect(f"file:{root / 'team.sqlite3'}?mode=ro", uri=True)
    try:
        setting = conn.execute(
            "SELECT value FROM settings WHERE key='provider'"
        ).fetchone()
        provider = json.loads(setting[0])
        assert Fernet((root / "provider.key").read_bytes()).decrypt(
            provider["encrypted_key"].encode()
        )
        messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    finally:
        conn.close()
record = {
    "backup_directory": str(target),
    "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    "sqlite_integrity": "ok",
    "restore_extract_verified": True,
    "encrypted_provider_recovered": True,
    "messages": messages,
}
(target / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
(target / "manifest.json").chmod(0o600)
print(json.dumps(record))

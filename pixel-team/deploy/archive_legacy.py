"""Archive only the confirmed legacy tasksflow.uz site; never delete its DB."""

import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

source = Path("/www/wwwroot/tasksflow.uz")
if not (source / "composer.json").is_file():
    raise RuntimeError(
        "Expected the legacy PHP application; refusing to archive a different tree"
    )
backups = Path("/srv/backups/tasksflow")
backups.mkdir(parents=True, exist_ok=True, mode=0o700)
os.chmod(backups, 0o700)
stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
target = backups / stamp
target.mkdir(mode=0o700)
archive = target / "legacy-source.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise RuntimeError("Source contains a symlink; review archive policy first")
        if path.is_file():
            z.write(path, str(path.relative_to(source.parent)))
archive.chmod(0o600)
with zipfile.ZipFile(archive) as z:
    if z.testzip() is not None:
        raise RuntimeError("Archive integrity check failed")
    files = len(z.infolist())

values = {}
for line in (source / ".env").read_text().splitlines():
    match = re.match(r"^\s*(database\.default\.[\w]+)\s*=\s*(.*?)\s*$", line)
    if match:
        value = match.group(2)
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[match.group(1)] = value
name = values.get("database.default.database")
if not name or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
    raise RuntimeError("Cannot safely identify legacy database")
with tempfile.NamedTemporaryFile(
    mode="w", prefix="tasksflow-db-", delete=False
) as conf:
    os.chmod(conf.name, 0o600)
    conf.write("[client]\n")
    for field, config in [
        ("host", "hostname"),
        ("user", "username"),
        ("password", "password"),
        ("port", "port"),
    ]:
        value = values.get("database.default." + config)
        if value:
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            conf.write(f'{field}="{escaped}"\n')
    config_path = conf.name
raw = target / "legacy-database.sql"
try:
    with raw.open("wb") as output:
        result = subprocess.run(
            [
                "mysqldump",
                "--defaults-extra-file=" + config_path,
                "--single-transaction",
                "--skip-lock-tables",
                "--no-tablespaces",
                "--databases",
                name,
            ],
            stdout=output,
            stderr=subprocess.PIPE,
        )
    raw.chmod(0o600)
    if result.returncode:
        (target / "dump-error.private.txt").write_bytes(result.stderr)
        (target / "dump-error.private.txt").chmod(0o600)
        raise RuntimeError(
            "Database backup failed; diagnostic retained privately on server"
        )
    dump = target / "legacy-database.sql.gz"
    with raw.open("rb") as input_file, gzip.open(dump, "wb") as output:
        shutil.copyfileobj(input_file, output)
    dump.chmod(0o600)
    with gzip.open(dump, "rb") as input_file:
        read_bytes = sum(
            len(chunk) for chunk in iter(lambda: input_file.read(1048576), b"")
        )
    if not read_bytes:
        raise RuntimeError("Database backup is empty")
    raw.unlink()
finally:
    Path(config_path).unlink(missing_ok=True)
config = Path("/www/server/panel/vhost/nginx/tasksflow.uz.conf")
shutil.copy2(config, target / "nginx-original.conf")
(target / "nginx-original.conf").chmod(0o600)
metadata = {
    "domain": "tasksflow.uz",
    "source": str(source),
    "created_at": stamp,
    "zip_entries": files,
    "files": {
        p.name: {
            "bytes": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
        for p in [archive, dump, target / "nginx-original.conf"]
    },
}
(target / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
(target / "manifest.json").chmod(0o600)
print(
    json.dumps(
        {
            "backup_directory": str(target),
            "zip_entries": files,
            "verified": True,
            "database_archived": True,
            "source_untouched": True,
        }
    )
)

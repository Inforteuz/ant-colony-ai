"""Switch only the confirmed tasksflow.uz vhost, with automatic local rollback."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.request

backup = Path("/srv/backups/tasksflow/20261122T053809Z")
source = Path("/www/wwwroot/tasksflow.uz")
retired = backup / "retired-source"
config = Path("/www/server/panel/vhost/nginx/tasksflow.uz.conf")
nginx = "/www/server/nginx/sbin/nginx"
release = Path("/opt/pixel-team/current").resolve()
expected = "5755c759f9816ea904c9efe4ae011ff29be530ea"
if release.name != expected:
    raise SystemExit("Refusing: active release differs from tested candidate")
if retired.exists() or not (source / "composer.json").is_file():
    raise SystemExit(
        "Refusing: legacy source was already moved or is not the expected project"
    )
manifest = json.loads((backup / "manifest.json").read_text())
for filename in ["legacy-source.zip", "legacy-database.sql.gz", "nginx-original.conf"]:
    assert (
        hashlib.sha256((backup / filename).read_bytes()).hexdigest()
        == manifest["files"][filename]["sha256"]
    )
assert (
    hashlib.sha256(config.read_bytes()).hexdigest()
    == manifest["files"]["nginx-original.conf"]["sha256"]
), "Domain config changed since archive"


def status(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as result:
            return result.status
    except urllib.error.HTTPError as error:
        return error.code


def reload_nginx():
    result = subprocess.run([nginx, "-t"], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(
            "Nginx syntax check failed; original config will be restored"
        )
    processes = subprocess.check_output(
        ["ps", "-eo", "pid,args"], text=True
    ).splitlines()
    masters = [
        int(line.strip().split(None, 1)[0])
        for line in processes
        if "nginx: master process /www/server/nginx/sbin/nginx -c /www/server/nginx/conf/nginx.conf"
        in line
    ]
    if len(masters) != 1:
        raise RuntimeError("Cannot uniquely identify the application nginx master")
    os.kill(masters[0], signal.SIGHUP)
    return masters[0]


assert status("http://127.0.0.1:8091/health/ready") == 200
others = {
    str(p): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in config.parent.glob("*.conf")
    if p != config
}
(backup / "other-vhost-hashes.json").write_text(json.dumps(others, indent=2) + "\n")
(backup / "other-vhost-hashes.json").chmod(0o600)
original = config.read_bytes()
moved = False
try:
    source.rename(retired)
    moved = True
    public = source / "public"
    public.mkdir(parents=True, mode=0o755)
    for candidate in [retired / "public/.well-known", retired / ".well-known"]:
        if candidate.is_dir():
            shutil.copytree(candidate, public / ".well-known", dirs_exist_ok=True)
    (public / ".well-known/acme-challenge").mkdir(parents=True, exist_ok=True)
    subprocess.run(["chown", "-R", "www:www", str(source)], check=True)
    config.write_bytes((release / "deploy/tasksflow.nginx.conf").read_bytes())
    config.chmod(0o644)
    master = reload_nginx()
    time.sleep(0.7)
    for url, expected_status in [
        ("https://tasksflow.uz/", 200),
        ("https://tasksflow.uz/health/ready", 200),
        ("https://tasksflow.uz/api/studio", 401),
    ]:
        if status(url) != expected_status:
            raise RuntimeError("Public smoke check failed: " + url)
    if any(
        hashlib.sha256(Path(name).read_bytes()).hexdigest() != digest
        for name, digest in others.items()
    ):
        raise RuntimeError(
            "An unrelated vhost changed during cutover; review before accepting deployment"
        )
    record = {
        "domain": "tasksflow.uz",
        "release": release.name,
        "source_retired_to": str(retired),
        "nginx_master": master,
        "https_ready": True,
        "anonymous_api_status": 401,
        "other_vhosts_unchanged": True,
        "legacy_database_preserved": True,
    }
    (backup / "deployment-state.json").write_text(json.dumps(record, indent=2) + "\n")
    (backup / "deployment-state.json").chmod(0o600)
    print(json.dumps(record))
except Exception:
    config.write_bytes(original)
    if moved:
        if source.exists():
            source.rename(backup / "failed-new-webroot")
        retired.rename(source)
    reload_nginx()
    print("Cutover failed; original domain config and source path restored.")
    raise

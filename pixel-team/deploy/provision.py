"""Root-only initial configuration. Secrets arrive on stdin, never argv/output."""

import grp
import json
import os
import pwd
import sys
from pathlib import Path
from cryptography.fernet import Fernet

payload = json.load(sys.stdin)
if os.geteuid() != 0:
    raise SystemExit("Provisioning requires the deployment operator")
from backend.security import valid_password_hash

if not valid_password_hash(payload["password_hash"]):
    raise SystemExit("Invalid owner password hash")
if payload["model"] not in ("deepseek-flash", "deepseek-v4-pro"):
    raise SystemExit("Use a model verified against the provider catalog")
data = Path("/srv/pixel-team/data")
data.mkdir(parents=True, exist_ok=True, mode=0o700)
env_file = Path("/etc/pixel-team.env")
old = {}
if env_file.exists():
    for line in env_file.read_text().splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            old[key] = value.strip("'\"")
values = {
    "PIXEL_ADMIN_PASSWORD_HASH": old.get("PIXEL_ADMIN_PASSWORD_HASH")
    or payload["password_hash"],
    "APP_PUBLIC_URL": "https://tasksflow.uz",
    "APP_ENV": "production",
    "PIXEL_DATA_DIR": str(data),
    "PIXEL_SERVER_HOST": old.get("PIXEL_SERVER_HOST") or "mail.smartface.uz",
    "PIXEL_SERVER_IP": old.get("PIXEL_SERVER_IP") or "46.224.219.146",
}
fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as stream:
    for key, value in values.items():
        stream.write(f"{key}='{value}'\n")
account = pwd.getpwnam("pixelteam")
os.chown(env_file, 0, account.pw_gid)
env_file.chmod(0o640)
os.environ.update(values)
from backend.app import create_app

app = create_app(data_dir=data)
cipher = Fernet((data / "provider.key").read_bytes())
app.state.db.save_setting(
    "provider",
    {
        "encrypted_key": cipher.encrypt(payload["api_key"].encode()).decode(),
        "model": payload["model"],
        "name": "DeepSeek",
    },
)
if app.state.db.setting("limits") is None:
    app.state.db.save_setting(
        "limits",
        {
            "paid_calls_enabled": True,
            "monthly_call_limit": 100,
            "monthly_token_limit": 250000,
            "max_output_tokens": 512,
        },
    )
for path in [data, *data.rglob("*")]:
    os.chown(path, account.pw_uid, account.pw_gid)
    path.chmod(0o700 if path.is_dir() else 0o600)
print(
    "Owner access and encrypted provider configured for https://tasksflow.uz. No API call sent."
)

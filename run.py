#!/usr/bin/env python3
"""
Ant Colony AI — entrypoint.

Ishga tushirish:
    python run.py

Sozlash (.env yoki muhit o'zgaruvchilari):
    ANT_HOST   (default 127.0.0.1)  — production'da HTTPS proxy ishlating
    ANT_PORT   (default 8080)
    ANT_RELOAD (default 0)          — ishlab chiqish uchun avtomatik qayta yuklash
"""
import os
import sys
from pathlib import Path

# Repo ildizini import yo'liga qo'shamiz, shunda `python run.py` istalgan
# katalogdan ishlaydi (masalan `python /path/to/repo/run.py`).
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    import uvicorn
    # config loads .env before binding or validating security settings.
    import ant_colony.config  # noqa: F401
    from ant_colony.web_security import SecuritySettings
    settings = SecuritySettings.from_env()

    host = os.getenv("ANT_HOST", "127.0.0.1")
    port = int(os.getenv("ANT_PORT", "8080"))
    reload_enabled = os.getenv("ANT_RELOAD", "0").lower() in ("1", "true", "yes")

    if host not in ("127.0.0.1", "localhost", "::1"):
        if not settings.production:
            raise SystemExit("Public bind requires APP_ENV=production and HTTPS APP_PUBLIC_URL")

    trusted_proxies = os.getenv("ANT_TRUSTED_PROXIES", "127.0.0.1,::1")
    if "*" in trusted_proxies:
        raise SystemExit("ANT_TRUSTED_PROXIES must list specific trusted proxy addresses")

    uvicorn.run("ant_colony.server:app", host=host, port=port, reload=reload_enabled,
                forwarded_allow_ips=trusted_proxies)


if __name__ == "__main__":
    main()

"""Zero-model server watchdog: DevOps reports real problems in the group unprompted."""

import asyncio
import time
from urllib.parse import urlsplit

import httpx

INTERVAL = 300
REPEAT_AFTER = 6 * 3600
RAM_FREE_MIN = 0.08
DISK_FREE_MIN = 0.10


def problems(host, ready):
    found = {}
    if host:
        if host["ram_available_gib"] < RAM_FREE_MIN * host["ram_total_gib"]:
            found["ram"] = (
                f"RAM kam qoldi: {host['ram_available_gib']:.2f} GiB bo‘sh ({host['ram_total_gib']:.1f} GiB dan)."
            )
        if host["disk_available_gib"] < DISK_FREE_MIN * host["disk_total_gib"]:
            found["disk"] = (
                f"Disk to‘lib bormoqda: {host['disk_available_gib']:.1f} GiB bo‘sh ({host['disk_total_gib']:.0f} GiB dan)."
            )
    if ready is False:
        found["health"] = "Studio’ning ommaviy HTTPS tekshiruvi (/health/ready) o‘tmadi."
    return found


async def public_ready(client, url):
    hostname = urlsplit(url).hostname
    if urlsplit(url).scheme != "https" or not hostname:
        return None
    try:
        response = await client.get(
            url.rstrip("/") + "/health/ready", timeout=6, follow_redirects=False
        )
        return response.status_code == 200 and response.json().get("status") == "ready"
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def decide(state, found, now):
    """Return (messages, new_state). State maps problem -> time last reported."""
    messages, new = [], {}
    for name, text in found.items():
        last = state.get(name)
        if last is None or now - last >= REPEAT_AFTER:
            messages.append(f"⚠️ {text}")
            new[name] = now
        else:
            new[name] = last
    if state and not found:
        messages.append("✅ Server ko‘rsatkichlari me’yorga qaytdi.")
    return messages, new


async def run(bridge, runtime, sampler, public_url, transport=None):
    await asyncio.sleep(60)
    async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
        while True:
            try:
                if bridge.connected:
                    host = await sampler() if sampler else None
                    ready = await public_ready(client, public_url)
                    state = bridge.db.setting("watchdog_state", {})
                    messages, new = decide(state, problems(host, ready), time.time())
                    if messages or new != state:
                        bridge.db.save_setting("watchdog_state", new)
                    for text in messages:
                        with bridge.db.connect() as conn:
                            bridge.publish_note(conn, "devops", text)
            except (OSError, KeyError, ValueError, ZeroDivisionError):
                pass
            await asyncio.sleep(INTERVAL)

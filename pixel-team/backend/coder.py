"""Studio side of the sandboxed coding agent: send the task, turn the result into a proposal."""

import asyncio
import base64
import time

import httpx

from . import code_change
from .github import GitHubError

POLL_SECONDS = 5
WAIT_SECONDS = 1000
DAILY_LIMIT = 10


class Coder:
    def __init__(self, socket, transport=None):
        self.socket, self.transport = socket, transport
        self.running = set()

    @property
    def configured(self):
        return bool(self.socket or self.transport)

    def client(self):
        return httpx.AsyncClient(
            base_url="http://agent",
            transport=self.transport or httpx.AsyncHTTPTransport(uds=self.socket),
            timeout=30,
            trust_env=False,
        )

    def admit(self, db):
        now = time.time()
        runs = [t for t in db.setting("agent_runs", []) if now - t < 86400]
        if len(runs) >= DAILY_LIMIT:
            return False
        db.save_setting("agent_runs", [*runs, now])
        return True

    async def run(self, db, github, project, prompt, key, report):
        """Do one task and call report(text) once with the owner-facing outcome."""
        try:
            archive = await github.archive(project)
        except GitHubError as error:
            # An empty repository has no tarball yet; the agent then starts from nothing.
            if error.status != 404:
                await report(f"Repo’ni yuklab bo‘lmadi (HTTP {error.status}).")
                return
            archive = b""
        if archive is None:
            await report("GitHub repo ulanmagan. Studio → Sozlamalar → GitHub.")
            return
        try:
            async with self.client() as client:
                response = await client.post(
                    "/tasks",
                    json={
                        "prompt": prompt[:6000],
                        "archive": base64.b64encode(archive).decode(),
                        "key": key,
                    },
                )
                if response.status_code != 202:
                    await report(
                        "Agent band, birozdan keyin qayta yuboring."
                        if response.status_code == 409
                        else "Agent vazifani qabul qilmadi."
                    )
                    return
                task_id = response.json()["id"]
                deadline = time.monotonic() + WAIT_SECONDS
                while True:
                    await asyncio.sleep(POLL_SECONDS)
                    state = (await client.get(f"/tasks/{task_id}")).json()
                    if state.get("status") != "running":
                        break
                    if time.monotonic() > deadline:
                        await report("Agent vaqtida tugatmadi.")
                        return
        except (httpx.HTTPError, ValueError, KeyError):
            await report("Kod agenti javob bermayapti.")
            return
        await report(self.save(db, project, prompt, state))

    def save(self, db, project, prompt, state):
        summary = (state.get("report") or "").strip()[:1500] or "Agent hisobot yozmadi."
        usage = f"({state.get('requests', 0)} so‘rov, {state.get('tokens', 0):,} token)"
        if state.get("status") != "done":
            return f"Agent vazifani tugata olmadi {usage}.\n{summary}".strip()
        files = state.get("files") or []
        skipped = state.get("skipped") or []
        note = f"\nQo‘shilmagan: {', '.join(skipped[:5])}" if skipped else ""
        if not files:
            return f"{summary}{note}\n\nFayl o‘zgarmadi {usage}."
        title = " ".join(prompt.removeprefix("/kod").split())[:90] or "Kod o‘zgarishi"
        with db.connect() as conn:
            code_change.save(conn, db, project, "developer", title, files)
        return (
            f"{summary}{note}\n\nO‘zgargan: {', '.join(f'`{name}`' for name, _ in files)} {usage}.\n"
            "Draft PR uchun /tasdiq, bekor qilish uchun /rad."
        )

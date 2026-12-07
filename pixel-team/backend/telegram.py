"""Owner-only Telegram bridge. SQLite owns the inbox, replies and delivery state."""

import asyncio
import base64
import hashlib
import io
import json
import os
import re
import stat
import time
import zipfile
from datetime import datetime
from html import escape
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from . import code_change, watchdog
from .task_results import find_task, host_result, key, telegram_result
from .team import TEAM_STAGES
from .telegram_context import (
    FOLLOWUP,
    PUBLIC_CHECK,
    check_public_studio,
    direct_role,
    is_role_call,
    is_roll_call,
    remember,
    requested_peer,
    requested_role,
    resolve_followup,
    wants_server_check,
)
from .telegram_markdown import neutralize_mentions, telegram_html, telegram_text
from .telegram_status import next_progress, task_progress, team_status

ROLES = ("supervisor", "developer", "qa", "devops", "security")
MENTION = re.compile(r"(?<![\w@])@([a-z0-9_]+)(?:\+([a-z0-9_]+))?", re.I | re.ASCII)
BOT_COMMAND = re.compile(r"^(/\w+)@([a-z0-9_]+)(?=\s|$)", re.I | re.ASCII)
USERNAME = re.compile(r"[a-zA-Z0-9_]{5,32}")
TASK_COMMAND = re.compile(
    r"^(?:@(?:" + "|".join(ROLES) + r")\s+)?/task[ \t]+(?=\S)", re.I
)
BOTS = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")
FILES = {
    "zip": "application/zip",
    "txt": "text/plain",
    "json": "application/json",
    "md": "text/plain",
    "photo": "image/jpeg",
    "voice": "audio/ogg",
}
MAX_FILE = 5 * 1024 * 1024
MAX_STORED = 100 * 1024 * 1024
AUDIO_MODEL = "gemini-3.5-transcribe"
SOCIAL_REPLIES = {
    "salom": "Salom, eshitaman.",
    "assalomu alaykum": "Va alaykum assalom.",
    "hi": "Hi!",
    "rahmat": "Arzimaydi.",
    "привет": "Привет!",
    "спасибо": "Пожалуйста.",
}
TEAM_GREETINGS = {
    "nima gap jamoa": "Tinch, shu yerdamiz. Sizda nima gap?",
    "jamoa nima gap": "Shu yerdamiz. Nima ko‘ramiz?",
    "hammaga salom": "Salom! Nima gaplar?",
    "salom hammaga": "Salom! Nima gaplar?",
    "jamoa bormisizlar": "Ha, shu yerdamiz. Aytavering.",
}


def safe_zip(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
        if len(members) > 1000 or sum(m.file_size for m in members) > 50 * 1024 * 1024:
            return False
        seen = set()
        for item in members:
            name = item.orig_filename
            path = PurePosixPath(name)
            mode = stat.S_IFMT(item.external_attr >> 16)
            normalized = str(path).casefold()
            if (
                not name
                or normalized == "."
                or path.is_absolute()
                or ".." in path.parts
                or any(c in name for c in "\\:\x00")
                or normalized in seen
                or mode not in {0, stat.S_IFREG, stat.S_IFDIR}
                or item.flag_bits & 1
                or item.file_size > 150 * max(item.compress_size, 1)
            ):
                return False
            seen.add(normalized)
        return bool(members)


def classify(text, attached=False):
    """High-confidence signals only. Unclear work is always a text turn."""
    if not text:
        return "attachment_only" if attached else "irrelevant"
    if text.casefold().rstrip(".! ") in SOCIAL_REPLIES:
        return "social"
    if TASK_COMMAND.match(text):
        return "task"
    if text.endswith("?"):
        return "question"
    return "unclear"


def publish(
    conn,
    db,
    agent,
    chat_id,
    reply_to,
    text,
    *,
    inbox_id=None,
    message_id=None,
    peer_of=None,
    owner_ping=False,
    automatic_peer=False,
):
    outbox_id = db.id()
    conn.execute(
        "INSERT INTO telegram_outbox VALUES (?,?,?,?,?,'queued',?,NULL)",
        (outbox_id, agent, chat_id, reply_to, text, time.time()),
    )
    if inbox_id is not None or message_id is not None:
        conn.execute(
            "INSERT INTO telegram_delivery_context VALUES (?,?,?,?,?,?)",
            (
                outbox_id,
                inbox_id,
                message_id,
                peer_of,
                int(owner_ping),
                int(automatic_peer),
            ),
        )
    return outbox_id


def fingerprint(msg):
    if msg["chat"]["type"] == "supergroup":
        # Message IDs are shared among bots in a supergroup.
        fields = [msg["message_id"]]
    else:
        # Basic groups give each bot its own copy of the message and its own ID.
        media = (
            msg.get("document") or msg.get("voice") or (msg.get("photo") or [{}])[-1]
        )
        fields = [
            msg["date"],
            msg.get("text"),
            msg.get("caption"),
            media.get("file_unique_id"),
        ]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).digest()


class TelegramBridge:
    def __init__(self, db, runtime, transport=None):
        self.db, self.runtime, self.transport = db, runtime, transport
        self.tokens = {
            role: os.getenv(f"BOT_{role.upper()}_TOKEN", "") for role in ROLES
        }
        self.key = os.getenv("PIXEL_TRANSCRIPTION_KEY", "")
        self.project = os.getenv("TELEGRAM_PROJECT_ID", "default")
        self.social = os.getenv("TELEGRAM_SOCIAL", "0") == "1"
        self.quiet = os.getenv("TELEGRAM_QUIET_HOURS", "1") == "1"
        self.auto_peer = os.getenv("TELEGRAM_AUTO_PEER", "1") == "1"
        self.owner_mentions = os.getenv("TELEGRAM_OWNER_MENTIONS", "1") == "1"
        self.chat_id = self.integer("TELEGRAM_ALLOWED_CHAT_ID")
        self.owner_id = self.integer("OWNER_TELEGRAM_USER_ID")
        self.tasks = []
        self.connected = False
        self.online = set()
        self.usernames = {}
        self.supervisor_username = ""
        self.role_poll_since = None
        self.settle = float(os.getenv("TELEGRAM_SETTLE_SECONDS", "2"))

    @staticmethod
    def integer(name):
        try:
            return int(os.getenv(name, ""))
        except ValueError:
            return 0

    @property
    def configured(self):
        return (
            self.chat_id < 0
            and self.owner_id > 0
            and len({token.partition(":")[0] for token in self.tokens.values()}) == 5
            and all(BOTS.fullmatch(t) for t in self.tokens.values())
        )

    async def start(self):
        if not self.configured:
            return
        self.role_poll_since = self.db.setting("telegram_role_poll_since")
        if self.role_poll_since is None:
            self.role_poll_since = int(time.time())
            self.db.save_setting("telegram_role_poll_since", self.role_poll_since)
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE telegram_inbox SET status='unknown',payload='{}' WHERE status='processing'"
            )
            conn.execute(
                "UPDATE telegram_outbox SET status='unknown' WHERE status='sending'"
            )
        self.tasks = [
            *(asyncio.create_task(self.poll(role)) for role in ROLES),
            asyncio.create_task(self.process()),
            asyncio.create_task(self.track_progress()),
            *(
                [
                    asyncio.create_task(
                        watchdog.run(
                            self,
                            self.runtime,
                            self.runtime.host_sampler,
                            self.runtime.deployment_info()["public_url"],
                        )
                    )
                ]
                if self.runtime.host_sampler or os.getenv("PIXEL_WATCHDOG") == "1"
                else []
            ),
        ]

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        self.online.clear()
        self.connected = False

    def state(self):
        return {
            "configured": self.configured,
            "connected": self.connected,
            "voice": bool(self.configured and self.key),
            "bots": sum(bool(BOTS.fullmatch(t)) for t in self.tokens.values()),
            "online_roles": [role for role in ROLES if role in self.online],
        }

    def bot_id(self, role):
        return self.tokens[role].partition(":")[0] or role

    def offset_key(self, role):
        return f"telegram_offset:{self.bot_id(role)}"

    @property
    def owner_key(self):
        return f"telegram_owner:{self.chat_id}:{self.owner_id}"

    def quiet_now(self):
        hour = datetime.now(ZoneInfo("Asia/Tashkent")).hour
        return self.quiet and (hour >= 23 or hour < 8)

    async def bot(self, client, role, method, payload):
        result = await client.post(
            f"https://api.telegram.org/bot{self.tokens[role]}/{method}",
            json=payload,
        )
        result.raise_for_status()
        response = result.json()
        if not response["ok"]:
            raise ValueError("telegram_api")
        return response["result"]

    def allowed(self, msg):
        sender = msg.get("from", {})
        chat = msg.get("chat", {})
        return (
            not sender.get("is_bot")
            and sender.get("id") == self.owner_id
            and chat.get("id") == self.chat_id
            and chat.get("type") in {"group", "supergroup"}
            and not msg.get("sender_chat")
            and time.time() - msg.get("date", 0) <= 86400
        )

    def accept_updates(self, updates, role="supervisor"):
        bot_id = self.bot_id(role)
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for update in updates:
                msg = update.get("message", {})
                if not self.allowed(msg):
                    continue
                if not any(k in msg for k in ("text", "voice", "photo", "document")):
                    continue
                text = (msg.get("text") or msg.get("caption") or "").strip()
                addressed, _, body, _ = self.address(text)
                if addressed is None and (
                    BOT_COMMAND.match(body) or MENTION.match(body)
                ):
                    continue
                if body.casefold() == "/pin" and role != "supervisor":
                    # The quoted message ID must belong to the bot that pins it.
                    continue
                if role != "supervisor" and (
                    self.role_poll_since is not None
                    and msg["date"] < self.role_poll_since
                ):
                    continue
                if conn.execute(
                    "SELECT 1 FROM telegram_message_copies WHERE chat_id=? AND bot_id=? AND message_id=?",
                    (self.chat_id, bot_id, msg["message_id"]),
                ).fetchone():
                    continue
                group_type = msg["chat"]["type"]
                signature = fingerprint(msg)
                same_turn = conn.execute(
                    "SELECT c.inbox_id FROM telegram_message_copies c "
                    "WHERE c.chat_id=? AND c.fingerprint=? AND c.group_type=? AND NOT EXISTS "
                    "(SELECT 1 FROM telegram_message_copies other WHERE other.inbox_id=c.inbox_id AND other.bot_id=?) "
                    "ORDER BY c.inbox_id LIMIT 1",
                    (self.chat_id, signature, group_type, bot_id),
                ).fetchone()
                if same_turn:
                    inbox_id = same_turn["inbox_id"]
                    # Only the bot that wrote the quoted message sees it. Keep that copy's reply
                    # information on the single shared inbox row.
                    if msg.get("reply_to_message"):
                        stored = conn.execute(
                            "SELECT payload FROM telegram_inbox WHERE id=? AND status='queued'",
                            (inbox_id,),
                        ).fetchone()
                        if stored:
                            kept = json.loads(stored["payload"])
                            quoted = kept.get("reply_to_message") or {}
                            if not (quoted.get("from") or quoted.get("text")):
                                kept["reply_to_message"] = msg["reply_to_message"]
                                conn.execute(
                                    "UPDATE telegram_inbox SET payload=? WHERE id=?",
                                    (json.dumps(kept), inbox_id),
                                )
                else:
                    queued = conn.execute(
                        "INSERT OR IGNORE INTO telegram_inbox(bot_id,update_id,payload,status,created_at,chat_id,message_id) "
                        "VALUES (?,?,?,'queued',?,?,?)",
                        (
                            bot_id,
                            update["update_id"],
                            json.dumps(msg),
                            time.time(),
                            self.chat_id,
                            msg["message_id"],
                        ),
                    )
                    if not queued.rowcount:
                        continue
                    inbox_id = queued.lastrowid
                conn.execute(
                    "INSERT INTO telegram_message_copies VALUES (?,?,?,?,?,?)",
                    (
                        self.chat_id,
                        bot_id,
                        msg["message_id"],
                        inbox_id,
                        signature,
                        group_type,
                    ),
                )
                username = msg["from"].get("username") or ""
                conn.execute(
                    "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value "
                    "WHERE json_extract(settings.value,'$.inbox_id') <= ?",
                    (
                        self.owner_key,
                        json.dumps(
                            {
                                "inbox_id": inbox_id,
                                "username": username
                                if USERNAME.fullmatch(username)
                                else "",
                            }
                        ),
                        inbox_id,
                    ),
                )
            if updates:
                conn.execute(
                    "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (
                        self.offset_key(role),
                        str(max(u["update_id"] for u in updates) + 1),
                    ),
                )

    async def poll(self, role):
        async with httpx.AsyncClient(timeout=30, transport=self.transport) as client:
            while True:
                try:
                    if role not in self.online:
                        me = await self.bot(client, role, "getMe", {})
                        group = await self.bot(
                            client, role, "getChat", {"chat_id": self.chat_id}
                        )
                        if (
                            group["type"] not in {"group", "supergroup"}
                            or group.get("username")
                            or group.get("active_usernames")
                        ):
                            raise ValueError("private_group_required")
                        username = me["username"].casefold()
                        self.usernames[username] = role
                        if role == "supervisor":
                            self.supervisor_username = username
                    updates = await self.bot(
                        client,
                        role,
                        "getUpdates",
                        {
                            "offset": self.db.setting(self.offset_key(role), 0),
                            "timeout": 20,
                            "allowed_updates": ["message"],
                            "limit": 30,
                        },
                    )
                    self.accept_updates(updates, role)
                    self.online.add(role)
                    self.connected = True
                    if not updates:
                        await asyncio.sleep(0.2)
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    self.online.discard(role)
                    self.connected = bool(self.online)
                    await asyncio.sleep(5)

    def pending(self, table, queued, processing):
        # Table and state parameters come solely from process().
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Give every bot's copy of a group message time to arrive before handling it.
            settled = time.time() - (self.settle if table == "telegram_inbox" else 0)
            row = conn.execute(
                f"SELECT * FROM {table} WHERE status=? AND created_at<=? ORDER BY created_at LIMIT 1",
                (queued, settled),
            ).fetchone()
            if row:
                conn.execute(
                    f"UPDATE {table} SET status=? WHERE id=?", (processing, row["id"])
                )
            return row

    async def process(self):
        async with httpx.AsyncClient(timeout=30, transport=self.transport) as client:
            while True:
                if not self.connected:
                    await asyncio.sleep(0.4)
                    continue
                update = self.pending("telegram_inbox", "queued", "processing")
                if update:
                    try:
                        await self.handle(client, update)
                    except (
                        httpx.HTTPError,
                        ValueError,
                        KeyError,
                        TypeError,
                        IndexError,
                        zipfile.BadZipFile,
                    ):
                        with self.db.connect() as conn:
                            conn.execute(
                                "UPDATE telegram_inbox SET status='failed',payload='{}' WHERE id=?",
                                (update["id"],),
                            )
                            msg = json.loads(update["payload"])
                            publish(
                                conn,
                                self.db,
                                "supervisor",
                                self.chat_id,
                                msg["message_id"],
                                "Xabar yoki faylni o‘qiy olmadim. Qayta jo‘nating.",
                                inbox_id=update["id"],
                            )
                outgoing = self.pending("telegram_outbox", "queued", "sending")
                if outgoing:
                    if outgoing["chat_id"] == self.chat_id:
                        await self.deliver(client, outgoing)
                    else:
                        with self.db.connect() as conn:
                            conn.execute(
                                "UPDATE telegram_outbox SET status='unknown' WHERE id=?",
                                (outgoing["id"],),
                            )
                if not update and not outgoing:
                    await asyncio.sleep(0.4)

    async def deliver(self, client, row):
        plain = telegram_text(row["text"])
        with self.db.connect() as conn:
            context = conn.execute(
                "SELECT d.inbox_id,d.owner_ping,own.message_id AS local_reply,"
                "(SELECT group_type FROM telegram_message_copies WHERE inbox_id=d.inbox_id LIMIT 1) AS group_type,"
                "parent.telegram_message_id AS peer_reply, a.name AS peer_name "
                "FROM telegram_delivery_context d "
                "LEFT JOIN telegram_message_copies own ON own.inbox_id=d.inbox_id AND own.bot_id=? "
                "LEFT JOIN telegram_delivery_context p ON p.message_id=d.peer_of "
                "LEFT JOIN telegram_outbox parent ON parent.id=p.outbox_id AND parent.chat_id=? AND parent.status='sent' "
                "LEFT JOIN messages peer ON peer.id=d.peer_of LEFT JOIN agents a ON a.id=peer.sender "
                "WHERE d.outbox_id=?",
                (self.bot_id(row["agent_id"]), row["chat_id"], row["id"]),
            ).fetchone()
        reply_to = row["reply_to"]
        if context and context["group_type"] == "group":
            reply_to = context["local_reply"]
        elif context and context["peer_reply"]:
            reply_to = context["peer_reply"]
        html = telegram_html(plain)
        plain = neutralize_mentions(plain)
        if context and context["owner_ping"] and self.owner_mentions and self.owner_id:
            username = self.db.setting(self.owner_key, {}).get("username", "")
            tag = f"@{username}" if USERNAME.fullmatch(username) else "Siz"
            html = f'<a href="tg://user?id={self.owner_id}">{escape(tag)}</a>, {html}'
            plain = f"{tag}, {plain}"
        elif (
            context
            and context["group_type"] == "group"
            and context["peer_name"]
            and not plain.casefold().startswith(context["peer_name"].casefold())
        ):
            html = f"{escape(context['peer_name'])}, {html}"
            plain = f"{context['peer_name']}, {plain}"
        payload = {
            "chat_id": row["chat_id"],
            "text": html,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if reply_to:
            payload["reply_parameters"] = {
                "message_id": reply_to,
                "allow_sending_without_reply": True,
            }
        try:
            try:
                msg = await self.bot(client, row["agent_id"], "sendMessage", payload)
            except httpx.HTTPStatusError as error:
                if (
                    error.response.status_code != 400
                    or "parse entities" not in error.response.text.lower()
                ):
                    raise
                # A rejected parse has no message to duplicate.
                payload.pop("parse_mode")
                payload["text"] = plain
                msg = await self.bot(client, row["agent_id"], "sendMessage", payload)
            status, message_id = "sent", msg["message_id"]
        except httpx.HTTPStatusError as error:
            # A definitive Telegram rejection has no delivered message.
            status = (
                "failed"
                if error.response.status_code in {400, 401, 403, 404}
                else "unknown"
            )
            message_id = None
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            # Retrying a timed-out send can duplicate a delivered message.
            status, message_id = "unknown", None
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE telegram_outbox SET status=?,telegram_message_id=? WHERE id=?",
                (status, message_id, row["id"]),
            )
            if status != "sent":
                name = conn.execute(
                    "SELECT name FROM agents WHERE id=?", (row["agent_id"],)
                ).fetchone()["name"]
                notice = (
                    f"{name} javobini Telegram qabul qilmadi. Botning guruhdagi ruxsatini tekshiring."
                    if status == "failed"
                    else f"{name} javobi Telegram’ga yetganini tasdiqlab bo‘lmadi."
                )
                self.db.event(conn, "telegram_delivery_error", notice, self.project)
                if status == "failed" and row["agent_id"] != "supervisor":
                    publish(
                        conn,
                        self.db,
                        "supervisor",
                        row["chat_id"],
                        row["reply_to"],
                        notice,
                        inbox_id=context["inbox_id"] if context else None,
                    )

    async def track_progress(self):
        async with httpx.AsyncClient(timeout=8, transport=self.transport) as client:
            while True:
                delay = await self.update_progress(client) if self.connected else 4
                await asyncio.sleep(delay)

    async def typing(self, job):
        if not self.connected:
            return
        with self.db.connect() as conn:
            route = conn.execute(
                "SELECT chat_id FROM telegram_routes WHERE job_id=?", (job["id"],)
            ).fetchone()
        if route is None or route["chat_id"] != self.chat_id:
            return
        async with httpx.AsyncClient(timeout=3, transport=self.transport) as client:
            while self.connected:
                try:
                    await self.bot(
                        client,
                        job["agent_id"],
                        "sendChatAction",
                        {
                            "chat_id": self.chat_id,
                            "action": "typing",
                        },
                    )
                except (httpx.HTTPError, KeyError, ValueError, TypeError):
                    return
                await asyncio.sleep(4)

    async def update_progress(self, client):
        with self.db.connect() as conn:
            pending = next_progress(conn, self.project, self.chat_id)
        if pending is None:
            return 4
        card, text = pending
        closed = card["status"] in {"cancelled", "done"}
        try:
            await self.bot(
                client,
                "supervisor",
                "editMessageText",
                {
                    "chat_id": self.chat_id,
                    "message_id": card["telegram_message_id"],
                    "text": telegram_html(text),
                    "parse_mode": "HTML",
                    "link_preview_options": {"is_disabled": True},
                },
            )
        except httpx.HTTPStatusError as error:
            response = error.response
            if (
                response.status_code == 400
                and "message is not modified" in response.text.lower()
            ):
                pass
            elif response.status_code in {400, 403, 404}:
                closed = True
            elif response.status_code == 429:
                try:
                    delay = int(response.json()["parameters"]["retry_after"])
                except (KeyError, TypeError, ValueError):
                    delay = 15
                return max(4, min(60, delay))
            else:
                return 15
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return 15
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE telegram_progress SET last_text=?,closed=? WHERE task_id=?",
                (text, int(closed), card["task_id"]),
            )
        return 4

    async def pin_reply(self, client, update, msg):
        target = msg.get("reply_to_message") or {}
        message_id = target.get("message_id")
        pinned = False
        if (
            target.get("chat", {}).get("id") != self.chat_id
            or type(message_id) is not int
            or message_id <= 0
        ):
            note = "Mahkamlamoqchi bo‘lgan xabarga reply qilib /pin yozing."
        else:
            try:
                await self.bot(
                    client,
                    "supervisor",
                    "pinChatMessage",
                    {
                        "chat_id": self.chat_id,
                        "message_id": message_id,
                        "disable_notification": True,
                    },
                )
                pinned, note = True, "Mahkamladim."
            except httpx.HTTPStatusError as error:
                detail = error.response.text.lower()
                denied = (
                    error.response.status_code == 403
                    or "rights" in detail
                    or "admin" in detail
                )
                note = (
                    "Supervisor’ga Telegram’da «Pin messages» ruxsatini bering."
                    if denied
                    else "Telegram shu xabarni mahkamlashni qabul qilmadi."
                )
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                note = "Telegram’dan tasdiq kelmadi. Xabar mahkamlanganini tekshiring."
        with self.db.connect() as conn:
            publish(
                conn,
                self.db,
                "supervisor",
                self.chat_id,
                msg["message_id"],
                note,
                inbox_id=update["id"],
            )
            if pinned:
                self.db.event(
                    conn,
                    "telegram_pinned",
                    "Telegram xabari mahkamlandi.",
                    self.project,
                )
            conn.execute(
                "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                (update["id"],),
            )

    async def proposal_command(self, update, msg, command, text):
        prefix = text.split(None, 1)[1].strip() if " " in text else ""
        with self.db.connect() as conn:
            row = code_change.latest_pending(conn, self.project, prefix)
        if row is None:
            note = "Kutayotgan kod taklifi yo‘q."
        elif command == "/rad":
            code_change.reject(self.db, row["id"])
            note = f"Rad etildi: {row['title']}"
        elif not self.runtime.github:
            note = "GitHub ulanmagan."
        else:
            try:
                url = await code_change.approve(self.db, self.runtime.github, row["id"])
                note = f"GitHub’ga yuborildi: {url}"
            except (LookupError, ValueError) as error:
                note = f"PR ochilmadi: {error}"
        with self.db.connect() as conn:
            publish(
                conn,
                self.db,
                "supervisor",
                self.chat_id,
                msg["message_id"],
                note,
                inbox_id=update["id"],
            )
            conn.execute(
                "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                (update["id"],),
            )

    def publish_note(self, conn, role, text):
        publish(conn, self.db, role, self.chat_id, None, text)

    def replied_agent(self, msg):
        target = msg.get("reply_to_message") or {}
        author = target.get("from") or {}
        if author.get("is_bot"):
            role = next(
                (r for r in ROLES if self.bot_id(r) == str(author.get("id"))), None
            )
            if role:
                return role
        # Telegram may omit or reshape the author of another bot's message. Our own
        # outbox records which role sent every message, so use it as the source of truth.
        message_id = target.get("message_id")
        if type(message_id) is not int:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT agent_id FROM telegram_outbox WHERE chat_id=? AND telegram_message_id=? LIMIT 1",
                (self.chat_id, message_id),
            ).fetchone()
            if row is None and target.get("text"):
                # Basic groups give every bot its own message IDs, so fall back to the quoted words.
                wanted = key(telegram_text(target["text"]))[:40]
                if len(wanted) >= 12:
                    row = next(
                        (
                            item
                            for item in conn.execute(
                                "SELECT agent_id,text FROM telegram_outbox WHERE chat_id=? "
                                "AND status='sent' ORDER BY created_at DESC LIMIT 200",
                                (self.chat_id,),
                            )
                            if key(telegram_text(item["text"])).startswith(wanted)
                        ),
                        None,
                    )
        return row["agent_id"] if row and row["agent_id"] in ROLES else None

    def address(self, text):
        urgent = text.casefold().startswith("/urgent ")
        if urgent:
            text = text[len("/urgent ") :].strip()
        if command := BOT_COMMAND.match(text):
            name = command[2].lower()
            role = self.usernames.get(name)
            if name == self.supervisor_username:
                role = "supervisor"
            if role:
                return role, None, command[1] + text[command.end() :], urgent
            return None, None, text, urgent
        for mention in MENTION.finditer(text):
            name = mention[1].lower()
            role = self.usernames.get(name)
            if not mention.start() and name in ROLES:
                role = name
            if role:
                peer = (mention[2] or "").lower()
                body = (
                    (text[: mention.start()] + text[mention.end() :])
                    .strip()
                    .strip(",:—–")
                    .strip()
                )
                return (
                    role,
                    peer if peer in ROLES and peer != role else None,
                    body,
                    urgent,
                )
        role, body = direct_role(text)
        return role, None, body, urgent

    async def download(self, client, item, role):
        if item.get("file_size", 0) > MAX_FILE:
            raise ValueError("attachment_size")
        result = await self.bot(client, role, "getFile", {"file_id": item["file_id"]})
        path = result["file_path"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", path) or path.split("/")[
            -1
        ] in {".", ".."}:
            raise ValueError("attachment_path")
        data = bytearray()
        async with client.stream(
            "GET",
            f"https://api.telegram.org/file/bot{self.tokens[role]}/{path}",
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                data.extend(chunk)
                if len(data) > MAX_FILE:
                    raise ValueError("attachment_size")
        return bytes(data)

    async def transcribe(self, client, item, role):
        if not self.key or not self.runtime.limits()["paid_calls_enabled"]:
            return (
                "",
                "Ovozli xabar uchun transkripsiya sozlanmagan yoki pulli AI o‘chirilgan.",
            )
        if not 0 < item.get("duration", 0) <= 120:
            return "", "Ovozli xabar 2 daqiqadan oshmasin."
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM voice_usage WHERE created_at<=?", (time.time() - 86400,)
            )
            if (
                conn.execute(
                    "SELECT COUNT(*) FROM voice_usage WHERE created_at>?",
                    (time.time() - 86400,),
                ).fetchone()[0]
                >= 12
            ):
                return "", "Ovozli xabar limiti tugadi. Matn yozing."
            conn.execute("INSERT INTO voice_usage VALUES (?)", (time.time(),))
        data = await self.download(client, item, role)
        if not data.startswith(b"OggS"):
            raise ValueError("audio_format")
        response = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{AUDIO_MODEL}:generateContent",
            headers={"x-goog-api-key": self.key},
            json={
                "contents": [
                    {
                        "parts": [
                            {
                                "text": "Transcribe only the spoken words verbatim. Uzbek in Latin script, preserve Russian where spoken. Return text only."
                            },
                            {
                                "inlineData": {
                                    "mimeType": "audio/ogg",
                                    "data": base64.b64encode(data).decode(),
                                }
                            },
                        ]
                    }
                ],
                "generationConfig": {"maxOutputTokens": 1500},
            },
        )
        response.raise_for_status()
        candidate = response.json()["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("audio_incomplete")
        text = "".join(
            p.get("text", "")
            for p in candidate["content"]["parts"]
            if not p.get("thought")
        ).strip()
        if not text or len(text) > 6000:
            raise ValueError("audio_transcript")
        return text, ""

    async def handle(self, client, update):
        msg = json.loads(update["payload"])
        source_role = next(
            (role for role in ROLES if self.bot_id(role) == update["bot_id"]),
            "supervisor" if not update["bot_id"] else None,
        )
        if source_role is None or not self.allowed(msg):
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE telegram_inbox SET status='ignored',payload='{}' WHERE id=?",
                    (update["id"],),
                )
            return
        source_id = msg["message_id"]
        display = (msg.get("text") or msg.get("caption") or "").strip()[:6000]
        addressed, peer, text, urgent = self.address(display)
        handoff = requested_role(text) if msg.get("text") else None
        replying_to = self.replied_agent(msg)
        quoted_author = ((msg.get("reply_to_message") or {}).get("from") or {})
        # Replying to any bot is a direct address, even when we cannot tell which role sent it.
        replying_to_bot = bool(quoted_author.get("is_bot"))
        if msg.get("reply_to_message"):
            with self.db.connect() as conn:
                self.db.event(
                    conn,
                    "reply_route",
                    f"reply: author_bot={replying_to_bot} author_id={quoted_author.get('id')} role={replying_to} has_text={bool(msg['reply_to_message'].get('text'))}",
                    self.project,
                )
        if msg.get("text") and text.casefold() == "/pin":
            await self.pin_reply(client, update, msg)
            return
        command = text.split(None, 1)[0].casefold() if msg.get("text") and text else ""
        if command in {"/tasdiq", "/rad"}:
            await self.proposal_command(update, msg, command, text)
            return
        if (
            msg.get("text")
            and not addressed
            and not handoff
            and not replying_to
            and len(text) <= 60
            and is_roll_call(text)
        ):
            with self.db.connect() as conn:
                online = [r for r in ROLES if r in self.online]
                publish(
                    conn,
                    self.db,
                    "supervisor",
                    self.chat_id,
                    source_id,
                    ("Hammamiz shu yerdamiz." if len(online) == len(ROLES) else "Shu yerdagilar: " + ", ".join(online) + ".")
                    + "\n\n"
                    + team_status(conn, self.project),
                    inbox_id=update["id"],
                )
                conn.execute(
                    "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                    (update["id"],),
                )
            return
        if msg.get("text") and text.casefold() == "/status":
            with self.db.connect() as conn:
                publish(
                    conn,
                    self.db,
                    "supervisor",
                    self.chat_id,
                    source_id,
                    team_status(conn, self.project),
                    inbox_id=update["id"],
                )
                conn.execute(
                    "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                    (update["id"],),
                )
            return
        if msg.get("text") and text and classify(text) != "task":
            public_check = bool(PUBLIC_CHECK.search(key(text)))
            followup = bool(FOLLOWUP.search(key(text)))
            quoted = (msg.get("reply_to_message") or {}).get("message_id")
            with self.db.connect() as conn:
                task, note = find_task(conn, text)
                kind = "task"
                if not task and not note and (handoff or followup or public_check):
                    task, kind = resolve_followup(
                        conn, self.chat_id, self.owner_id, quoted
                    )
                check_public = public_check or bool(
                    handoff and task and kind == "public"
                )
                facts = self.runtime.deployment_info()
                hostname = urlsplit(facts["public_url"]).hostname or ""
                if check_public and not task and (not hostname or hostname not in text):
                    note = "Qaysi manzilni tekshiramiz? Studio manzili yoki vazifa nomini ayting."
                if followup and not task and not note:
                    note = "Qaysi vazifani nazarda tutyapsiz? Nomini ayting, Studio’dagi natijasini ko‘raman."
                if task or note:
                    response = telegram_result(conn, task) if task else note
                else:
                    response = ""
            if check_public and not note:
                with self.db.connect() as conn:
                    measured = host_result(conn, task["id"]) if task else None
                known_server = measured and measured["host"] == facts["server_ip"]
                if known_server or (hostname and hostname in text):
                    response = await check_public_studio(
                        client, facts["public_url"], text
                    )
                else:
                    response = "Qaysi servisni nazarda tutyapsiz? Vazifada tashqi tekshiruv manzili ko‘rsatilmagan."
            if response:
                with self.db.connect() as conn:
                    agent = addressed or handoff or replying_to or "supervisor"
                    if task:
                        remember(
                            conn,
                            self.chat_id,
                            self.owner_id,
                            task["id"],
                            "public" if check_public else "task",
                        )
                    publish(
                        conn,
                        self.db,
                        agent,
                        self.chat_id,
                        source_id,
                        response,
                        inbox_id=update["id"],
                    )
                    conn.execute(
                        "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                        (update["id"],),
                    )
                return
        note = ""
        attachment = None
        if "voice" in msg:
            display, note = await self.transcribe(client, msg["voice"], source_role)
            addressed, _, text, _ = self.address(display)
            peer = None
        elif msg.get("photo") or msg.get("document"):
            item = msg["photo"][-1] if msg.get("photo") else msg["document"]
            name = (
                (item.get("file_name") or "telegram.jpg")
                .replace("\\", "/")
                .split("/")[-1][:160]
            )
            kind = "photo" if msg.get("photo") else name.rsplit(".", 1)[-1].lower()
            if kind not in FILES or kind in {"voice", "photo"} and not msg.get("photo"):
                raise ValueError("attachment_type")
            data = await self.download(client, item, source_role)
            if kind == "zip" and not safe_zip(data):
                raise ValueError("unsafe_zip")
            attachment = (
                kind,
                name,
                FILES[kind],
                item["file_id"],
                self.owner_id,
                hashlib.sha256(data).hexdigest(),
                data,
            )
        if msg.get("text") and text.casefold() == "/start":
            note = (
                "Guruh ulandi. Masalan, «DevOps qani?» deb yozing, botni @ bilan belgilang yoki javobiga reply qiling. "
                "Vazifa uchun /task, jamoa holati uchun /status."
            )
        intent = classify(text, bool(attachment))
        # Voice always enters chat. Only typed task requests create board items.
        explicit_task = "voice" not in msg and intent == "task"
        pause = msg.get("text") and text.casefold() in {
            "/pause",
            "/stop",
        }
        if msg.get("text") and text.casefold().startswith("/kod "):
            addressed = addressed or "developer"
        server_check = (
            "devops"
            if msg.get("text")
            and not explicit_task
            and not (addressed or handoff)
            and wants_server_check(text)
            else None
        )
        direct = (
            addressed or handoff or replying_to or server_check or replying_to_bot
        )
        agent = (
            addressed
            or handoff
            or server_check
            or (replying_to if not explicit_task else None)
            or "supervisor"
        )
        if msg.get("text") and not explicit_task and not peer:
            invited = requested_peer(text)
            if invited != agent:
                peer = invited
        silent = self.quiet_now() and not (direct or explicit_task or urgent)
        team_greeting = (
            TEAM_GREETINGS.get(key(text)) if not direct and not silent else None
        )
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute(
                "SELECT 1 FROM projects WHERE id=?", (self.project,)
            ).fetchone():
                raise ValueError("project")
            if attachment:
                stored = conn.execute(
                    "SELECT COALESCE(SUM(length(content)),0) FROM telegram_attachments"
                ).fetchone()[0]
                if stored + len(attachment[-1]) > MAX_STORED:
                    raise ValueError("attachment_storage")
                conn.execute(
                    "INSERT INTO telegram_attachments VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (update["id"], self.project, *attachment, time.time()),
                )
                self.db.event(
                    conn,
                    "attachment_saved",
                    f"Telegram fayli: {attachment[1]}",
                    self.project,
                )
            display += f"\n[TG fayl: {attachment[1]}]" if attachment else ""
            message_id = self.db.id()
            if display:
                conn.execute(
                    "INSERT INTO messages VALUES (?,?,?,?,?)",
                    (message_id, self.project, "owner", display, time.time()),
                )
            if pause:
                conn.execute(
                    "UPDATE tasks SET status='paused',updated_at=? WHERE project_id=? AND status IN ('new','running')",
                    (time.time(), self.project),
                )
                conn.execute(
                    "UPDATE jobs SET status='paused',error_code='owner_pause' WHERE project_id=? AND status IN ('queued','running')",
                    (self.project,),
                )
                note = "Faol va navbatdagi ishlar pauzaga qo‘yildi."
            if intent == "attachment_only" and not silent:
                note = "Fayl saqlandi. Bu bilan nima qilay?"
            contact = addressed and not peer and not attachment and is_role_call(text)
            greeting = intent == "social" and (direct or self.social) and not silent
            if team_greeting:
                available = [
                    row["id"]
                    for row in conn.execute(
                        "SELECT id FROM agents WHERE enabled ORDER BY rowid"
                    )
                    if row["id"] in self.online
                ]
                if available:
                    agent = available[update["id"] % len(available)]
            enabled = conn.execute(
                "SELECT enabled FROM agents WHERE id=?", (agent,)
            ).fetchone()
            if note:
                publish(
                    conn,
                    self.db,
                    agent if addressed else "supervisor",
                    self.chat_id,
                    source_id,
                    note,
                    inbox_id=update["id"],
                )
            elif contact or greeting or team_greeting:
                response = (
                    "Shu yerdaman. Nima gap?"
                    if contact
                    else team_greeting or SOCIAL_REPLIES[text.casefold().rstrip(".! ")]
                )
                if enabled and enabled["enabled"]:
                    conn.execute(
                        "INSERT INTO messages VALUES (?,?,?,?,?)",
                        (self.db.id(), self.project, agent, response, time.time()),
                    )
                    publish(
                        conn,
                        self.db,
                        agent,
                        self.chat_id,
                        source_id,
                        response,
                        inbox_id=update["id"],
                    )
                else:
                    publish(
                        conn,
                        self.db,
                        "supervisor",
                        self.chat_id,
                        source_id,
                        "Bu agent pauzada.",
                        inbox_id=update["id"],
                    )
            elif text and not silent and intent != "social":
                reference, kind = message_id, "message"
                if explicit_task:
                    task_text = TASK_COMMAND.sub("", text, count=1).strip()
                    reference, kind = self.db.id(), "task" if addressed else "team_plan"
                    now = time.time()
                    conn.execute(
                        "INSERT INTO tasks VALUES (?,?,?,?,?,'new',?,?)",
                        (
                            reference,
                            self.project,
                            task_text[:180],
                            task_text,
                            agent,
                            now,
                            now,
                        ),
                    )
                    if kind in TEAM_STAGES:
                        conn.execute(
                            "INSERT INTO team_reviews(task_id) VALUES (?)", (reference,)
                        )
                    remember(conn, self.chat_id, self.owner_id, reference, "task")
                if not enabled or not enabled["enabled"]:
                    if explicit_task:
                        conn.execute(
                            "UPDATE tasks SET status='paused' WHERE id=?", (reference,)
                        )
                    publish(
                        conn,
                        self.db,
                        "supervisor",
                        self.chat_id,
                        source_id,
                        "Bu agent pauzada. Boshqa agentni tanlang.",
                        inbox_id=update["id"],
                    )
                elif self.runtime.queue(conn, self.project, agent, kind, reference):
                    job = conn.execute(
                        "SELECT id FROM jobs WHERE source_kind=? AND reference_id=?",
                        (kind, reference),
                    ).fetchone()
                    conn.execute(
                        "INSERT INTO telegram_routes VALUES (?,?,?,?,NULL)",
                        (
                            job["id"],
                            self.chat_id,
                            source_id,
                            None if explicit_task else peer,
                        ),
                    )
                    conn.execute(
                        "INSERT INTO telegram_job_sources VALUES (?,?)",
                        (job["id"], update["id"]),
                    )
                    if explicit_task:
                        progress = task_progress(conn, reference, "new")
                        outbox_id = publish(
                            conn,
                            self.db,
                            "supervisor",
                            self.chat_id,
                            source_id,
                            progress,
                            inbox_id=update["id"],
                        )
                        conn.execute(
                            "INSERT INTO telegram_progress(task_id,outbox_id,last_text) VALUES (?,?,?)",
                            (reference, outbox_id, progress),
                        )
                else:
                    if explicit_task:
                        conn.execute(
                            "UPDATE tasks SET status='paused' WHERE id=?", (reference,)
                        )
                    publish(
                        conn,
                        self.db,
                        "supervisor",
                        self.chat_id,
                        source_id,
                        "Xabar saqlandi. Pulli AI hozir o‘chiq yoki sozlanmagan.",
                        inbox_id=update["id"],
                    )
            conn.execute(
                "UPDATE telegram_inbox SET status='done',payload='{}' WHERE id=?",
                (update["id"],),
            )

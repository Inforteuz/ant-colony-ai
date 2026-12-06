"""Resolve short owner follow-ups against Telegram and Studio records."""

import json
import re
import time
from urllib.parse import urlsplit

import httpx

from .task_results import TASKS, find_task, key, task_record

ALIASES = {
    "devops": "devops",
    "dev ops": "devops",
    "developer": "developer",
    "dasturchi": "developer",
    "qa": "qa",
    "qa engineer": "qa",
    "security": "security",
    "cybersec": "security",
    "xavfsizlik": "security",
    "supervisor": "supervisor",
}
ROLE = r"(?P<role>" + "|".join(ALIASES) + ")"
HANDOFF = re.compile(
    r"^(?:(?:buni|shuni) )?"
    + ROLE
    + r"(?:(?:dan| dan) sora(?:ng)?|(?:ga| ga) (?:ayt|uzat|yubor)(?:ing)?)$"
)
CALL_WORDS = (
    r"(?:qani )?(?:shu yerdami(?:san|siz)?|bormi(?:san|siz)?"
    r"|(?:chatga )?(?:aloqaga chiq(?:sin|ing)?|chiq(?:sin|ing)?|"
    r"javob ber(?:sin|ing)?|yoz(?:sin|ing)?))"
)
ROLE_CALL = re.compile(
    r"(?:(?:bizni(?:ng)?|bizi|bizani) )?" + ROLE + rf"(?: qani| {CALL_WORDS})?"
)
BARE_CALL = re.compile(rf"(?:qani|{CALL_WORDS})?")
DIRECT_ROLE = re.compile(r"^" + ROLE + r"\s*[,!:—–]\s*", re.IGNORECASE)
PEER_REQUEST = re.compile(
    r"\b" + ROLE + r" ham(?: \w+){0,8} \w{2,}(?:sin|sinlar|salar)\b"
)
SERVER_QUERY = re.compile(
    r"\b(?:ram|operativ|xotira\w*|cpu|protsessor\w*|disk\w*|server\w* (?:holat\w*|yuklam\w*|resurs\w*))\b"
    r"|\bserver\w* (?:\w+ )?(?:tekshir\w*|kor\w*|ko[‘'’`]r\w*)\b"
)
FOLLOWUP = re.compile(
    r"\b(?:webdan|vebdan|studiodan|saytdan) (?:kor\w*|tekshir\w*|top\w*)\b"
    r"|\b(?:tekshiruv\w*|natija\w*|vazifa\w*|ish) (?:bajar\w*|bit\w*|chiq\w*|tayyor\w*)\b"
)
PUBLIC_CHECK = re.compile(
    r"\b(?:tashqaridan|tashqi tarmoqdan|internetdan)\b.*\b(?:javob|ochil\w*|ishlay\w*)\b"
)
OTHER_SERVICE = re.compile(r"\b(?:smtp|imap|pop3|ssh|dns|\d+ port)\b", re.IGNORECASE)
HOST_REFERENCE = re.compile(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)
FOCUS_AGE = 12 * 3600


def requested_role(text):
    match = HANDOFF.fullmatch(key(text))
    return ALIASES[match["role"]] if match else None


def direct_role(text):
    call = ROLE_CALL.fullmatch(key(text))
    if call:
        return ALIASES[call["role"]], ""
    address = DIRECT_ROLE.match(text)
    if address:
        return ALIASES[address["role"].casefold()], text[address.end() :].strip()
    return None, text


def requested_peer(text):
    match = PEER_REQUEST.search(key(text))
    return ALIASES[match["role"]] if match else None


def is_role_call(text):
    return BARE_CALL.fullmatch(key(text)) is not None


def focus_key(chat, owner):
    return f"telegram_task_focus:{chat}:{owner}"


def remember(conn, chat, owner, task_id, kind):
    conn.execute(
        "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (
            focus_key(chat, owner),
            json.dumps({"task_id": task_id, "kind": kind, "at": time.time()}),
        ),
    )


def from_reference(conn, text):
    task, _ = find_task(conn, text)
    if task:
        return task
    normalized = f" {key(text)} "
    projects = [
        row
        for row in conn.execute("SELECT id,name FROM projects")
        if len(key(row["name"]).split()) >= 2 and f" {key(row['name'])} " in normalized
    ]
    if len(projects) == 1:
        return conn.execute(
            TASKS
            + " WHERE t.project_id=? AND t.status!='cancelled' ORDER BY t.created_at DESC,t.rowid DESC LIMIT 1",
            (projects[0]["id"],),
        ).fetchone()
    return None


def resolve_followup(conn, chat, owner, quoted_message_id):
    kind = "task"
    if quoted_message_id is not None:
        quoted = conn.execute(
            "SELECT o.text,j.reference_id,j.source_kind,m.text AS request FROM telegram_outbox o "
            "LEFT JOIN telegram_routes r ON r.chat_id=o.chat_id AND r.message_id=o.reply_to "
            "LEFT JOIN jobs j ON j.id=r.job_id AND j.agent_id=o.agent_id "
            "LEFT JOIN messages m ON m.id=j.reference_id AND m.sender='owner' "
            "WHERE o.chat_id=? AND o.telegram_message_id=? "
            "ORDER BY j.created_at DESC LIMIT 1",
            (chat, quoted_message_id),
        ).fetchone()
        if quoted:
            request = quoted["request"] or ""
            if PUBLIC_CHECK.search(key(request)):
                kind = "public"
            task = (
                task_record(conn, quoted["reference_id"])
                or from_reference(conn, request)
                or from_reference(conn, quoted["text"])
            )
            if task:
                return task, kind
    focus = conn.execute(
        "SELECT value FROM settings WHERE key=?", (focus_key(chat, owner),)
    ).fetchone()
    if focus:
        record = json.loads(focus["value"])
        if time.time() - record["at"] <= FOCUS_AGE:
            task = task_record(conn, record["task_id"])
            if task:
                return task, "public" if kind == "public" else record["kind"]
    for row in conn.execute(
        "SELECT m.text FROM messages m JOIN jobs j ON j.reference_id=m.id AND j.source_kind='message' "
        "JOIN telegram_routes r ON r.job_id=j.id WHERE r.chat_id=? AND m.sender='owner' AND m.created_at>? "
        "ORDER BY m.created_at DESC LIMIT 16",
        (chat, time.time() - FOCUS_AGE),
    ):
        task, _ = find_task(conn, row["text"])
        if task:
            return task, kind
    return None, kind


async def check_public_studio(client, url, owner_text):
    hostname = urlsplit(url).hostname
    targets = {m.group(1).casefold() for m in HOST_REFERENCE.finditer(owner_text)}
    if OTHER_SERVICE.search(owner_text) or targets - {hostname}:
        return "Tashqi holat uchun shu Studio’ning HTTPS manzili biriktirilgan. Qaysi servisni tekshirmoqchisiz?"
    if urlsplit(url).scheme != "https" or not hostname:
        return "Studio uchun ommaviy HTTPS manzil sozlanmagan."
    try:
        response = await client.get(
            url.rstrip("/") + "/health/ready", timeout=5, follow_redirects=False
        )
        status = response.status_code
        ready = status == 200 and response.json().get("status") == "ready"
    except (httpx.HTTPError, ValueError, AttributeError):
        return f"{hostname} HTTPS tekshiruviga server tarmog‘idan javob kelmadi."
    state = "ishlayapti" if ready else "tayyorlik tekshiruvi o‘tmadi"
    return f"{hostname} · HTTP {status}, {state}. So‘rov Studio ishlayotgan server tarmog‘idan yuborildi."


def wants_server_check(text):
    return SERVER_QUERY.search(key(text)) is not None


ROLL_CALL = re.compile(
    r"\bkim(?:lar)? (?:bor|bosh|shu yerda|ishlayapti|ishlayapti)\b"
    r"|\bhamma(?:miz|ngiz)? (?:shu yerda|bormi|shu yerdami)\b|^(?:hey |salom )?jamoa$"
)


def is_roll_call(text):
    return ROLL_CALL.search(key(text)) is not None

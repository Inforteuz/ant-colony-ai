"""Task output shared by private Studio and owner-only Telegram lookups."""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .team import TASK_KINDS_SQL
from .telegram_status import TASK_STATUS

LOOKUP_COMMAND = re.compile(r"^/vazifa(?:\s|$)", re.IGNORECASE)
LATEST = re.compile(r"\b(?:oxirgi|songgi|latest|last)\b")
TASK_WORD = re.compile(r"\b(?:vazifa\w*|task\w*)\b")
LOOKUP_WORD = re.compile(
    r"\b(?:natija\w*|qani|holat\w*|vazifa\w*|bergan\w*|topshir\w*|boldi)\b"
)
TASKS = (
    "SELECT t.id,t.project_id,t.title,t.status,t.agent_id,p.name AS project_name "
    "FROM tasks t JOIN projects p ON p.id=t.project_id"
)


def task_record(conn, task_id):
    return conn.execute(TASKS + " WHERE t.id=?", (task_id,)).fetchone()


def replies_for(conn, task_id):
    replies = conn.execute(
        f"SELECT j.id AS job_id,m.id,m.sender,m.text,m.created_at FROM jobs j "
        "JOIN team_replies r ON r.job_id=j.id "
        "JOIN messages m ON m.id=r.message_id AND m.project_id=j.project_id "
        f"WHERE j.reference_id=? AND j.source_kind IN {TASK_KINDS_SQL} "
        "AND j.status='done' ORDER BY m.created_at",
        (task_id,),
    ).fetchall()
    if replies:
        return [dict(row) for row in replies]

    # Before direct replies were linked, the save step and its single message
    # shared one transaction. Recover only a unique same-role reply in that window.
    legacy = conn.execute(
        "SELECT j.id,j.project_id,j.agent_id,s.id AS save_step,s.created_at AS saved_at "
        "FROM jobs j JOIN job_steps s ON s.job_id=j.id AND s.step='saved' "
        "WHERE j.reference_id=? AND j.source_kind='task' AND j.status='done' "
        "ORDER BY s.id DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if legacy is None:
        return []
    response = conn.execute(
        "SELECT created_at FROM job_steps WHERE job_id=? AND step='response' AND id<? "
        "ORDER BY id DESC LIMIT 1",
        (legacy["id"], legacy["save_step"]),
    ).fetchone()
    if response is None:
        return []
    matches = conn.execute(
        "SELECT id,sender,text,created_at FROM messages WHERE project_id=? AND sender=? "
        "AND created_at BETWEEN ? AND ? LIMIT 2",
        (
            legacy["project_id"],
            legacy["agent_id"],
            response["created_at"],
            legacy["saved_at"],
        ),
    ).fetchall()
    return [{**dict(matches[0]), "job_id": legacy["id"]}] if len(matches) == 1 else []


def host_result(conn, task_id):
    row = conn.execute(
        "SELECT host,recorded_at,measurements FROM task_host_checks WHERE task_id=?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "host": row["host"],
        "recorded_at": row["recorded_at"],
        **json.loads(row["measurements"]),
    }


def key(value):
    value = re.sub(r"['’‘ʻʼ`]", "", value.casefold())
    return " ".join(re.findall(r"\w+", value))


def find_task(conn, text):
    explicit = LOOKUP_COMMAND.match(text)
    query = key(text[explicit.end() :] if explicit else text)
    if (explicit and not query) or (LATEST.search(query) and TASK_WORD.search(query)):
        found = conn.execute(
            TASKS + " ORDER BY t.created_at DESC,t.rowid DESC LIMIT 1"
        ).fetchone()
        return found, "Hali vazifa yo‘q." if found is None else ""
    if not explicit and not LOOKUP_WORD.search(query) and not text.endswith("?"):
        return None, ""
    matches = [
        row
        for row in conn.execute(TASKS + " ORDER BY t.created_at DESC,t.rowid DESC")
        if key(row["title"])
        and (
            (explicit and key(row["title"]) == query)
            or (
                len(key(row["title"]).split()) >= 2
                and f" {key(row['title'])} " in f" {query} "
            )
        )
    ]
    if not matches:
        return None, "Vazifa topilmadi. To‘liq nomini yuboring." if explicit else ""
    longest = max(len(key(row["title"])) for row in matches)
    matches = [row for row in matches if len(key(row["title"])) == longest]
    scoped = [row for row in matches if f" {key(row['project_name'])} " in f" {query} "]
    matches = scoped or matches
    projects = list(dict.fromkeys(row["project_name"] for row in matches))
    if len(projects) > 1:
        return None, "Qaysi loyihadagi vazifa? " + ", ".join(projects[:4])
    return matches[0], ""


def telegram_result(conn, task):
    lines = [
        f"**{task['title']}**",
        f"{task['project_name']} · {TASK_STATUS.get(task['status'], task['status'])}",
    ]
    measured = host_result(conn, task["id"])
    if measured:
        recorded = datetime.fromtimestamp(
            measured["recorded_at"], ZoneInfo("Asia/Tashkent")
        )
        lines.extend(
            [
                f"Server o‘lchovi · {measured['host']} · {recorded:%H:%M} UZT",
                f"RAM · {measured['ram_available_gib']} / {measured['ram_total_gib']} GiB bo‘sh",
                f"Disk / · {measured['disk_available_gib']} / {measured['disk_total_gib']} GiB bo‘sh",
                f"CPU · {measured['cpu_idle_pct']}% bo‘sh ({measured['vcpus']} vCPU, {measured['cpu_sample_seconds']} soniya)",
            ]
        )
    else:
        replies = replies_for(conn, task["id"])
        if replies:
            lines.extend(["", replies[-1]["text"][:2200]])
        else:
            lines.append("Hozircha saqlangan natija yo‘q.")
    return "\n".join(lines)

"""Public job and task state for the owner’s Telegram group."""

import time

STAGES = {
    "message": "chat javobi",
    "telegram_peer": "hamkasb javobi",
    "task": "vazifa",
    "team_plan": "reja",
    "team_first": "yechim",
    "team_second": "tekshiruv",
    "team_third": "qo‘shimcha tekshiruv",
    "team_summary": "xulosa",
}
JOB_STATUS = {
    "queued": "navbatda",
    "running": "javob tayyorlayapti",
    "done": "tayyor",
    "paused": "pauzada",
    "failed": "xato chiqdi",
    "cancelled": "bekor qilingan",
}
RUNNING_STEPS = {
    "context": "loyiha ma’lumotlarini yig‘ayapti",
    "request": "javob tayyorlayapti",
    "response": "javobni saqlayapti",
}
TASK_STATUS = {
    "new": "Navbatda",
    "running": "Jarayonda",
    "clarification": "Sizdan javob kutilmoqda",
    "review": "Ko‘rib chiqishga tayyor",
    "done": "Yakunlandi",
    "paused": "Pauzada",
    "error": "Xato chiqdi",
    "cancelled": "Bekor qilindi",
}
TRACKING_AGE = 2 * 86400
STEP_SQL = (
    "(SELECT s.step FROM job_steps s WHERE s.job_id=j.id ORDER BY s.id DESC LIMIT 1)"
)


def job_description(job):
    state = JOB_STATUS[job["status"]]
    if job["status"] == "running":
        state = RUNNING_STEPS.get(job["step"], state)
    return f"{STAGES.get(job['source_kind'], 'ish')} · {state}"


def team_status(conn, project_id):
    project = conn.execute(
        "SELECT name FROM projects WHERE id=?", (project_id,)
    ).fetchone()
    if not project:
        return "Guruhga bog‘langan loyiha topilmadi."
    agents = conn.execute(
        "SELECT id,name,enabled FROM agents ORDER BY rowid"
    ).fetchall()
    active = {}
    for row in conn.execute(
        f"SELECT j.agent_id,j.source_kind,j.status,{STEP_SQL} AS step FROM jobs j "
        "WHERE j.project_id=? AND j.status IN ('queued','running') "
        "ORDER BY j.status='running' DESC,j.created_at",
        (project_id,),
    ):
        active.setdefault(row["agent_id"], row)
    lines = [f"**Jamoa holati** · {' '.join(project['name'].split())}"]
    for agent in agents:
        job = active.get(agent["id"])
        state = (
            job_description(job)
            if job
            else "kutmoqda"
            if agent["enabled"]
            else "pauzada"
        )
        lines.append(f"• {agent['name']} · {state}")
    counts = {
        row["status"]: row["total"]
        for row in conn.execute(
            "SELECT status,count(*) AS total FROM tasks WHERE project_id=? "
            "AND status IN ('clarification','review') GROUP BY status",
            (project_id,),
        )
    }
    if counts.get("clarification"):
        lines.append(f"Sizdan javob kutayotgan vazifa · {counts['clarification']}")
    if counts.get("review"):
        lines.append(f"Ko‘rib chiqishga tayyor · {counts['review']}")
    return "\n".join(lines)


def task_progress(conn, task_id, task_status):
    jobs = conn.execute(
        f"SELECT a.name,j.source_kind,j.status,{STEP_SQL} AS step FROM jobs j "
        "JOIN agents a ON a.id=j.agent_id WHERE j.reference_id=? "
        "AND j.source_kind IN ('task','team_plan','team_first','team_second','team_third','team_summary') "
        "ORDER BY j.created_at",
        (task_id,),
    ).fetchall()
    lines = [f"**Vazifa jarayoni** · {TASK_STATUS[task_status]}"]
    lines.extend(f"• {job['name']} · {job_description(job)}" for job in jobs)
    return "\n".join(lines)


def next_progress(conn, project_id, chat_id):
    for row in conn.execute(
        "SELECT p.task_id,p.last_text,t.status,o.telegram_message_id "
        "FROM telegram_progress p JOIN tasks t ON t.id=p.task_id "
        "JOIN telegram_outbox o ON o.id=p.outbox_id "
        "WHERE p.closed=0 AND t.project_id=? AND o.chat_id=? AND o.status='sent' "
        "AND o.telegram_message_id IS NOT NULL AND o.created_at>? ORDER BY o.created_at",
        (project_id, chat_id, time.time() - TRACKING_AGE),
    ).fetchall():
        text = task_progress(conn, row["task_id"], row["status"])
        if text != row["last_text"]:
            return row, text
    return None

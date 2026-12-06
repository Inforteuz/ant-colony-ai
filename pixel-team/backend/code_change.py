"""Owner-approved code proposals: parse, validate, store and publish as a pull request."""

import base64
import json
import re
import time
from urllib.parse import quote

from .github import GitHubError, validate_repository

PR_REQUEST = re.compile(
    r"\b(?:pr|pull request\w*)\b.{0,60}\b(?:och\w*|tayyorla\w*|yarat\w*|yoz\w*|open|create)\b"
    r"|\b(?:och\w*|tayyorla\w*|yarat\w*|open|create)\b.{0,60}\b(?:pr|pull request\w*)\b",
    re.IGNORECASE,
)
FILE_ACTION = re.compile(
    r"\b(?:yarat\w*|qo[‘'’`]sh\w*|o[‘'’`]zgartir\w*|yoz\w*|yangila\w*|tuzat\w*|create|add|update)\b",
    re.IGNORECASE,
)
PATH_TOKEN = re.compile(r"(?<![\w./-])((?:[\w-]+/)*[\w-]+\.[A-Za-z0-9]{1,6})(?![\w/-])")
BLOCK = re.compile(r"<<<FILE ([^\n>]{1,200})>>>\r?\n(.*?)\r?\n?<<<END>>>", re.DOTALL)
MAX_FILES = 5
MAX_FILE_CHARS = 16_000
PR_OUTPUT_TOKENS = 2500
FORMAT_RULES = (
    "The owner asked you to prepare a pull request. Reply with one short summary line (the PR title), "
    "then each changed or new file as a complete block, exactly:\n"
    "<<<FILE relative/path.ext>>>\nfull new file content\n<<<END>>>\n"
    f"At most {MAX_FILES} files, each under {MAX_FILE_CHARS} characters, complete file content, no diff syntax. "
    "Change only what the request needs. Never touch .github/, secrets or .env files. "
    "If a file's current content is not provided above, the file does not exist yet: create it from scratch. "
    "Never ask the owner to send file content. "
    "A human reviews and approves before anything is published."
)


def wants_pull_request(text):
    """An explicit PR request, or a request to create/change a named repository file."""
    return bool(
        PR_REQUEST.search(text)
        or (FILE_ACTION.search(text) and requested_paths(text))
    )


def safe_path(path):
    path = path.strip()
    parts = path.split("/")
    if (
        not path
        or len(path) > 200
        or "\\" in path
        or path.startswith("/")
        or any(p in {"", ".", ".."} or p.startswith(".git") for p in parts)
        or any(p.startswith(".env") for p in parts)
        or not re.fullmatch(r"[\w./-]+", path)
    ):
        raise ValueError("path")
    return path


def parse_proposal(text):
    """Return (summary, files) or None when the reply has no file blocks."""
    matches = list(BLOCK.finditer(text))
    if not matches:
        return None
    if len(matches) > MAX_FILES:
        raise ValueError("count")
    files, seen = [], set()
    for match in matches:
        path = safe_path(match[1])
        if path in seen or len(match[2]) > MAX_FILE_CHARS or not match[2].strip():
            raise ValueError("file")
        seen.add(path)
        files.append((path, match[2] if match[2].endswith("\n") else match[2] + "\n"))
    summary = " ".join(BLOCK.sub("", text).split())[:200]
    return summary or "Kod o‘zgarishi", files


def requested_paths(text):
    found = []
    for match in PATH_TOKEN.finditer(text):
        try:
            path = safe_path(match[1])
        except ValueError:
            continue
        if path not in found:
            found.append(path)
    return found[:MAX_FILES]


def save(conn, db, project_id, agent_id, summary, files):
    proposal_id = db.id()
    conn.execute(
        "INSERT INTO code_proposals(id,project_id,agent_id,title,files,status,created_at) "
        "VALUES (?,?,?,?,?,'proposed',?)",
        (
            proposal_id,
            project_id,
            agent_id,
            summary,
            json.dumps(files, ensure_ascii=False),
            time.time(),
        ),
    )
    db.event(conn, "code_proposal", f"Kod taklifi: {summary[:80]}", project_id)
    return proposal_id


def listing(conn, project_id):
    return [
        {**dict(row), "files": [f[0] for f in json.loads(row["files"])]}
        for row in conn.execute(
            "SELECT id,agent_id,title,files,status,pr_url,error,created_at FROM code_proposals "
            "WHERE project_id=? ORDER BY created_at DESC LIMIT 20",
            (project_id,),
        )
    ]


async def initial_commit(github, client, prefix, proposal):
    """An empty repository has no branch to fork. The approved files become its first commit."""
    for path, content in json.loads(proposal["files"]):
        await github.write(
            client,
            "PUT",
            f"{prefix}/contents/{quote(path, safe='/')}",
            {
                "message": f"{proposal['title'][:60]}: {path}",
                "content": base64.b64encode(content.encode()).decode(),
            },
        )
    return f"https://github.com/{prefix.removeprefix('/repos/')} (repo bo‘sh edi, birinchi commit yozildi)"


async def publish_pull_request(github, project_id, proposal):
    """Create a branch from the default branch, commit the files, open a PR. Never merges."""
    config = github.db.setting(f"github:{project_id}", {})
    if not config.get("repository"):
        raise ValueError("GitHub repozitoriysi ulanmagan")
    if not config.get("encrypted_token"):
        raise ValueError("Yozish huquqli GitHub token kerak (Sozlamalar → GitHub)")
    repo = validate_repository(config["repository"])
    prefix = f"/repos/{repo}"
    branch = f"pixel-team/{proposal['id'][:8]}"
    async with github.client(github.token(config["encrypted_token"])) as client:
        meta = await github.read(client, prefix)
        default = meta["default_branch"]
        try:
            base = await github.read(
                client, f"{prefix}/git/ref/heads/{quote(default)}"
            )
        except GitHubError as error:
            if error.status not in {404, 409}:
                raise
            return await initial_commit(github, client, prefix, proposal)
        await github.write(
            client,
            "POST",
            f"{prefix}/git/refs",
            {"ref": f"refs/heads/{branch}", "sha": base["object"]["sha"]},
        )
        for path, content in json.loads(proposal["files"]):
            uri = f"{prefix}/contents/{quote(path, safe='/')}"
            payload = {
                "message": f"{proposal['title'][:60]}: {path}",
                "content": base64.b64encode(content.encode()).decode(),
                "branch": branch,
            }
            try:
                existing = await github.read(
                    client, f"{uri}?ref={quote(branch, safe='')}"
                )
                payload["sha"] = existing["sha"]
            except GitHubError as error:
                if error.status != 404:
                    raise
            await github.write(client, "PUT", uri, payload)
        pull = await github.write(
            client,
            "POST",
            f"{prefix}/pulls",
            {
                "title": proposal["title"][:100],
                "head": branch,
                "base": default,
                "body": "Pixel Team agenti tayyorlagan taklif. Egasi Studio'da tasdiqlagan; "
                "merge qilishdan oldin kodni ko‘rib chiqing.",
                "draft": True,
            },
        )
    return pull["html_url"]


def latest_pending(conn, project_id, prefix=""):
    return conn.execute(
        "SELECT * FROM code_proposals WHERE project_id=? AND status='proposed' AND id LIKE ? "
        "ORDER BY created_at DESC LIMIT 1",
        (project_id, prefix.replace("%", "").replace("_", "") + "%"),
    ).fetchone()


def reject(db, proposal_id):
    with db.connect() as conn:
        return bool(
            conn.execute(
                "UPDATE code_proposals SET status='rejected' WHERE id=? AND status='proposed'",
                (proposal_id,),
            ).rowcount
        )


async def approve(db, github, proposal_id):
    """Publish a pending proposal. Returns the PR URL or raises ValueError(owner-facing text)."""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM code_proposals WHERE id=?", (proposal_id,)
        ).fetchone()
        if not row or row["status"] != "proposed":
            raise LookupError("Taklif allaqachon ko‘rib chiqilgan yoki topilmadi")
        conn.execute(
            "UPDATE code_proposals SET status='publishing' WHERE id=?", (proposal_id,)
        )
    try:
        url = await publish_pull_request(github, row["project_id"], dict(row))
    except (GitHubError, ValueError) as error:
        detail = (
            str(error)
            if isinstance(error, ValueError)
            else f"GitHub rad etdi (HTTP {error.status}). Token yozish huquqini tekshiring."
        )
        with db.connect() as conn:
            conn.execute(
                "UPDATE code_proposals SET status='proposed',error=? WHERE id=?",
                (detail, proposal_id),
            )
        raise ValueError(detail) from None
    with db.connect() as conn:
        conn.execute(
            "UPDATE code_proposals SET status='opened',pr_url=?,error=NULL WHERE id=?",
            (url, proposal_id),
        )
        db.event(conn, "pull_request", "Pull request ochildi.", row["project_id"])
    return url

# Pixel Team

Version 0.3 adds concise final-answer prompting, safe GitHub-Flavored Markdown
rendering, and explicit runtime-location context for every agent. It is deployed at
**https://tasksflow.uz**. See `docs/OPERATIONS.md` for service, backup and rollback
details.

An independent local web studio inspired by the top-down pixel office in
[Pixel Agents](https://github.com/pixel-agents-hq/pixel-agents). This application
does not import Ant Colony code, UI, runtime data, tools or provider drivers.
The security module carries forward the owner-access code authored in this chat.
All office furniture and characters are original Canvas pixel drawings; no
Pixel Agents sprite sheet, furniture pack or illustration is copied.

## Run locally

Python 3.11+ and Node.js 20.19+ or 22.12+ are required.

```bash
cd /Users/apple/Desktop/it-team/pixel-team
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
cd web
npm ci
npm run build
cd ..
.venv/bin/python run.py
```

Open <http://127.0.0.1:8090>. The first launch generates a random local owner
password, saves its scrypt hash in private `.env`, and writes the password to
`data/local-password.txt` with mode 0600. Read that local file to sign in; do not
publish it. Sessions persist and can be revoked by signing out. Do not share the
password or add `.env` or `data/` to git. There is no default password.

To deliberately replace the owner password, stop the server, generate a new
scrypt hash with `backend.security.hash_password` in a local interactive Python
session, replace `PIXEL_ADMIN_PASSWORD_HASH` in private `.env`, and restart.
Changing the hash invalidates old sessions. Do not place raw passwords in argv.

## What works now

- Original top-down office: five characters, idle walks, selection labels,
  hand-drawn desks, bookshelves, lounge, kitchen and a sleeping cat.
- Office controls: pause/resume, grid, zoom and fullscreen where supported.
  Reduced-motion browser preference defaults the scene to paused.
- Five logical AI roles: Supervisor, Developer, QA Engineer, DevOps, Security.
  Agent model/persona/enabled settings persist. They are not connected Telegram bots yet.
- Independent projects, per-project chat and task lists in SQLite with WAL,
  foreign keys and a versioned migration. Restart preserves messages and tasks.
- Task creation, agent assignment, board filters and idempotent cancellation.
- Owner login, HttpOnly/SameSite cookies, CSRF/origin/Host checks, durable login
  throttling and sanitized audit events. No command execution or deployment API.
- DeepSeek configuration stored encrypted, using a private local key. Configuration
  save does not test credentials, contact the provider or start paid requests.
- Agent answers use rendered GFM Markdown and explicit no-chain-of-thought,
  concise-response rules. Reasoning wrappers are discarded before persistence.
- Agents receive the configured public URL, environment, server host/IP and a strict
  text-only capability boundary. They still cannot inspect or operate that server.
- Responsive layout with a mobile chat drawer and agent details.

## What is intentionally still pending

This is an API text assistant and durable-state foundation, not the completed MVP.
DeepSeek chat can address any of the five roles. Tasks generate reviewable proposals,
not actual code execution. Measured tokens and conservative reservations enforce
monthly call/token limits. Currency prices are not guessed. There are no automatic
paid retries. The owner can stop new paid calls from Settings.

Telegram transport, ZIP ingestion, filesystem/CLI executors, autonomous peer
conversations and GitHub PR/CI integration remain pending. Pixel walking is ambient
animation; working state reflects actual API turns.

The old application remains in the parent directory as reference/history. Its
integration features are not silently used or represented as implemented here.
See `docs/ARCHITECTURE.md` for the next implementation boundaries.

## Develop and verify

For frontend hot reload, start the API on 8090, then run `npm run dev` in `web`.
Set local `APP_PUBLIC_URL` to the Vite origin while using the dev proxy so mutation
Origin checks match. Restore `http://127.0.0.1:8090` for the built frontend.

```bash
.venv/bin/python -m pytest tests -q
cd web
npm run build
```

`web/package-lock.json` and both hash-locked Python requirement files are checked
in. Browser acceptance checks were performed using the built frontend with local
API storage. No external accounts or API credentials are needed to verify it.

## Private data and deployment

Default data lives under `pixel-team/data/`; `PIXEL_DATA_DIR` can place it outside
an immutable release. Preserve both SQLite databases, their WAL state via a
consistent backup, and `provider.key`. The encryption key must be protected
separately from exported database backups. The startup script binds only loopback.

The current slice is deployed behind HTTPS as a dedicated unprivileged systemd
service with bounded memory/CPU, encrypted provider configuration, backup/restore
and rollback. The login and configuration encryption remain access controls, not a
sandbox. Telegram, external code execution, GitHub automation and production deploy
actions are still deliberately unimplemented.

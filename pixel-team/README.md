# Pixel Team

Pixel Team is a private AI team studio with a pixel office, project chat,
and an optional five-bot Telegram bridge. Version 0.6 adds a per-agent activity
timeline, a restricted staging runner and formatted Telegram replies.

Use the team review checkbox on a new web task for a bounded proposal review.
The Supervisor asks for missing requirements, or routes through up to two
relevant specialists and gives a summary. The board shows clarification
requests and accepts the owner's answer. The five role guides are versioned
in backend/skills. Team review uses the assigned providers’ JSON response mode.

An independent local web studio inspired by the top-down pixel office in
[Pixel Agents](https://github.com/pixel-agents-hq/pixel-agents). This application
does not import Ant Colony code, UI, runtime data, tools or provider drivers.
The security module carries forward the owner-access code authored in this chat.
All office furniture and characters are original Canvas pixel drawings; no
Pixel Agents sprite sheet, furniture pack or illustration is copied.

## Run locally

Python 3.11+ and Node.js 20.19+ or 22.12+ are required.

```bash
cd pixel-agents-team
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
  Agent model, persona, call limits, and enabled settings persist.
- Independent projects, per-project chat and task lists in SQLite with WAL,
  foreign keys and a versioned migration. Restart preserves messages and tasks.
- Task creation, assignment, pause, retry, cancellation, and explicit owner completion.
- Owner login, HttpOnly/SameSite cookies, CSRF/origin/Host checks, durable login
  throttling and sanitized audit events.
- DeepSeek remains the default. Add an OpenAI-compatible HTTPS provider in
  Settings, then assign a provider and optional model override per agent.
  Each credential is encrypted separately. The model-catalog test makes
  no completion request. Extra provider origins may be enabled by the operator
  via the space-separated PIXEL_PROVIDER_ORIGINS setting.
  On single-provider installations, set `PIXEL_PROVIDER_LOCK` to
  `provider-id=https://provider.example/v1` to require that exact provider and
  endpoint for all five roles.
  OpenAI-compatible gateways that accept Claude's disabled-thinking flag can
  be listed by provider ID in `PIXEL_CLAUDE_COMPACT_PROVIDERS`. Visible answers
  stay short, while the request cap leaves room for provider-reported reasoning.
- Agent answers use rendered GFM Markdown and explicit no-chain-of-thought,
  concise-response rules. Reasoning wrappers are discarded before persistence.
- Agents receive the configured server facts. Runner-related questions can include
  recent recorded results for the active project. The owner launches registered
  server actions from the Runner tab.
- Studio has light and dark themes, a dedicated chat page, a mobile navigation bar
  and an activity view with per-role steps and the recorded model per turn.
  The office overview links directly to recent task results.

## Telegram and voice

Create five bots with BotFather and add them to a private group or supergroup.
Each bot polls its own Telegram updates. Disable the Supervisor's group privacy
mode for general group messages and voice notes. The four other bots can leave
privacy enabled for directed replies and bot commands. Remove existing webhooks
from all five bots before starting the pollers. Studio Settings shows which
bots are polling. Pixel Team processes only the configured owner's messages
in the configured private group.

Set these variables in the private service environment, never in the repository:

    TELEGRAM_ALLOWED_CHAT_ID=
    OWNER_TELEGRAM_USER_ID=
    TELEGRAM_PROJECT_ID=default
    TELEGRAM_QUIET_HOURS=1
    TELEGRAM_SOCIAL=0
    TELEGRAM_AUTO_PEER=1
    TELEGRAM_OWNER_MENTIONS=1
    BOT_SUPERVISOR_TOKEN=
    BOT_DEVELOPER_TOKEN=
    BOT_QA_TOKEN=
    BOT_DEVOPS_TOKEN=
    BOT_SECURITY_TOKEN=
    PIXEL_TRANSCRIPTION_KEY=

Voice is optional. When configured, the group owner's OGG audio (up to 2 minutes,
12 calls per 24 hours) is sent to Gemini for transcription. The transcript is
saved as ordinary chat. The audio bytes are not retained by Pixel Team.
The Studio switch for paid AI calls also disables transcription. Use a key
authorized for audio, separate from the offline dataset generation.

Use `@qa`, mention the bot's Telegram username, or reply to it to continue
with that role. A call such as `DevOps qani?` gets a short reply from DevOps
without a model request. `@developer+qa` asks for a Developer proposal and one
QA reply. `/task` starts a team review and `/task@bot_username` assigns that
role. `/pause` pauses the project. Directed messages, typed tasks, and
`/urgent` work during quiet hours. With social replies enabled, undirected
greetings and thanks also get a brief local reply outside quiet hours.

An agent can bring in one colleague when a different specialty can add a
concrete check. Automatic checks run only in response to an owner message,
at most once every 12 minutes and five times per 24 hours. The colleague sees
the original question and the first reply. Its answer cannot invite another
agent. Each AI reply still counts toward the shared provider budget.

When a turn needs an important decision from the owner, Telegram tags the
account verified against `OWNER_TELEGRAM_USER_ID`. A username is learned from
the owner's messages. Telegram can link the configured account by ID if it
has no username. Decisions still appear as replies during the 10-minute
mention cooldown. Set either feature's environment switch to `0` to disable it.

`/status` reports the linked project's five roles from the job queue. Telegram
tasks get one progress message, which Supervisor edits as roles and stages
change. Both the status reply and progress updates use zero model requests.

Use `/vazifa` for the latest Studio task or `/vazifa <title>` to look up its
saved result across projects. The responding bot shows Telegram's typing
indicator while a Telegram turn runs. In Studio, open the task title to read
its results. Linux operators can enable read-only host checks on DevOps tasks
with `PIXEL_TASK_HOST_CHECKS=1` in the service environment.

Telegram remembers the task under discussion. A reply asking whether the check
finished or asking to read Studio uses that task record. Plain requests such as
`DevOpsdan so‘ra` can route to the selected bot. A supported public health check
uses Studio’s configured HTTPS URL and identifies the probe’s network.

## Unprompted reports

With `PIXEL_TASK_HOST_CHECKS=1`, DevOps checks the host every five minutes with zero model requests. It posts in the group when free RAM drops below 8%, free disk below 10% or the public `/health/ready` fails, repeats at most every six hours and reports recovery. Supervisor tells the group when the monthly AI budget is 80% used, when it is exhausted and when paid calls are switched off.

## GitHub

Connect one repository per project in Studio **Settings → GitHub**. Public
repositories work with the token field empty. A valid scoped token for a
private repository is stored encrypted. Ask an agent about GitHub commits,
open PRs or CI. To read an individual file, use a request like
`@developer GitHub fayl: README.md`. GitHub reads are read-only.

**Pull requests from Developer.** Ask `@developer README.md ga ... qo‘shib PR och`.
Developer replies with complete file blocks (at most 5 files, 16,000 characters each; never
`.github/`, `.env` or paths outside the repository). Studio saves the reply as a
proposal under Runner → Kod takliflari. In Telegram the owner answers `/tasdiq` (publish the latest proposal, or `/tasdiq <id-prefix>`) or `/rad`. Nothing leaves Studio until the owner
approves it. Approval creates a `pixel-team/<id>` branch from the default
branch, commits the files and opens a **draft** pull request. Studio never writes to
the default branch and never merges. The stored GitHub token needs Contents and
Pull requests write access for that repository; without it approval fails and the
proposal stays pending. PR turns allow 2,500 output tokens.

For pinning, give only the Supervisor bot the Telegram **Pin messages** right.
The owner replies to a message with `/pin`. Agent formatting is rendered in
Telegram. The owner can download saved Telegram attachments in Settings. ZIPs
are validated by path and size before storage.

Chat sends up to four recent excerpts plus the full current request, one short
role- and intent-matched style example and optional project notes to the assigned provider. Settings show
reported cache hits and per-agent usage. Paid calls and output are bounded.
See [dataset](dataset) for the synthetic Uzbek, Russian and mixed examples.

See [self hosting](docs/SELF_HOSTING.md) for separate partner installations and
read-only project context on each server.

## Staging runner

The owner can prepare, validate, build, publish and roll back a static staging
page in a separately configured project. Every action is a registered command
under a dedicated Linux account. Both the preview and the command history are
available in Studio. See [Runner](docs/RUNNER.md).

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

Default data lives under `data/`; `PIXEL_DATA_DIR` can place it outside
an immutable release. Preserve both SQLite databases, their WAL state via a
consistent backup, and `provider.key`. The encryption key must be protected
separately from exported database backups. The startup script binds only loopback.

The current slice is deployed behind HTTPS as a dedicated unprivileged systemd
service with bounded memory/CPU, encrypted provider configuration, backup/restore
and rollback. The login and configuration encryption remain access controls, not a
sandbox. External code execution, GitHub automation and production deploy
actions are still deliberately unimplemented.

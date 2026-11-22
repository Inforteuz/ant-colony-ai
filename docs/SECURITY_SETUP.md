# Owner access: local setup and operating boundary

This is iteration 1, not the completed Telegram Team MVP. No bots, provider
accounts, GitHub changes or VPS deployments are configured by this slice.

## Start locally

Use Python 3.11+ (local verification used 3.13.12).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.lock
cp .env.example .env
chmod 600 .env
python -m ant_colony.admin
```

The last command prompts twice without echoing the password and prints a salted
scrypt hash. Copy the generated `ANT_ADMIN_PASSWORD_HASH='...'` line into your
private `.env`. Do not use a default/sample password. At least 12 characters are
required. Never paste the raw password into a shell command or public chat.

```bash
python run.py
```

Open <http://127.0.0.1:8080>. Use that same hostname consistently; if using
`localhost`, change `APP_PUBLIC_URL` accordingly. A blank password hash locks
the application: the login page explains local setup, private endpoints return
401, and readiness returns 503. No unauthenticated setup endpoint exists.
After login, **Chiqish** revokes the session in SQLite and deletes the cookie.

Changing the hash and restarting invalidates old sessions. To immediately revoke
all sessions without changing the password, stop the service, back up the data,
then delete rows from `auth_sessions` in `ANT_DATA_DIR/auth.sqlite3`; restart.
Do not delete the whole database: it also contains throttling and audit records.

## Access contract

- All application routes are owner-only, including docs/openapi, static studio
  assets, SSE, downloads, provider settings and usage exports.
- Public allowlist: `/login`, its two CSS/JS files, `/api/auth/login`,
  `/api/auth/status`, `/health/live`, `/health/ready`.
- JSON login returns an opaque HttpOnly, SameSite=Strict cookie. Secure is enabled
  for HTTPS/production. Only the token hash is stored in SQLite. Sessions have an
  absolute lifetime (default 12 hours, configurable 5 minutes–24 hours).
- Authenticated status returns the session's CSRF token. Every POST/PATCH/PUT/
  DELETE needs `X-CSRF-Token`; a different Origin or cross-site Fetch Metadata is
  rejected even with the token. Login requires JSON and checks Origin too.
- SSE GET uses the same HttpOnly cookie. No query-string bearer tokens.
- Five login attempts per TCP peer in 15 minutes, plus 50 globally, persist across
  restart. Reservations are atomic before scrypt work; successful logins also
  consume attempts. No arbitrary `X-Forwarded-For` is trusted by application code.
- `/api/terminal/*` and modifying `/api/deploy/*` requests always return 403 for
  authenticated callers. There is no browser setting that re-enables them.
- `/api/security/audit` returns the latest 200 events to the owner. Mutations and
  explicit login outcomes are recorded with UTC epoch time, actor, route template
  and HTTP status. Bodies, query strings, tokens and passwords are excluded.
- Same-origin browser requests only; wildcard CORS was removed. Standard security
  headers include no-store, nosniff, frame denial and HSTS on HTTPS.

## Production configuration boundary

Production fails startup without both a password hash and an HTTPS
`APP_PUBLIC_URL`. `run.py` rejects public development binds and wildcard trusted
proxies. Keep the backend bound to `127.0.0.1`, and have your HTTPS reverse proxy
preserve `Host`. Only the public hostname and loopback hosts are accepted. Restrict
`ANT_TRUSTED_PROXIES` to the actual proxy IPs; never use `*`.

Set `ANT_DATA_DIR`, `ANT_WORKSPACE_DIR`, `PROJECTS_BASE_DIR` and
`ANT_SECRET_KEY_FILE` to persistent private locations outside the release tree.
The `.env` loader now runs before path selection. Keep .env and master key 0600;
the auth database is created 0600. Use one backend process on the initial VPS.

Before any real deployment, finish the pending gates in `IMPLEMENTATION_PLAN.md`:
dedicated non-root identity, restrictive runner/workspace permissions, encrypted
Telegram configuration and ingress allowlists, budget hard stop, resource limits,
HTTPS proxy/upload limits, backups with tested restore and rollback. Existing
tools can still execute code after owner-authorized orchestration; web login does
not sandbox that code. Legacy attachment ingestion extracts on upload, legacy
setup can write API keys to .env, and legacy Telegram allowlist/token storage are
still pending replacement. Do not enable that Telegram bot for this MVP yet.

The current CSP prevents framing/objects/base overrides; the legacy 3D UI still
contains inline styles/handlers and model-driven HTML. A strict script CSP and
full output sanitization audit remain future hardening work. Administrative audit
retention/rotation is also pending; reserve disk monitoring before deployment.

## Verify without provider calls

```bash
python -m pytest -q
python tests/test_platform.py
```

Tests use temporary data/workspace directories and fake provider configuration.
Pytest blocks socket connections. The legacy runner preserves its own aggregate
failure exit code. Never pass `--online` unless deliberately testing a configured
provider with an approved budget. CI runs both commands on Python 3.11 and 3.13.

Dependency manifests remain readable; hash-locked files record the tested
resolution. To update deliberately, compile both locks and rerun the checks:

```bash
uv pip compile requirements.txt --generate-hashes -o requirements.lock
uv pip compile requirements-dev.txt --generate-hashes -o requirements-dev.lock
```

GitHub's actual CI run, protected-branch settings and a PR still require publishing
this branch. This checkout defines the workflow; it has not claimed remote checks.

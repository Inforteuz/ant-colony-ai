# Iteration 1 verification

Date: 2026-11-22 (Asia/Tashkent). Branch: `feat/secure-web-foundation`.
Base: `2bc861cacde609b6dcec49dcce00d4ecb91cdb2b`.

## Automated checks

| Check | Result |
| --- | --- |
| Hash-locked development dependencies: `uv pip sync --require-hashes --python .venv/bin/python requirements-dev.lock` | 40 resolved packages, installed resolution matches |
| `.venv/bin/python -m pytest -q` | 64 passed; 5 upstream/framework deprecation warnings |
| `.venv/bin/python tests/test_platform.py` | 143 legacy checks passed, 0 failures; online mode disabled |
| `.venv/bin/python -m compileall -q ant_colony run.py` | Passed |
| `node --check` on both new auth scripts | Passed |
| `git diff --check` | Passed |
| Locked dependency resolution for Linux x86_64 / Python 3.11 via uv dry run | Passed; this is resolution validation, not execution on Linux |

Local execution: macOS arm64, Python 3.13.12. The warnings concern upstream
FastAPI `on_event` lifecycle handlers and the framework's TestClient/httpx
deprecation. These do not indicate failing checks; migrate lifecycle/client
integration deliberately during subsequent server refactoring.

Regression coverage includes password hashing/config validation, locked unconfigured
state, anonymous API/docs/assets/SSE/download rejection, cookie flags, CSRF and
Origin/Fetch Metadata checks, forged/replayed/expired/revoked sessions, password
rotation, durable and global login throttling, sanitized audit, real application
routes, disabled terminal/publication, public headers, Host rejection and entrypoint
bind/proxy restrictions. Temporary paths isolate tests from owner data and
pytest blocks socket connections.

## Browser verification

Playwright Chromium, visible browser, isolated temporary backend on loopback;
no live provider keys. Upstream provider monitoring disabled for the UI check,
and browser requests to nonlocal origins blocked.

Verified 1440×1000 desktop and 375×812 mobile login layouts visually, with no
horizontal overflow. Checked wrong-password feedback, successful sign-in, existing
studio loading, an actual language-setting POST through the CSRF fetch bridge,
403 for terminal execution, reload retaining the session, and logout returning to
login with authenticated=false. No browser JavaScript errors were observed.
The upstream first-run provider setup dialog was closed normally before clicking
logout. Temporary browser/server processes were stopped after verification.

## Not validated in this iteration

No real Telegram/DeepSeek/GitHub/CLI integration, paid request, remote PR/CI run,
production host, deployment, TLS certificate, sandbox, backup restoration or
human language-rating evaluation. These remain explicit later gates. The
reference repository's baseline failures are documented in `REUSE_AUDIT.md`.

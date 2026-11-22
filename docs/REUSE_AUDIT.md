# Reuse audit: Telegram Team v1.1

Audit date: 2026-11-22 (Asia/Tashkent). Local source inspection and offline tests,
not a production assessment. No provider calls, account login or VPS access.

## Pinned inputs and licensing

| Repository | Audited commit | License | Decision |
| --- | --- | --- | --- |
| [Inforteuz/ant-colony-ai](https://github.com/Inforteuz/ant-colony-ai/tree/2bc861cacde609b6dcec49dcce00d4ecb91cdb2b) | `2bc861cacde609b6dcec49dcce00d4ecb91cdb2b` | MIT, Ant Colony AI contributors | Keep as application base |
| [menma4ever/agentic-team-mcp](https://github.com/menma4ever/agentic-team-mcp/tree/2e0a797234601abe39412fd454a9826f69d9bf69) | `2e0a797234601abe39412fd454a9826f69d9bf69` | MIT, Abdulaziz Komilov | Architecture reference only |

Both license files were inspected. MIT permits reuse with preservation of notices;
this iteration copies no implementation from the reference repository. Its exact
dependency pins include FastAPI, LiteLLM, MCP, psutil and python-dotenv; importing
the whole application would add dependencies and platform assumptions needlessly.
The base needs FastAPI, uvicorn, Pydantic, multipart, aiohttp, httpx, cryptography.

## What the source actually does

| Source files | Finding | Reuse / required change |
| --- | --- | --- |
| `ant_colony/providers/{registry,service,store,secrets,ssrf}.py`, `drivers/generic.py` | BYOK CRUD, AES-GCM encrypted key envelopes, masked responses and endpoint checks exist | Preserve drivers and encrypted store; add dynamic per-agent binding later; encrypted BYOK and legacy setup paths must be consolidated |
| `ant_colony/llm/{client,models_hub}.py` | Provider fallback, retries/cooldowns and model health exist | Preserve transport; add executor abstraction and hard-budget reservation before paid calls |
| `ant_colony/llm/{usage_ledger,prompt_cache}.py` | Usage journals and cache persist on disk; unpriced models can show unknown cost | Preserve accounting; migrate references to stable agent/task IDs, currency and measured/estimated provenance |
| `ant_colony/core/{agent_engine,agent_loop,skill_matrix}.py` | PM planning and QA/repair loop, roles and tool dispatch exist | Preserve reusable orchestration helpers; do not equate these roles with the five target Telegram identities |
| `ant_colony/core/pm_memory.py`, `runtime/run_history.py` | File-backed PM memory and SQLite run history exist | Preserve history; add migrations for project/conversation isolation and durable messages/outbox |
| `ant_colony/server.py` | All routes unauthenticated, wildcard credentialed CORS; terminal calls shell; live `CURRENT_JOB`, agents and attachment map are in-memory | First secure every HTTP route, SSE, downloads and static UI; disable terminal and publication writes; later extract routers and durable state |
| `static/index.html`, `static/js/{app,hive3d,i18n}.js` | Existing desktop/mobile UI, 3D office, fetch-based API calls and SSE | Retain UI; add login/session integration now, five-agent dashboard and settings later |
| `ant_colony/integrations/telegram_bot.py` | One bot, offset starts at zero, per-update background task; empty chat allowlist permits everyone; token is saved as plaintext JSON | Replace ingress lifecycle/config storage with owner+chat checks and durable update deduplication; retain relevant formatting ideas only |
| `ant_colony/runtime/attachments.py` | Upload size/file-count/expanded-size/ratio checks and traversal/symlink protection exist; ZIP is extracted on ingestion; metadata map lives only in memory; local-path input allows home directory | Reuse archive validation after new pending-attachment stage; require explicit task before extraction, persist metadata, restrict workspace roots |
| `ant_colony/runtime/tools.py`, `project_launcher.py` | Shell/Python execution has blocklists/resource controls, but is not an OS sandbox; mutable global workspace | Require dedicated unprivileged service identity; job-scoped workspaces, structured capabilities and restricted runner before untrusted projects |
| Reference `engine/{models,store,orchestrator,message_router}.py` | Addressed messages/inboxes and persisted state/events; SQLite WAL; router fanout bounds slow clients | Use concepts, not a mechanical merge; state snapshot persistence is not itself a transactional delivery outbox |
| Reference `harness/{direct_api,cli_runner}.py`, `core/{auth_pool,credential_store}.py`, `web/app.py` | API/CLI adapters and owner checks exist; account storage includes Windows DPAPI assumptions | Write small Linux-compatible opt-in adapters later; do not copy account rotation, credential vaults or raw auth output |

## Baseline test evidence

Environment: macOS arm64, isolated Python 3.13.12 virtual environments. The base
suite was first run before implementation with no API keys. It aborts at
`tests/test_platform.py:_a_free_model` with `StopIteration`: the advertised offline
suite assumes a configured free provider. With explicit **fake offline**
Groq/Gemini/OpenRouter keys, it passes **143 checks, 0 failures**, without online
mode. This is the baseline, not evidence of real provider connectivity.

Reference command: `python -m unittest discover -s tests` inside its own clone and
venv. Result: **120 tests, 3 failures, 2 errors, 1 skipped**. Error in
`test_replace_gmail_account_when_quota_exhausted` explicitly requires Windows DPAPI.
Other failing/erroring tests cover Google turn cancellation, vault identity,
quota failover and paused assignment (`tests/test_runtime_revision.py`). These
are unmodified reference failures on macOS, outside this product's API-first path.
No claim is made that the reference suite passes on Linux. Python tests were run;
reference `.cjs` browser/telemetry tests were inspected but not executed.

## Security and compatibility priorities

1. P0: no public web access before auth, CSRF, rate limits, secure cookies and
   audit. Protect docs/openapi, static UI, SSE and file endpoints too.
2. P0: disable arbitrary terminal API even for signed-in owner; publication writes
   remain blocked until persisted action-specific approvals exist.
3. P0: no Telegram enablement before owner ID **and** closed chat allowlists,
   encrypted tokens, durable ingress IDs and bounded outbound delivery.
4. P0: attachment upload must not imply execution, project creation or vision use.
5. P0: never launch five unrestricted agents on the existing VPS. Access control
   alone does not confine tools, URLs or untrusted project code.
6. P0: migrate in-memory jobs/attachments before promising restart recovery.
7. P0: replace mutable model names/prices from old catalogs with verified live
   availability and explicit tariffs. Preserve unknown prices as unknown.

## Target migration boundaries

Keep existing JSON/SQLite history readable. Introduce versioned additive SQLite
migrations (WAL, foreign keys, one writer) for projects, agents, provider bindings,
tasks/status transitions, conversations, messages, attachments, events, usage,
approvals and delivery queues. Do not silently rewrite or discard old data.

Commit incoming update ID, message, intent and work item together; commit addressed
agent messages and Telegram outbox entries together. Workers lease bounded jobs,
persist retries and recover interrupted work into a paused/retry state without
rerunning arbitrary commands. Telegram sendMessage lacks an idempotency key:
a crash after remote success but before recording message_id is ambiguous. Mark
such delivery for reconciliation rather than claiming impossible exactly-once delivery.

Preserve current provider/usage/role paths behind owner auth. Add `/api/agents`,
conversation/task APIs and event cursors gradually; keep existing SSE consumers
working. Add API/CLI executor adapters only behind validated typed settings,
workspace policy, explicit owner enablement, timeout and process-tree cancellation.

## First implementation slice

Iteration 0: this source audit and reproducible baseline.
Iteration 1: default-closed single-owner web login, persistent revocable sessions,
CSRF and origin checks, durable throttling and sanitized administrative audit,
disabled terminal/publication routes, local setup instructions and CI.

See `IMPLEMENTATION_PLAN.md` for the remaining acceptance gates. This audit does
not authorize deployment, account access, automated publication or paid LLM calls.

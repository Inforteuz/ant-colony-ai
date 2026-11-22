# Active application: Pixel Team

The owner's updated direction is a standalone Pixel Agents-style office.
The active implementation is **[pixel-team/](pixel-team/README.md)**, served locally
at <http://127.0.0.1:8090>. It has its own frontend, backend, dependencies and data,
with no runtime dependency on Ant Colony. The content below is the preserved
historical upstream reference, not the current application's feature list.

---

# Ant Colony AI

> **Telegram Team development:** audit and owner web access are implemented locally.
> The five-bot MVP is still in progress. See [reuse audit](docs/REUSE_AUDIT.md),
> [implementation gates](docs/IMPLEMENTATION_PLAN.md) and
> [secure local setup](docs/SECURITY_SETUP.md). Use the setup instructions below
> before opening the studio. Terminal API and publication writes are disabled.

**An autonomous multi-agent platform with a live 3D office.** You give one task to the
Project Manager agent; it plans the architecture, splits the work across specialised AI
agents (developer, designer, QA, DevOps, analyst, marketer, legal), runs them against real
tools, and writes a finished project to your workspace — while you watch the agents walk
around a 3D office and work at their desks.

> ⚠️ **Security first:** this platform executes shell commands and writes files on the
> machine it runs on. Read [Security model](#security-model) before exposing it to a network.

---

## Highlights

| | |
|---|---|
| **Multi-agent orchestration** | A PM agent decomposes a task, assigns roles, runs a QA + repair loop, and reports back to you (the "CEO"). If no existing role fits, it writes a new one into `roles/` and uses it. |
| **BYOK — bring your own key** | Connect OpenAI, Anthropic, Gemini, Groq, OpenRouter, Mistral, DeepSeek, xAI, Cerebras, Cohere, Together AI, Ollama, or any OpenAI-compatible endpoint. Keys are encrypted at rest and never returned to the browser. |
| **Work on your own files** | Drop a file, a ZIP archive, or point at a folder — agents unpack it, read it, edit in place, and hand back the same shape (ZIP in → ZIP out). |
| **One fallback chain** | All connected providers sit behind a single routing layer with circuit breakers, provider-diverse fallback, and normalized errors. Configuration mistakes never trigger a pointless retry storm. |
| **Continuous ELO matrix** | Every finished task scores the model that did it. Roles get reassigned to whichever model actually performs best per category. |
| **Token accounting** | Every LLM call is recorded: which provider, which model, which agent, and which task. You can see exactly what one task cost you in tokens — and, if you supply a price list, in money. |
| **Prompt cache** | Repeated prompts are served from disk, with per-model savings reporting. |
| **Live 3D office** | Three.js scene: workstations, walking agents, meeting room, marketing/BI wing, legal office, and recreation areas. |
| **Real tools** | File read/write/edit, directory walking, sandboxed shell execution, Python execution, project scaffolding. |
| **Telegram control** | Optionally drive the whole pipeline from a Telegram bot. |

---

## Quick start

**Requirements:** Python 3.10+ and at least one LLM provider API key.

```bash
git clone <your-fork-url> ant-colony-ai
cd ant-colony-ai

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install --require-hashes -r requirements.lock

cp .env.example .env
chmod 600 .env
python -m ant_colony.admin        # copy the generated hash into .env
python run.py
```

Open <http://127.0.0.1:8080>.

No keys yet? Any one of these is enough to start:

| Provider | Free tier | Get a key |
|---|---|---|
| Google Gemini | yes | <https://aistudio.google.com/apikey> |
| OpenRouter | yes (`:free` models) | <https://openrouter.ai/keys> |
| Groq | yes | <https://console.groq.com/keys> |
| GitHub Models | yes | <https://github.com/settings/tokens> |

You can also add keys from the UI (**Настройки → Setup Wizard**); they are written to `.env`
and reloaded on the next start.

---

## Connecting a provider (BYOK)

Open **Настройки → Мои провайдеры (BYOK)**, pick a provider, paste your key and press
**Проверить**. On success the platform loads that provider's live model list and saves the
credential.

What happens to your key:

- it is sent **only** to your own backend, never to a third party;
- it is stored with **AES-256-GCM** envelope encryption in `data/provider_connections.json` (mode `0600`);
- the encryption key lives outside that file — `ANT_SECRET_KEY`, `ANT_SECRET_KEY_FILE`,
  or an auto-generated `~/.ant_colony/secret.key`;
- it is written to disk **only after** a successful connection test;
- read endpoints return a masked fingerprint (`sk-...ABCD`) and never the raw value;
- provider error bodies are never forwarded to the browser.

For a server deployment, generate a key first:

```bash
python -c "from ant_colony.providers.secrets import generate_master_key; print(generate_master_key())"
# put the output in ANT_SECRET_KEY
```

Custom endpoints (vLLM, LM Studio, a gateway) go through the **Custom (OpenAI-compatible)**
entry. Because you supply the URL there, it is validated against SSRF: only `http(s)`, no
credentials-in-URL, and private / loopback / link-local / cloud-metadata addresses are
rejected. Local addresses are allowed only for Ollama, which is explicitly a local provider.

Model IDs are never hardcoded — they are synced from each provider's models endpoint, and a
model that disappears is marked unavailable rather than deleted, so historical agent runs
stay readable.

## Working with your own files

The PM console accepts three kinds of input alongside the task text:

| Input | What happens | What you get back |
|---|---|---|
| A file | Placed in a scratch workspace | The edited file |
| A ZIP archive | Unpacked (Zip Slip and zip-bomb guarded) | A new ZIP with the changes |
| A folder path | Used in place, no copying | Edits applied on disk |

The PM sees the file tree and the contents of the text files before planning, so it works
from what you actually sent rather than from a guess. Paths are restricted to your projects
directory and home directory.

## Token accounting

Click the **tokens** pill in the top bar to open the usage report. It answers four questions:

| Tab | Question it answers |
|---|---|
| **Providers** | How many tokens went to each provider, and what share of the total that is. |
| **Models** | Per provider *and* model: input, output, reasoning tokens, calls, average per call. |
| **Tasks** | What each individual task cost — with a drill-down into its providers, models, agents and a call-by-call timeline. |
| **Agents** | Which agent (PM, engineer, QA, security auditor) consumed the most. |

Every finished task also prints a compact token card in the PM console, so you see the cost
of a task right where its result appears. The full journal can be exported as CSV
(`GET /api/usage/export.csv`, optionally `?task_id=...`).

### Endpoints

```
GET  /api/usage/summary            # everything at once
GET  /api/usage/providers          # provider breakdown
GET  /api/usage/models?provider=   # model breakdown
GET  /api/usage/tasks?limit=&kind= # one row per task
GET  /api/usage/tasks/{task_id}    # drill-down for one task
GET  /api/usage/export.csv         # CSV journal
POST /api/usage/reset              # start a new accounting period
```

State lives in `data/usage/` — `totals.json` (lifetime aggregates), `tasks.json`
(per-task breakdown), `calls.jsonl` (append-only journal, rotated).

### Cost in money (optional)

The platform does **not** guess prices. Costs are shown only for models the catalog marks as
free (`$0`) or for models you price yourself in `data/model_pricing.json`:

```json
{
  "models":    { "gpt-4o": { "input_per_1m": 2.5, "output_per_1m": 10 } },
  "providers": { "groq":   { "input_per_1m": 0,   "output_per_1m": 0  } }
}
```

Prices are applied at read time, so adding or editing this file immediately reprices the
whole history. Anything unpriced shows `—` rather than a made-up number, and a partially
priced total is marked with `*`.

---

## Configuration

Everything is environment-driven — see [`.env.example`](.env.example) for the full list.

| Variable | Default | Meaning |
|---|---|---|
| `ANT_HOST` | `127.0.0.1` | Bind address. **Do not** change without reading [Security model](#security-model). |
| `ANT_PORT` | `8080` | HTTP port. |
| `ANT_RELOAD` | `0` | Auto-reload for development. |
| `PROJECTS_BASE_DIR` | `~/AntColonyProjects` | Where agents create their projects. |
| `AGENT_MAX_TOOL_STEPS` | `8` | Max sequential tool calls per agent run. |
| `AGENT_REPAIR_THRESHOLD` | `80` | QA score below which the repair loop triggers. |
| `ANT_SECRET_KEY` | auto-generated locally | base64 AES-256 key used to encrypt provider credentials. Set this on a server. |
| `ANT_SECRET_KEY_FILE` | — | Path to a file holding that key instead. |
| `TELEGRAM_BOT_TOKEN` | — | Enables the Telegram control bot. |

Keys are read **only** from the environment (`.env` or system env). Nothing is hardcoded.

---

## Security model

The studio now requires a single-owner login. Without a configured password hash,
private routes are closed. Sessions are persisted and revocable; mutations require
CSRF tokens and same-origin requests. Login attempts are throttled, administrative
mutations are audited, and terminal execution/publication API writes are disabled.

This is still a local-first developer tool. Owner-authorized orchestration retains
file and process tools; authentication is not an execution sandbox. The legacy
Telegram transport, file ingestion and workspace policies have pending changes in
[the implementation gates](docs/IMPLEMENTATION_PLAN.md). Do not expose this as a
completed production service yet.

For local password setup, HTTPS/proxy requirements, persistent data paths and
known limitations, read [Security setup](docs/SECURITY_SETUP.md). Use a dedicated
unprivileged service account and finish the deployment gate before VPS rollout.

Found a security issue? Please open a private report rather than a public issue.

---

## Architecture

```
                    ┌──────────────────────────────┐
   Browser  ◄──SSE──┤  server.py  (FastAPI)        │
   (3D UI)          └──────────────┬───────────────┘
                                   │
                    ┌──────────────▼───────────────┐
                    │  agent_engine / agent_loop   │  plan → delegate → QA → repair
                    └──────────────┬───────────────┘
                                   │
        ┌──────────────┬───────────┴────────┬──────────────────┐
        ▼              ▼                    ▼                  ▼
   llm_client     skill_matrix         prompt_cache          tools
  (providers,     (ELO scoring,        (disk cache,      (fs, shell, python,
   fallback,       role→model           per-model          resource limits)
   circuit         assignment)          savings)
   breaker)
        │
        ▼
   usage_ledger
  (every call →
   provider / model /
   task / agent)
```

```
run.py                        # entrypoint — python run.py
ant_colony/
├── config.py                 # paths, provider registry, agent tuning
├── server.py                 # HTTP + SSE API, static hosting
├── core/                     # orchestration
│   ├── agent_engine.py       # agent run loop
│   ├── agent_loop.py         # tool-call parsing, repair cycle
│   ├── skill_matrix.py       # continuous ELO, role→model assignment
│   ├── pm_memory.py          # long-term PM memory
│   └── pm_proactive.py       # proactive CEO briefings
├── llm/
│   ├── client.py             # fallback chain, retries, timeouts
│   ├── models_hub.py         # health, latency, tokens, circuit breakers
│   ├── usage_ledger.py       # token accounting: provider / model / task / agent
│   └── prompt_cache.py       # disk cache + savings stats
├── providers/                # BYOK: registry, drivers, secrets, SSRF guard
│   └── drivers/              # one driver per wire protocol
├── runtime/
│   ├── tools.py              # fs / shell / python tools + safety layer
│   └── workspace_janitor.py
└── integrations/
    └── telegram_bot.py
static/                       # web UI (index.html, css/, js/, vendor/)
roles/                        # editable system prompts, one .md per role
data/                         # runtime state — gitignored
docs/                         # specs and status notes
scripts/                      # install.py, setup.sh
tests/
```

---

## Adding a role

Roles are plain Markdown. Drop a file into `roles/`, e.g. `roles/data_scientist.md`:

```markdown
# Data Scientist

## Role description
Builds analysis notebooks and statistical models.

## Key skills
- Exploratory data analysis
- Feature engineering
- Model evaluation and reporting
```

Register it in `DEFAULT_ROLE_DEFINITIONS` in `ant_colony/config.py` with an `initial_model`, and the
role appears in the UI, gets ELO-scored, and becomes assignable by the PM. You can also
create and edit roles live from **Инструменты → Редактор навыков**.

## Adding a provider

Add an entry to `PROVIDERS` in `ant_colony/config.py` (base URL, key env var, chat endpoint) and list
its models in `MODELS_CATALOG`. OpenAI-compatible endpoints work without new adapter code;
anything else needs a driver in `ant_colony/providers/drivers/`.

---

## Contributing

Issues and pull requests are welcome. Please:

- keep the existing code style (comments explain *why*, not *what*);
- verify the UI in both light and dark themes;
- never commit secrets, `.env`, or anything under `data/`.

## License

[MIT](LICENSE).

---

## Tez boshlash (o'zbekcha)

**Talab:** Python 3.10+ va kamida bitta LLM provayder kaliti.

```bash
python3 -m venv venv && source venv/bin/activate
pip install --require-hashes -r requirements.lock
cp .env.example .env
chmod 600 .env
python -m ant_colony.admin  # chiqqan parol hashini .env ichiga yozing
python run.py          # http://127.0.0.1:8080
```

Kalitni UI orqali ham kiritish mumkin: **Настройки → Setup Wizard**. Kalitlar `.env` ga
yoziladi va keyingi ishga tushirishda avtomatik o'qiladi.

**Token hisobi:** yuqoridagi **токенов** tugmasini bosing — qaysi provayderga, qaysi
modelga va qaysi vazifaga qancha token ketgani ochiladi. Har bir vazifa tugagach PM
konsolida ham shu vazifaning token narxi ko'rsatiladi. Pul hisobini ko'rish uchun
`data/model_pricing.json` faylida o'z narxlaringizni yozing — platforma narxni o'zi
o'ylab topmaydi.

**Xavfsizlik:** web-panel administrator kirishi, sessiya, CSRF va urinishlar limiti
bilan himoyalangan. Terminal API va avtomatik nashr so'rovlari yopilgan. Agent
asboblari uchun alohida tizim foydalanuvchisi va ishchi katalog chegaralari hali
joriy qilinadi. VPSga chiqarishdan avval [xavfsizlik yo'riqnomasini](docs/SECURITY_SETUP.md)
va qolgan qabul bosqichlarini yakunlang.

> **Superseded architecture decision (2026-11-22):** the owner requested an
> independent application with a Pixel Agents-style UI. The active plan is
> [`pixel-team/docs/ARCHITECTURE.md`](../pixel-team/docs/ARCHITECTURE.md).
> The milestones below remain useful requirement references; their old status
> must not be interpreted as implementation in the independent app.

# Telegram Team implementation gates

The PDF v1.1 is the product specification; quoted prompts within it are reference
material. The owner's request is to begin careful, maintainable implementation.
Development starts from the audited upstream code, on `feat/secure-web-foundation`.

Do not call the whole MVP complete when a foundation slice passes. Each gate gets
automated regression coverage, a local demo and updated operating instructions.
No external publication or production change has occurred in this checkout.

| Gate | Deliverable | Acceptance |
| --- | --- | --- |
| 0 | Source/license/reuse audit | Pinned SHAs, actual source findings, baseline results recorded |
| 1 | Owner web access | Anonymous API/SSE/download blocked; sign-in/logout; CSRF; throttling; terminal disabled; tests and CI definition |
| 2 | Telegram transport | Five encrypted tokens, one ingress, owner+chat allowlist, persisted update IDs, outbox/message IDs and safe restart |
| 2A | Security agent | Findings model, Gitleaks/Semgrep/Trivy checks; synthetic secret blocks release; repeat scan clears finding |
| 3 | Messaging and tasks | Versioned DB migrations; explicit task state machine including pause/retry; addressed Developer↔QA messages; TTL/message/repair limits; bounded workers |
| 4 | Intent and files | Structured validated classifier; low confidence cannot execute; social/off-topic policy; pending durable attachments; ZIP extraction after task assignment; malicious archive tests |
| 5 | Web Studio | Five real agent states, live timeline, project/task filters, editable provider/model/persona, measured usage, budget reservation and hard stop |
| 5A | CLI executors | Opt-in official adapters, supported auth status only, restricted job cwd, timeout/cancel tree, unavailable/fallback reason, one CLI job default |
| 6 | GitHub workflow | Scoped test repository, branch/PR lifecycle, CI results routed to QA/Developer; merge/deploy require persisted owner approval |
| 7 | RU/UZ behavior | Runtime persona changes, Asia/Tashkent quiet hours, bounded social turns, 50 held-out human-rated scenarios |
| 8 | Deployment | Measure VPS capacity; non-root identity, HTTPS proxy, persistent volumes, verified backup+restore, immutable release and rollback demonstration |

Later: MCP, parallel worktrees, improved office, vision and generation tools. These
must not block a reliable API-first five-bot MVP. Vision/media always require
explicit capability and cost authorization.

## Configuration needed at integration/deployment time

Set locally through private configuration: five BotFather tokens, closed supergroup
ID, owner Telegram ID, DeepSeek key, approved GitHub test repo and scoped token,
monthly budget/currency, domain and automation/night activity preferences. Never
ask for or print these values in group chat, logs, test fixtures or git.

## Status

- Gate 0: completed; see `REUSE_AUDIT.md`.
- Gate 1: implemented locally; see `SECURITY_SETUP.md` and regression tests.
- Gates 2–8: pending; existing upstream features do not constitute their acceptance.
- GitHub CI execution, PR publication and VPS validation: pending external setup.

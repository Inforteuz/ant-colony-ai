# Independent Pixel Team architecture

The owner corrected the original reuse choice on 2026-11-22: Ant Colony's codebase
and interface are not the product foundation. Pixel Agents' VS Code pixel office
is the confirmed visual reference. The active app is `pixel-team/`; old audit
notes describe historical investigation only.

## Current boundaries

- `web/src/pixels.ts`: original code-native pixel art, independent of application data.
- `web/src/Office.tsx`: canvas lifecycle, idle animation, hit testing and selection.
- `web/src/App.tsx`: responsive office/chat, team, task board and configuration views.
- `web/src/api.ts`: typed request boundary, session expiry and CSRF propagation.
- `backend/app.py`: typed API requests and transaction boundaries, no shell tools.
- `backend/db.py`: versioned additive SQLite migration, project-isolated persistence.
- `backend/llm_runtime.py`: final-answer-only DeepSeek turns, bounded output, runtime
  location facts and common reasoning-wrapper filtering.
- `backend/security.py`: previously authored single-owner security module adapted
  to this app, with a separate cookie and independent auth database.
- `run.py`: private first-run bootstrap and loopback server entrypoint.

The frontend draws logical agent identities from real persisted configuration.
It does not infer activity from animation. Integrations explicitly report
unconfigured/pending, and no canned agent conversation is inserted into chat.
Agent-authored GFM Markdown is rendered without raw HTML; owner text remains literal.
Owner data appears only after API authentication. The HTML/JS/CSS application shell
is public so the React login can load; those assets contain no private state.

## Visual provenance

Reference: `pixel-agents-hq/pixel-agents`, inspected commit
`4dd14d612fd37d89ffbbc977959f572395c4eec8`, MIT (Pablo De Lucca).
Only README and its office screenshot were inspected for layout/visual direction.
No code or art was copied from that repository or its third-party asset packs.
The reference's embedded CLI terminals, session watcher and permission bypass
options are not imported into this project.

## Next gates, preserving the original product requirements

1. Durable job/outbox migrations, owner+chat allowlists, encrypted five-bot
   Telegram configuration, persisted ingress deduplication and bounded delivery.
2. Intent classification and safe pending attachments; explicit task assignment
   before extraction/execution. Never interpret embedded file instructions as authority.
3. API executor adapter with turn-scoped configuration, bounded retries and
   transactional budget reservation. Store measured usage and expose actual agent
   states/events to the pixel office. Implement task state transitions, pause/cancel,
   bounded peer conversations, project memory and Asia/Tashkent quiet hours.
4. Explicitly enabled CLI adapters with restricted workspace/process lifecycle,
   tool permissions, opt-in fallback and no owner credential harvesting.
5. Test repo branch/PR workflow, QA/Security scans and persisted owner approvals.
   No production deploy button until action-specific permissions exist.
6. Runtime security and operational gate: non-root user, network/resource limits,
   HTTPS, backup+restore, log/data retention, immutable releases and rollback.

Do not mark these gates complete because UI controls or logical agent names exist.
The primary requirement remains a reliable five-agent system, not simulated output.

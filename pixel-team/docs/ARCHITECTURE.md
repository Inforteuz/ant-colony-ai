# Independent Pixel Team architecture

The owner corrected the original reuse choice on 2026-11-22: Ant Colony's codebase
and interface are not the product foundation. Pixel Agents' VS Code pixel office
is the confirmed visual reference. The active app is `pixel-team/`; old audit
notes describe historical investigation only.

## Current boundaries

- `web/src/pixels.ts`: original code-native pixel art, independent of application data.
- `web/src/Office.tsx`: canvas lifecycle, idle animation, hit testing and selection.
- `web/src/App.tsx`: responsive office/chat, team, task board and configuration views.
- `web/src/ActivityPanel.tsx` and `RunnerPanel.tsx`: recorded AI and staging work.
- `web/src/api.ts`: typed request boundary, session expiry and CSRF propagation.
- `backend/app.py`: typed API requests and transaction boundaries, no shell tools.
- `backend/db.py`: versioned additive SQLite migration, project-isolated persistence.
- `backend/llm_runtime.py`: final-answer-only provider turns, bounded output, runtime
  location facts and common reasoning-wrapper filtering.
- `backend/security.py`: previously authored single-owner security module adapted
  to this app, with a separate cookie and independent auth database.
- `run.py`: private first-run bootstrap and loopback server entrypoint.
- `backend/runner_service.py`: local Unix socket, fixed command registration and
  per-project staging history under a separate Linux account.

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

## Work flows

Telegram and web ingress share the task queue, provider budgets and role guides.
Telegram is a delivery channel for bot replies. Team handoffs use the database.
An owner task can ask for clarification before any specialist work is queued.

The staging runner receives owner-approved action IDs through Studio. The
administrator's manifest defines executable paths, arguments and project access.
The runner records exit status and output separately from the text queue.
Preview serving belongs to the authenticated Studio route with a sandbox policy.

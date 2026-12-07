# Sandboxed coding agent (phase 1)

One task runs Claude Code headless in a throwaway container. The host prepares the
repository and mounts it at `/work`. The container has no internet, no address of
the host, no GitHub token and no API key. Its only peer is `keyproxy`, which adds
the key, forwards just the Messages API for the allowed models and stops the task
at its token and request budget.

Build once on the server:

```sh
cd /opt/pixel-agent
docker build -f Dockerfile.proxy -t pixel-agent-proxy .
docker build -t pixel-agent .
```

Run a task; the API key is read from stdin so it never appears in arguments, the
environment or a file:

```sh
python3 sandbox.py /srv/pixel-agent/<repo-copy> "<task>" < key-source
```

Requires Docker 28 or newer for the isolated gateway mode. Dependencies cannot be
downloaded inside the container; the image ships Node, Python, pytest, git and
ripgrep. ## Telegram flow

`pixel-agent-worker.service` takes one task at a time on `/run/pixel-agent/agent.sock`.
The owner writes `/kod <task>` (or asks Developer to create or change a file, or to
open a PR). Studio downloads the default branch (3 MB limit), sends it with the task
and the model key to the worker, and turns the changed files (20 files, 100,000
characters each) into a pending proposal. `/tasdiq` opens the draft pull request,
`/rad` drops it. Deleted and unsafe files are listed but never published. Ten tasks
per day. A Studio restart during a task loses that task's report.

# Project runner

The Runner tab shows administrator-registered actions for the selected Studio project. The owner starts each action. The role, exact command, exit code and output appear in the run history.

## Try the staging workflow

1. Open the project registered for the static demo. Use **Developer’ga yozish** to ask for a small HTML document. Back in Runner, use **Developer javobidan olish** to review the proposed source. An empty editor selects the bundled demo.
2. Select **Manbani tayyorlash**, **QA tekshiruvi**, then **Build tayyorlash**. Each action must finish before the next action starts.
3. Select **Staging’ga chiqarish** and open **Staging sahifasi**. The preview is behind the same owner login. The build and publish checks compare the tested source with the artifact being released.
4. **Oldingi relizni tiklash** restores the previous published artifact after a second distinct release. Its SHA-256 digest appears in the output.

The demo accepts a single static HTML document. The source stays in the runner workspace. The preview uses a sandboxed content policy and accepts inline styles. Live API services on a staging domain require their own runner actions and service configuration.

## Attach a dedicated Linux runner

Run the bundled service on the same host as Studio. The example assumes the production paths in [Operations](OPERATIONS.md). Create a locked service account and its private state directory.

```sh
useradd --system --user-group --home-dir /srv/pixel-team-runner \
  --shell /usr/sbin/nologin pixel-deploy
install -d -m 0700 -o pixel-deploy -g pixel-deploy /srv/pixel-team-runner
```

Generate the manifest for an existing Studio project ID. Keep the manifest writable by root and readable by the runner group.

```sh
python3 deploy/demo_runner_config.py "$PIXEL_STUDIO_PROJECT_ID" > /tmp/pixel-runner-demo.json
install -m 0640 -o root -g pixel-deploy /tmp/pixel-runner-demo.json /etc/pixel-team-runner.json
install -m 0644 deploy/pixel-team-runner.service /etc/systemd/system/pixel-team-runner.service
install -d -m 0755 /etc/systemd/system/pixel-team.service.d
install -m 0644 deploy/pixel-team-runner-access.conf \
  /etc/systemd/system/pixel-team.service.d/50-runner.conf
systemctl daemon-reload
systemctl enable --now pixel-team-runner.service
systemctl restart pixel-team.service
```

Each action declares an absolute executable and fixed arguments. A registered source action may read reviewed text from stdin. Requests accept the action ID, an idempotency ID and optional source text. Keep executables and their configuration under administrator control. Use a separate service account and workspace per installation for independent partners.

The service runs with a read-only system filesystem, a private network namespace and bounded resources. Its writable data lives under `/srv/pixel-team-runner`. Studio reaches it through a filesystem-protected Unix socket. One command runs at a time with a 45-second deadline. Interrupted runs stay in history with their status.

## Agent-started checks on the GitHub repository

Studio can run fixed, read-only checks for the owner's request, such as `QA, testlarni yurgiz`. Register the check in the manifest with `"auto": true` and `"in_repo": true`, and a role of `developer`, `qa`, `devops` or `security`. The runner has no network, so Studio downloads the project's default branch from GitHub (3 MB limit) and uploads it to `POST /projects/<id>/workspace`. The runner extracts regular files only (no links, no paths outside the workspace; 3000 files, 20 MB) into `projects/<id>/repo`, then runs the action there. The agent reads the exit code and the last 1500 characters of output as evidence, waits up to 55 seconds, and reports it. The same 45-second command limit and one-run-at-a-time rule apply. Only the first `auto` action of the asked role runs; an agent cannot choose arguments.

Example action:

```json
"pytest": {"title": "Testlar", "role": "qa", "argv": ["/usr/bin/python3", "-m", "pytest", "-q", "-p", "no:cacheprovider"], "in_repo": true, "auto": true}
```

Repository code executes under the runner account. Use this only for repositories you trust, and install only the interpreters and test dependencies that check needs.

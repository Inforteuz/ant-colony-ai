# tasksflow.uz deployment and recovery

Confirmed target: `tasksflow.uz`, `46.224.219.146`. `taskflow.uz` is a different
site and must not be modified. The owner explicitly authorized replacing the old
PHP project after archiving it. No changes to other hosted applications are intended.

## Release layout

- Code: `/opt/pixel-team/releases/<commit-sha>` (immutable application bundle).
- Active symlink: `/opt/pixel-team/current`.
- Dedicated environment: `/opt/pixel-team/venv`.
- Persistent data: `/srv/pixel-team/data` (owned by unprivileged `pixelteam`, 0700).
- Service configuration: `/etc/pixel-team.env`, root:pixelteam 0640.
- systemd: `pixel-team.service`, loopback `127.0.0.1:8091`, one worker,
  512 MiB memory maximum and one CPU maximum.
- Domain proxy: `/www/server/panel/vhost/nginx/tasksflow.uz.conf`.
- Existing valid certificate retained at the panel's domain-specific certificate path.

The server runs aaPanel's `/www/server/nginx/sbin/nginx`, not the stock
`nginx.service` (which was already failed before this deployment). Test using
that actual binary; reload only its exact master process with SIGHUP after success.
Do not restart the unrelated panel webserver or try to repair the stock service.

## Legacy backup

Server archive: `/srv/backups/tasksflow/20261122T053809Z/` (private, outside HTTP).
Contains `legacy-source.zip` (1,746 entries), `legacy-database.sql.gz`, original
Nginx configuration, and SHA-256 manifest. ZIP CRCs and gzip decompression were
verified. A private copy of source/database/manifest is retained locally under
`output/backups/tasksflow-20261122T053809Z/` in the parent checkout.

Cutover moves the original directory to `retired-source` in that backup folder;
it does not delete the old MySQL database or permanently discard original source.
The new webroot is empty except certificate-validation directories. The new Python
application uses a separate SQLite data directory; it never connects to the old DB.

## Rollback

1. Stop `pixel-team.service`.
2. Preserve the new `/srv/pixel-team/data` and any new webroot files.
3. Move `retired-source` back to `/www/wwwroot/tasksflow.uz` (move the new tiny
   webroot aside first, do not overwrite an unknown directory).
4. Restore `nginx-original.conf` to the domain-specific Nginx configuration path.
5. Test `/www/server/nginx/sbin/nginx -t`; reload only its confirmed master.
6. Verify the previous site's behavior. Before cutover it returned HTTP 404;
   rollback restores that archived configuration, not a promised working legacy app.

The MySQL database remains intact. If restoration is ever necessary, decompress
and inspect the archived SQL in an isolated environment before explicitly importing.
Never drop or overwrite a database as part of routine code rollback.

For a code-only rollback within Pixel Team, switch `current` to a tested prior
release, retaining the data directory and schema compatibility. Stop the service,
back up SQLite via its backup API and preserve `provider.key` before an upgrade.
A database alone cannot decrypt stored provider keys without that key file.

## AI and staging

Smartface is configured for the five production roles. The active model for
each role is visible in Studio and each recorded request. One API text turn
runs at a time, with a 90-second timeout. Transient failures (HTTP 408/425/429/5xx,
empty or malformed replies) are retried up to three attempts in total with 4 s
and 20 s backoff; permanent errors are not. `@developer`, `@qa`, `@devops`, `@security`, and `@supervisor` address a role.
Normal text goes to Supervisor. Tasks produce reviewable proposals and go to
`review`; they do not execute code or become falsely marked completed.

Every paid turn reserves a conservative token bound atomically before request.
Default monthly limits: 100 requests, 250,000 reserved/measured tokens, 512
output tokens per turn. Limits and new-call enablement are editable by the owner.
The period is the current calendar month in Asia/Tashkent. Currency cost stays
unknown rather than using unverified prices. In-flight billing may occur on
cancellation/network loss; uncertain usage retains its conservative reservation.

Interrupted running turns become paused after restart. They are not replayed.
Provider errors are recorded as sanitized codes without response bodies or keys.
Responses are prompted to be concise and final-only; common reasoning wrappers are
discarded before persistence, and agent Markdown renders without raw HTML. Each
prompt includes the configured public URL, environment and server host/IP facts,
while the text-only boundary remains unchanged.
After those attempts, task retry is an explicit authenticated/CSRF-protected operation; chat retries
require a new owner message. Budget-paused jobs never trigger endless request loops.

The five Telegram bots share the bounded text queue and send role-specific
replies through an outbox. Pinning requires the Supervisor's chat permission.
`pixel-team-runner.service` executes the registered staging project actions
under `pixel-deploy`. Its history and artifacts live under
`/srv/pixel-team-runner` and should be backed up separately. See
[Runner](RUNNER.md) for setup and the staging rollback.

For a release rollback, stop both Pixel Team units, restore the previous
`current` target and restart the units that belong to that release. The first
runner release can be rolled back by disabling the runner unit and removing
its Studio drop-in. Preserve both data directories.

The UI uses recorded request steps for activity. Lit monitors show in-flight
turns; the pixel office's walks are animated scenery.

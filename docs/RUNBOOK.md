# Operations runbook

Commands below use the production project in this directory. For a local stack,
add its `--env-file`, `-p`, and `-f` arguments consistently; never accidentally
operate on another Compose project. Provider keys belong to tenants in Settings.

## Check health and restart

```sh
docker compose ps
curl --fail https://YOUR_DOMAIN/health
curl --fail https://YOUR_DOMAIN/ready
docker compose logs --tail 100 app
docker compose restart app
```

`/health` measures process liveness; `/ready` checks the database, configured
key vault/auth delivery and enabled workers. Readiness checks SMTP configuration,
not actual delivery. A ready service can still have an unavailable provider.
Production logs use JSON event/route/status/duration and exception-class fields;
they omit arbitrary exception text and request data. The local development
override prints private one-use auth links: do not share its full logs.

For database readiness failures, check `docker compose logs --tail 100 db` and
volume/disk availability. For `key_vault_configured=false`, restore the matching
master secret; generating a new one loses access to existing encrypted keys.
For SMTP failures, check the TLS relay configuration, sender and authentication;
never disable TLS. For a stopped worker or repeated erasure retry, check storage
permissions and the error class, correct the cause, then restart the app.
Do not remove volumes to repair an application failure.

## Provider outage and interrupted jobs

Inspect the investigation's coverage and HTTP attempts before retrying. A 403,
429, robots restriction, missing key or exhausted budget is not absence. Tavily
is required for live search; HIBP is optional. Keys are rotated in the tenant's
Provider keys page. Provider cooldown/backoff and monthly request ceilings remain
in force. Retry as a new investigation when ready; the app does not automatically
restart an interrupted scan. Lease expiry fences stale workers and preserves
saved observations. Backups/restores must not silently reissue historical jobs.

## Rotate application secrets

Stop app writers first and take a cold backup with the **current** master key
using [BACKUP.md](BACKUP.md). Keep the old key paired with that backup.
Generate a replacement 32-byte base64 secret into a private file without displaying
it. Set `NEW_MASTER_ENCRYPTION_KEY` in a temporary private Compose override passed
only to the following one-off command; keep the current `MASTER_ENCRYPTION_KEY`
and database settings unchanged:

```sh
docker compose stop app
docker compose -f docker-compose.yml -f PRIVATE_ROTATION_OVERRIDE run --rm --no-deps app python -m unincognito.key_admin rotate-master --data /data
```

The override's `app.environment.NEW_MASTER_ENCRYPTION_KEY` contains the replacement.
The command atomically rewraps tenant DEKs and prints counts; it does not decrypt
provider values. If it fails, all changes roll back: restore the prior settings.
After success, replace the main `.env` master key, remove the temporary override,
and **recreate**, rather than restart, the app so new environment values apply:

```sh
docker compose up -d --no-deps --force-recreate app
```

Check readiness and a tenant key read. Securely retain or expire matching backup/key
pairs according to retention policy. Session-key rotation uses the same recreation
step and invalidates old sessions; it does not decrypt provider credentials.
PostgreSQL password changes require `ALTER ROLE` through a trusted administrative
session before updating the matching private environment value; changing `.env`
alone does not rotate a role password. Never put a new secret in a command argument.

## Suspend or erase a tenant

An existing platform administrator uses **Platform admin** to suspend/resume a
tenant or type its tenant ID for permanent deletion. Suspension interrupts scans
and revokes sessions; resuming requires a fresh login. Tenant administrators can
request their own workspace's 30-day deletion or immediate erasure in **Account**.
See [TENANT-ERASURE.md](TENANT-ERASURE.md) for retries and backup obligations.

If the first trusted administrator must be provisioned, use the local server
administration CLI against the intended database. Supply a private password file
inside the container; never put the password on the command line:

```sh
docker compose exec app python -m unincognito operator-add --tenant TENANT_ID --email YOUR_OPERATOR_EMAIL --role platform_admin --verified --confirm-local-admin --password-file /tmp/PRIVATE_PASSWORD_FILE
```

This attaches an operator to an existing tenant; it never creates a tenant or
changes public signup privileges. Remove the temporary password file afterward.
An operator email already registered elsewhere cannot be reused. Attest `--verified`
only for an address whose ownership the server administrator has verified.
Use a trusted active administrator to recover a suspended tenant; no public
self-elevation or suspension bypass exists.

## Restore and incident handling

Restore into an isolated database and receipt volume first. Verify graph bytes,
receipt hashes and provider-key decryption with the backed-up master secret.
Apply later erasures and interrupt restored queued/running jobs before exposing
the service; see [BACKUP.md](BACKUP.md). A database dump alone is insufficient.
Keep the compromised service stopped during an isolation or key incident, retain
protected audit evidence, rotate affected keys and secrets, and restore only a
verified snapshot. Re-run the focused tenant/isolation check that corresponds to
the failure before returning the service to traffic.

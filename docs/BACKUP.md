# Backup and recovery

Back up three things together: the PostgreSQL database, the `tenant-data` receipt
volume, and the **matching master encryption key**. Back up the session signing
key separately too. Losing the master key makes saved provider credentials
unrecoverable; rotating it does not repair an old backup. Key files and backups
are private secrets. Store them encrypted in separate access-controlled locations,
not Git, container images, chat or ordinary logs.

## Cold backup

Choose a maintenance window. Stop every app writer/replica and prohibit admin
changes while capturing the database and receipts. PostgreSQL dumps are internally
consistent, but freezing app writes is what keeps the separate receipt archive in
the same operational snapshot. The standard commands inside the provided stack are:

```sh
docker compose stop app
docker compose exec -T db pg_dump -U postgres --format=custom unincognito > database.dump
docker compose run --rm --no-deps -T app tar -C /data -cf - . > receipts.tar
docker compose start app
```

These binary redirections are for a POSIX shell. On Windows, use Python binary
file handles with `subprocess.run(stdout=file)` as the shipped restore harness
does; older PowerShell text pipelines can corrupt dump/archive bytes. Restrict
files from creation (mode 0600 and a0700 directory on POSIX; an owner-only ACL on
Windows). Compute SHA-256 for both files and store a dated manifest. A checksum
detects corruption; it does not authenticate an untrusted backup.

Export `MASTER_ENCRYPTION_KEY` and `SESSION_SIGNING_KEY` from the deployment's
private configuration into a separate protected key-backup file. Preserve the
32-byte base64 values without displaying them. The restore harness implements
exclusive file creation and key-length validation; its local proof files stay
under ignored `data/backup-proof-*` and separate `data/backup-keys-*.json` paths.
Move real operational backups and keys to your encrypted backup system afterward.
Caddy's `caddy-data`/`caddy-config` volumes hold TLS state; preserve them too or
plan certificate renewal and, for local development, renewed local CA trust.

## Tested restore harness

For the local validation stack, with no discovery requests:

```sh
python scripts/test_backup_restore.py --env-file data/compose-validation.env --project unincognito-saas-validation
```

The harness pauses the app, writes a custom PostgreSQL dump and receipt tar,
exports both application keys privately, restarts the app, and verifies archive
paths and checksums. It creates a disposable database and a uniquely labeled
volume, restores the dump and files, verifies a volume-only marker, compares
saved graph/receipt digests, decrypts saved provider credentials with the backed-up
master, and checks that a wrong master fails. Only aggregate proof is written to
the artifact. Temporary restore resources are removed by exact generated name and
ownership label; the private backup/key files remain. It requires at least one
saved run and configured tenant provider key and never calls a discovery API.

For another project, supply its matching environment file and project name. This
harness uses the shipped Compose topology and local override for one-off offline
processes; it is a recovery test, not a replacement for your backup retention system.
Do not start a restored web app while verifying it.

## Disaster restore and cutover

1. Bring up a fresh database service with the expected `unincognito_app` role
   and an empty receipt volume. Keep the app/proxy stopped or unreachable.
2. Verify the manifest and reject archive members that are absolute paths,
   contain `..`, symlinks, hardlinks or devices before extracting anything.
3. Create an empty target database owned by `unincognito_app`. Restore the
   custom archive with `pg_restore --clean --if-exists --no-owner --role
   unincognito_app --exit-on-error --single-transaction` against that **new**
   database. Never point `--clean` at the surviving production database.
4. Extract receipts into the new assigned volume as UID10001. Put the matching
   master/signing keys into the private deployment configuration. New database
   passwords can differ; provider ciphertext still requires the original master.
5. Compare graph bytes, receipt/body hashes and a decrypted provider-key read
   offline. Run `ANALYZE` after restoration. Reject a partial or mismatched restore.
6. Apply every erasure that occurred after the backup. A non-identifying deletion
   log cannot reconstruct tenant mappings from an old snapshot: use protected
   operator erasure records or discard the affected backup set. Never reactivate
   erased tenants by restoring an older dump. Expire affected exports/backups too.
7. Using a trusted offline administration process, call
   `tenant_admin.interrupt_jobs(tx)` inside each restored active tenant's scoped
   transaction. This fences historical queued/running work and records terminal
   audit events. Do not replay those jobs automatically or reset monthly quotas.
8. Point the app at the verified replacement database/volume, recreate it to load
   the correct secrets, check `/ready`, verify login/export, then allow traffic.
   Retain the untouched source until cutover is accepted.

Retain backups only as long as your documented data policy allows. The application
erases its managed live data; it cannot erase external operator backups or downloaded
exports. Re-test restore after schema, image, database-version or key-rotation changes.

References: [PostgreSQL dump consistency and restore](https://www.postgresql.org/docs/17/backup-dump.html),
[pg_restore options](https://www.postgresql.org/docs/17/app-pgrestore.html).

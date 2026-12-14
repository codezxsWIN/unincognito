# Tenant storage migration

The CLI keeps its existing commands and uses tenant 1, the local operator.
The application store now lives in `tenant-store.sqlite3`. Tenant-owned subjects,
investigations, evidence, graph nodes, graph edges, coverage, consent records,
mailbox challenges, verified mailbox grants, mailbox audits and encrypted-key
records have tenant foreign keys and composite primary keys. Child records
also reference their parent through a composite tenant/parent foreign key.

Every repository transaction requires a positive integer tenant ID. Reads,
updates and deletes acquire a tenant predicate at the connection guard as well
as in the repository. Unscoped SQLAlchemy statements, raw SQL and driver SQL
are rejected. Platform tenant provisioning is a separate control-plane operation.
An unavailable or suspended tenant cannot open a repository transaction.

## Upgrade an existing local installation

1. Stop the server using the data directory. The first import refuses to run
   while that directory's server lock is held. Keep a backup of the original
   directory before upgrading.
2. Start the upgraded CLI/server with the same `--data` directory. It imports
   `unincognito.sqlite3` into tenant 1 automatically, in one transaction. The
   original database is opened read-only and remains in place.
3. Check the saved investigations and graph. Reopening the upgraded store is
   idempotent. A subsequently changed legacy database raises a reconciliation
   error rather than overwriting records in the new store.

For an explicit import, including into PostgreSQL:

```sh
python -m unincognito.migrate_storage --source data/unincognito.sqlite3 --destination sqlite:///data/tenant-store.sqlite3
```

For a server database, set `DATABASE_URL` to its `postgresql+psycopg://` URL in
the server environment and omit `--destination`; avoid putting credentials in
shell history. The migration command prints counts and hashes, without records
or credentials. Schema creation and the version receipt are idempotent.

## Rollback

Before accepting new writes, stop the upgraded server and run the previous
release against the preserved `unincognito.sqlite3`. After accepting new writes,
back up both stores and reconcile those writes before rolling back. Do not run
old and new writers concurrently. No migration step deletes the legacy store,
and no automatic reverse migration discards tenant-owned data.

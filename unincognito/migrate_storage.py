"""Idempotent, non-destructive import of the former single-tenant SQLite store.

The source is opened read-only and retained unchanged. Stop the legacy server
before the first import. A changed legacy source is rejected after migration,
so mixed old/new writers cannot silently overwrite tenant-store changes.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from .model import now
from .tenant_db import Database
from .runtime import exclusive_server


def import_legacy(database, source):
    source = Path(source).resolve()
    source_id = hashlib.sha256(str(source).encode()).hexdigest()
    database.ensure_operator()
    with database.scoped(1) as transaction:
        imported = transaction.select('legacy_imports', ['source_id'], {'source_id':source_id}).first()
    if imported:
        return _import_legacy(database,source)
    # Enforce a quiescent first migration; a live legacy server holds this lock.
    with exclusive_server(source.parent):
        return _import_legacy(database,source)


def _import_legacy(database, source):
    source = Path(source).resolve()
    source_id = hashlib.sha256(str(source).encode()).hexdigest()
    # A SQLite backup includes committed WAL data and is consistent even if a
    # read-only process still has the old file open.
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as old:
        old.row_factory = sqlite3.Row
        snapshot = sqlite3.connect(':memory:')
        try:
            old.backup(snapshot)
            snapshot.row_factory = sqlite3.Row
            names = {row[0] for row in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            supported = ('subjects', 'runs', 'expansions', 'email_challenges', 'verified_emails', 'email_audits')
            records = {name: sorted([dict(row) for row in snapshot.execute('SELECT * FROM "'+name+'"')],
                                   key=lambda row:json.dumps(row,sort_keys=True))
                       for name in supported if name in names}
        finally:
            snapshot.close()
    source_sha = hashlib.sha256(json.dumps(records,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    database.ensure_operator()
    with database.scoped(1) as transaction:
        prior = transaction.select('legacy_imports', ['source_sha256','record'], {'source_id':source_id}).first()
        if prior:
            if prior[0] != source_sha:
                raise RuntimeError('Legacy store changed after import; stop legacy writers and reconcile explicitly')
            return dict(json.loads(prior[1]), already_imported=True)
        occupied = transaction.select('subjects', ['id'], limit=1).first()
        if occupied:
            raise RuntimeError('Tenant 1 already contains data; legacy import requires an empty operator tenant')
        for record in records.get('subjects', []):
            transaction.insert('subjects', record)
            consent = json.loads(record['record'])
            if consent.get('consent_sha256'):
                transaction.insert('consent_records',dict(id=record['id']+':'+consent['consent_sha256'],
                    subject_id=record['id'],record=record['record']))
        for record in records.get('runs', []):
            transaction.insert('investigations', record)
            transaction.save_projection(record['id'],json.loads(record['result']))
        for name in ('expansions','email_challenges','verified_emails','email_audits'):
            for record in records.get(name, []):
                if name == 'email_audits':
                    record['started_at'] = json.loads(record['record']).get('started_at') or now()
                transaction.insert(name, record)
        receipt = dict(tenant_id=1,source_id=source_id,source_sha256=source_sha,
                       source_hash_basis='canonical legacy table rows',
                       imported_at=now(),counts={name:len(rows) for name,rows in records.items()},
                       source_preserved=True,already_imported=False)
        transaction.insert('legacy_imports',dict(source_id=source_id,source_sha256=source_sha,record=json.dumps(receipt)))
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path)
    parser.add_argument('--destination',default=os.getenv('DATABASE_URL'),help='SQLite/PostgreSQL URL; defaults to DATABASE_URL')
    args = parser.parse_args()
    if not args.destination:
        parser.error('Set DATABASE_URL or supply --destination')
    database = Database(args.destination)
    try:
        print(json.dumps(import_legacy(database,args.source),indent=2))
    finally:
        database.engine.dispose()


if __name__ == '__main__':
    main()

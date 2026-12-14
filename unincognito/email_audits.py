"""Persistent mailbox audits, separate from identity graphs."""
from __future__ import annotations
import asyncio
import csv
import io
import json
import threading
import uuid
from .email_sources import EmailSources
from .email_verification import EmailVerifier
from .model import now


class EmailAudits:
    def __init__(self, store, cache):
        self.store, self.cache = store, cache

    def save(self, record):
        with self.store.connect() as db:
            db.upsert('email_audits',dict(id=record['audit_id'],subject_id=record['subject_id'],
                started_at=record.get('started_at') or now(),record=json.dumps(record)),update=['record'])

    def interrupt_pending(self):
        with self.store.connect() as db:
            records = db.select('email_audits', ['record']).fetchall()
        for row in records:
            record = json.loads(row[0])
            if record['state'] == 'loading':
                record.update(state='interrupted', finished_at=now(), error='Server stopped before this audit finished; start a new audit.')
                self.save(record)

    def active(self):
        with self.store.connect() as db:
            return any(json.loads(row[0])['state'] == 'loading' for row in db.select('email_audits', ['record']))

    def authorize_record(self, record, subject_id):
        if not record or record['subject_id'] != subject_id:
            raise FileNotFoundError('Email audit does not exist for this identity')
        grant = EmailVerifier(self.store).authorize(subject_id, record['email'])
        if grant['consent_sha256'] != record['consent_sha256']:
            raise PermissionError('Consent changed; this saved audit cannot be opened')
        return record

    def get(self, audit_id, subject_id):
        with self.store.connect() as db:
            row = db.select('email_audits', ['record'], {'id':audit_id}).fetchone()
        return self.authorize_record(json.loads(row[0]) if row else None, subject_id)

    def list(self, subject_id):
        self.store.authorize(subject_id, 'live')
        with self.store.connect() as db:
            rows = db.select('email_audits', ['record'], {'subject_id':subject_id},order_by=['-started_at'],limit=30).fetchall()
        records = []
        for row in rows:
            try: record = self.authorize_record(json.loads(row[0]), subject_id)
            except PermissionError: continue
            records.append({key: record.get(key) for key in ('audit_id', 'email', 'state', 'started_at', 'finished_at')})
        return records

    def start(self, data):
        # Constructing the service checks the entered-code grant before any
        # transport/cache creation. HTTP only exposes the live mode.
        service = EmailSources(self.store, data['subject_id'], data['email'], self.cache,
                               domains=data.get('domains', []), confirm_own_domains=data.get('confirm_own_domains') is True,
                               oracle_enabled=data.get('oracle_enabled',False),oracle_sites=data.get('oracle_sites',[]),
                               acknowledge_oracle_warning=data.get('acknowledge_oracle_warning',False))
        record = dict(audit_id=uuid.uuid4().hex[:16], subject_id=service.subject_id, email=service.address,
                      consent_sha256=service.grant['consent_sha256'], state='loading', started_at=now(),
                      channels=[], rows=[], requests=0, events=[], http_attempts=[])
        self.save(record)

        def progress(snapshot):
            self.save(dict(record, **snapshot))

        def worker():
            try:
                result = asyncio.run(service.run(progress=progress))
                states = {channel['state'] for channel in result['channels']}
                result.update(state='partial' if states - {'ok', 'no_match', 'not_requested', 'absent'} else 'finished', finished_at=now())
                progress(result)
            except Exception as exc:
                with self.store.connect() as db:
                    row = db.select('email_audits', ['record'], {'id':record['audit_id']}).fetchone()
                saved = json.loads(row[0])
                saved.update(state='error', finished_at=now(), error=str(exc))
                self.save(saved)
        threading.Thread(target=worker, daemon=True).start()
        return record['audit_id']


CSV_FIELDS = ('site', 'channel', 'evidence_class', 'quote', 'confidence', 'timestamp', 'source_url', 'source_family', 'body_hash', 'interpretation')


def audit_csv(record, channel=''):
    """Same row filter as the UI. Neutralize spreadsheet formula cells."""
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(CSV_FIELDS)
    for row in record.get('rows', []):
        if channel and channel not in row.get('channels', [row.get('channel')]): continue
        cells = []
        for key in CSV_FIELDS:
            value = str(row.get(key, ''))
            if key == 'channel': value = ', '.join(row.get('channels', [value]))
            if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')): value = "'" + value
            cells.append(value)
        writer.writerow(cells)
    return output.getvalue()

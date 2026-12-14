"""Read a local snapshot captured through Codex's connected Gmail tools.

The standalone server cannot call the chat's Gmail connector or inherit its
credentials. These are dated connector observations, not a live OAuth session.
"""
import json
from urllib.parse import urlsplit
from .model import digest


def gmail_snapshot(directory):
    path=directory/'connected-gmail.json'
    if not path.exists():return {'state':'not_imported','records':[]}
    if path.stat().st_size>2_000_000:raise ValueError('Gmail evidence snapshot is too large')
    data=json.loads(path.read_text(encoding='utf8'))
    if not isinstance(data,dict) or data.get('source')!='gmail_connector_snapshot':
        raise ValueError('Invalid Gmail connector snapshot')
    if not isinstance(data.get('records'),list) or len(data['records'])>500:
        raise ValueError('Invalid Gmail evidence records')
    for row in data['records']:
        if not isinstance(row,dict):raise ValueError('Invalid Gmail evidence row')
        if any(not isinstance(row.get(k),str) for k in ('source_url','quote','source_hash','subject','sender','observed_at')):
            raise ValueError('Missing Gmail evidence fields')
        u=urlsplit(row['source_url'])
        if u.scheme!='https' or u.hostname!='mail.google.com' or u.username or u.password or u.port not in (None,443):
            raise ValueError('Gmail source must be a message link')
        fields={k:row[k] for k in ('source_url','quote','subject','sender','observed_at')}
        if digest(json.dumps(fields,sort_keys=True,ensure_ascii=False).encode())!=row['source_hash']:
            raise ValueError('Gmail evidence digest mismatch')
    return dict(data,state='imported_snapshot',identity_claim=False)

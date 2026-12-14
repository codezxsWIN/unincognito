"""Cold backup + isolated restore of the provided Compose stack; no discovery requests."""
import argparse
import base64
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import re
import secrets
import subprocess
import sys
import tarfile


PROBE='''
import base64,hashlib,json,os
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.engine import make_url
from unincognito.saas import create_app
from unincognito.tenant_db import Database,tenants
from unincognito.tenant_keys import KeyVault
from unincognito.credentials import NAMES
url=make_url(os.environ['DATABASE_URL'])
if config.get('database'):url=url.set(database=config['database'])
db=Database(url)
try:
    if config.get('marker_file'):assert (Path('/data')/config['marker_file']).read_text()==config['marker_value'],'Probe is not on the isolated restore volume'
    vault=KeyVault(db,base64.b64decode(config['master_key'],validate=True))
    with db.engine.connect() as conn:ids=conn.execute(select(tenants.c.id).where(tenants.c.status=='active')).scalars().all()
    runs=[];keys={}
    for id in ids:
        with db.scoped(id) as tx:
            runs.extend((id,row['id'],row['result']) for row in tx.select('investigations').mappings())
            if not tx.select('api_keys').first():continue
            actor=next(row for row in tx.select('operators').mappings() if row['verified_at'] and row['role'] in ('tenant_admin','platform_admin'))
            values=vault.credentials(id,actor['id'])
            for name in NAMES:
                if values.get(name):keys[str(id)+':'+name]=hashlib.sha256(values.get(name).encode()).hexdigest()
    files=[]
    for path in sorted(Path('/data').rglob('*')):
        if path.is_file() and path.name!=config.get('marker_file'):files.append((path.relative_to('/data').as_posix(),hashlib.sha256(path.read_bytes()).hexdigest()))
    print(json.dumps({'graph_count':len(runs),'graph_digest':hashlib.sha256(json.dumps(sorted(runs)).encode()).hexdigest(),
        'key_proof':keys,'receipt_file_count':len(files),'receipt_digest':hashlib.sha256(json.dumps(files).encode()).hexdigest()}))
finally:db.engine.dispose()
'''
BRIDGE='import json,sys\nconfig=json.loads(sys.stdin.readline())\ntry:exec(sys.stdin.read())\nexcept Exception as exc:print(json.dumps({"error_type":type(exc).__name__}));sys.exit(9)'


def private_file(path,mode='wb'):
    return os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),mode)


def sha256(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
    return value.hexdigest()


def validate_archive(path):
    with tarfile.open(path,'r:') as archive:
        for entry in archive:
            name=PurePosixPath(entry.name)
            if name.is_absolute() or '..' in name.parts or not (entry.isfile() or entry.isdir()):
                raise ValueError('Archive contains an unsafe path or link')


def run(args):
    prefix=['docker','compose','--env-file',args.env_file,'-p',args.project,'-f','docker-compose.yml','-f','deploy/compose.local.yml']
    def command(argv,**kwargs):
        result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kwargs)
        if result.returncode:raise RuntimeError('Docker operation failed with exit '+str(result.returncode))
        return result.stdout
    values={}
    for line in Path(args.env_file).read_text(encoding='utf-8-sig').splitlines():
        name,sep,value=line.partition('=')
        if sep and name in ('MASTER_ENCRYPTION_KEY','SESSION_SIGNING_KEY'):
            value=value.strip().strip('"\'')
            if len(base64.b64decode(value,validate=True))!=32:raise ValueError('Backup key must decode to 32 bytes')
            values[name]=value
    if set(values)!={'MASTER_ENCRYPTION_KEY','SESSION_SIGNING_KEY'}:raise ValueError('Both deployment keys are required')
    marker=secrets.token_hex(8);root=Path('data')/('backup-proof-'+marker);root.mkdir(mode=0o700,parents=True)
    key_path=Path('data')/('backup-keys-'+marker+'.json')
    with private_file(key_path,'w') as stream:json.dump(values,stream)
    def payload(database=None,wrong_key=False):
        return (json.dumps({'database':database,'master_key':base64.b64encode(b'x'*32).decode() if wrong_key else values['MASTER_ENCRYPTION_KEY'],
            **({'marker_file':'.restore-proof-'+marker,'marker_value':marker} if database else {})})+'\n'+PROBE).encode()
    original=json.loads(command(prefix+['exec','-T','app','python','-c',BRIDGE],input=payload()))
    assert original['graph_count'] and original['key_proof'] and original['receipt_file_count'],'A real saved run, provider key and receipts are required'
    image=command(prefix+['images','-q','app']).decode().strip();assert re.fullmatch(r'(?:sha256:)?[0-9a-f]{12,64}',image)
    command(prefix+['stop','--timeout','45','app'])
    try:
        for filename,argv in [('database.dump',prefix+['exec','-T','db','pg_dump','-U','postgres','--format=custom','unincognito']),
                              ('receipts.tar',prefix+['run','--rm','--no-deps','-T','app','tar','-C','/data','-cf','-','.'])]:
            with private_file(root/filename) as stream:
                result=subprocess.run(argv,stdout=stream,stderr=subprocess.PIPE)
                if result.returncode:raise RuntimeError('Cold backup command failed')
    finally:command(prefix+['start','app'])
    validate_archive(root/'receipts.tar')
    manifest={'created_at':datetime.now(timezone.utc).isoformat(),'files':{name:sha256(root/name) for name in ('database.dump','receipts.tar')},'keys_exported_separately':True}
    with private_file(root/'manifest.json','w') as stream:json.dump(manifest,stream,indent=2)
    for name,checksum in manifest['files'].items():assert sha256(root/name)==checksum
    database='unincognito_restore_'+marker;volume='unincognito-restore-test-'+marker
    assert database.startswith('unincognito_restore_') and volume.startswith('unincognito-restore-test-')
    db_created=volume_created=False
    try:
        command(prefix+['exec','-T','db','createdb','-U','postgres','-T','template0','-O','unincognito_app',database]);db_created=True
        with (root/'database.dump').open('rb') as stream:
            command(prefix+['exec','-T','db','pg_restore','-U','postgres','--dbname',database,'--clean','--if-exists','--no-owner','--role','unincognito_app','--exit-on-error','--single-transaction'],stdin=stream)
        command(['docker','volume','create','--label','unincognito.restore-test='+marker,volume]);volume_created=True
        mount='type=volume,source='+volume+',target=/data'
        with (root/'receipts.tar').open('rb') as stream:command(['docker','run','--rm','--read-only','-i','--mount',mount,image,'tar','-C','/data','-xf','-'],stdin=stream)
        command(['docker','run','--rm','--read-only','--mount',mount,image,'python','-c',
                 "from pathlib import Path;Path('/data/.restore-proof-"+marker+"').write_text('"+marker+"')"])
        # Compose supplies DATABASE_URL without printing it or passing a key in argv.
        # A temporary override volume is never attached to the live app service.
        probe_args=prefix+['run','--rm','--no-deps','-T','--volume',volume+':/data','app','python','-c',BRIDGE]
        with key_path.open() as stream:restored_keys=json.load(stream)
        assert restored_keys==values
        restored=json.loads(command(probe_args,input=payload(database)))
        assert restored==original,'Restored graph/key/receipt snapshot differs'
        failure=subprocess.run(probe_args,input=payload(database,wrong_key=True),capture_output=True)
        assert failure.returncode==9 and json.loads(failure.stdout)['error_type']=='KeyUnavailable'
        receipt={'postgres_custom_dump':'pass','receipt_archive_sha256':'pass','archive_path_validation':'pass',
            'graph_roundtrip':'pass','graph_count':original['graph_count'],'receipt_file_count':original['receipt_file_count'],
            'provider_key_decryption_with_backed_up_master':'pass','wrong_master_rejected':'pass','session_key_backup':'pass',
            'production_database_untouched_by_restore':True,'restore_uses_disposable_database_and_volume':True,'isolated_volume_marker_verified':True,'external_discovery_requests':0,
            'backup_manifest':manifest}
    finally:
        if db_created:command(prefix+['exec','-T','db','dropdb','-U','postgres','--force',database])
        if volume_created:
            record=json.loads(command(['docker','volume','inspect',volume]))[0]
            if record['Name']!=volume or record.get('Labels',{}).get('unincognito.restore-test')!=marker:raise ValueError('Refusing to remove an unowned volume')
            command(['docker','volume','rm',volume])
    Path(args.out).parent.mkdir(parents=True,exist_ok=True);Path(args.out).write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--env-file',required=True)
    parser.add_argument('--project',default='unincognito-saas-validation');parser.add_argument('--out',default='artifacts/saas/phase12/backup-restore.json')
    try:run(parser.parse_args())
    except Exception as exc:print('backup_restore_failed error_type='+type(exc).__name__,file=sys.stderr);raise SystemExit(1)

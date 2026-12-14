"""Generate new deployment secrets without printing or overwriting them."""
import argparse
import base64
import os
from pathlib import Path
import re
import secrets


def initialize(path,domain):
    if not isinstance(domain,str) or len(domain)>253 or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?',domain):
        raise ValueError('Use a hostname without a scheme, port or path')
    if any(not label or len(label)>63 or label.startswith('-') or label.endswith('-') for label in domain.split('.')):
        raise ValueError('Invalid hostname')
    values={'APP_DOMAIN':domain,'APP_ORIGIN':'https://'+domain,
            'POSTGRES_PASSWORD':secrets.token_hex(32),
            'APP_DB_PASSWORD':secrets.token_hex(32),
            'SESSION_SIGNING_KEY':base64.b64encode(secrets.token_bytes(32)).decode(),
            'MASTER_ENCRYPTION_KEY':base64.b64encode(secrets.token_bytes(32)).decode(),
            'BILLING_DISABLED':'true','ERASURE_GRACE_DAYS':'30',
            'UNINCOGNITO_SMTP_HOST':'','UNINCOGNITO_SMTP_FROM':'',
            'UNINCOGNITO_SMTP_TLS':'ssl','UNINCOGNITO_SMTP_PORT':'465',
            'UNINCOGNITO_SMTP_USERNAME':'','UNINCOGNITO_SMTP_PASSWORD':''}
    # Exclusive creation and restrictive POSIX mode from the first byte.
    descriptor=os.open(Path(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(descriptor,'w',encoding='utf-8') as stream:
        stream.write('# Private deployment settings. Back up both application keys.\n')
        for name,value in values.items():stream.write(name+'='+value+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',default='.env');parser.add_argument('--domain',default='localhost')
    args=parser.parse_args()
    try:initialize(args.out,args.domain)
    except FileExistsError:raise SystemExit('Refusing to overwrite existing settings; use --out with a new private path')
    except ValueError as exc:raise SystemExit(str(exc))
    print('Created private deployment settings; secret values were not printed.')

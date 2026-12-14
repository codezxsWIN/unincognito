"""Offline master-key rewrap. Credentials are read from the environment only."""
import argparse
import json
import os
from .configuration import load_local_env
from .tenant_db import Database
from .tenant_keys import KeyVault,master_key


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['rotate-master'])
    parser.add_argument('--data',default='data/saas')
    args=parser.parse_args(argv)
    load_local_env()
    old=master_key(os.getenv('MASTER_ENCRYPTION_KEY'))
    try:new=master_key(os.getenv('NEW_MASTER_ENCRYPTION_KEY'))
    except ValueError:
        raise ValueError('NEW_MASTER_ENCRYPTION_KEY must be 32 bytes encoded as base64') from None
    database=Database(os.environ['DATABASE_URL']) if os.getenv('DATABASE_URL') else Database.local(args.data)
    try:
        count=KeyVault(database,old).rewrap_all(new)
        print(json.dumps({'rewrapped_provider_records':count,'plaintext_provider_keys_decrypted':False}))
    finally:database.engine.dispose()


if __name__=='__main__':main()

"""AES-GCM envelope encryption for tenant-owned provider credentials."""
from __future__ import annotations
import base64
import json
import os
import re
from contextlib import contextmanager

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from . import audit
from .auth import operators
from .model import now
from .tenant_db import TenantTransaction,tenants
from .credentials import SecretValues

PROVIDERS={'tavily':'TAVILY_API_KEY','hibp':'HIBP_API_KEY'}


class KeyUnavailable(RuntimeError):pass


def master_key(encoded):
    try:
        if not isinstance(encoded,str):raise ValueError()
        value=base64.b64decode(encoded,validate=True)
        if len(value)!=32:raise ValueError()
        return value
    except (ValueError,TypeError):
        raise ValueError('MASTER_ENCRYPTION_KEY must be 32 bytes encoded as base64') from None


def seal(key,plaintext,aad):
    nonce=os.urandom(12)
    return base64.b64encode(nonce+AESGCM(key).encrypt(nonce,plaintext,aad)).decode()


def unseal(key,envelope,aad):
    try:
        data=base64.b64decode(envelope,validate=True)
        if len(data)<28:raise ValueError()
        return AESGCM(key).decrypt(data[:12],data[12:],aad)
    except (InvalidTag,ValueError,TypeError):
        raise KeyUnavailable('Stored credentials cannot be decrypted with the configured master key') from None


def aad(tenant_id,provider='dek'):
    return f'unincognito/provider-keys/v1/tenant/{tenant_id}/{provider}'.encode()


class KeyVault:
    def __init__(self,database,key):
        if not isinstance(key,bytes) or len(key)!=32:
            raise ValueError('MASTER_ENCRYPTION_KEY must decode to exactly 32 bytes')
        self.database,self._master=database,key
        database.migrate(3)

    def _actor(self,transaction,operator_id,write=False):
        row=transaction.select('operators',filters={'id':operator_id}).mappings().first()
        if not row or not row['verified_at'] or (write and row['role'] not in ('tenant_admin','platform_admin')):
            raise PermissionError('Provider settings are unavailable for this operator')

    @staticmethod
    def _provider(provider):
        if provider not in PROVIDERS:raise ValueError('Supported key providers are Tavily and HIBP')

    def status(self,tenant_id,operator_id):
        with self.database.scoped(tenant_id) as transaction:
            self._actor(transaction,operator_id)
            rows={row['provider']:row for row in transaction.select('api_keys').mappings()}
            return [dict(provider=name,configured=name in rows,
                         masked='••••'+rows[name]['last_four'] if name in rows else '',
                         updated_at=rows[name]['updated_at'] if name in rows else None) for name in PROVIDERS]

    def put(self,tenant_id,operator_id,provider,value):
        self._provider(provider)
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{8,4096}',value):
            raise ValueError('Enter a valid provider API key without whitespace')
        if provider=='hibp' and not re.fullmatch(r'[A-Fa-f0-9]{32}',value):
            raise ValueError('Enter a valid 32-character HIBP API key')
        with self.database.scoped(tenant_id) as transaction:
            self._actor(transaction,operator_id,True)
            first=transaction.select('api_keys',limit=1).mappings().first()
            if first:
                wrapped=first['wrapped_dek'];dek=unseal(self._master,wrapped,aad(tenant_id))
            else:
                dek=AESGCM.generate_key(bit_length=256)
                wrapped=seal(self._master,dek,aad(tenant_id))
            stamp=now()
            transaction.upsert('api_keys',dict(provider=provider,wrapped_dek=wrapped,
                ciphertext=seal(dek,value.encode(),aad(tenant_id,provider)),last_four=value[-4:],
                created_at=stamp,updated_at=stamp),update=['wrapped_dek','ciphertext','last_four','updated_at'])
            audit.record(transaction,operator_id,'key_rotated','provider:'+provider,
                         metadata={'provider':provider,'rotation':'provider_key'})
        return next(row for row in self.status(tenant_id,operator_id) if row['provider']==provider)

    def credentials(self,tenant_id,operator_id,*,purpose='scan'):
        if purpose not in ('scan','preflight'):raise ValueError('Unsupported credential-read purpose')
        values={}
        with self.database.scoped(tenant_id) as transaction:
            self._actor(transaction,operator_id)
            for row in transaction.select('api_keys').mappings():
                provider=row['provider'];self._provider(provider)
                dek=unseal(self._master,row['wrapped_dek'],aad(tenant_id))
                try:values[PROVIDERS[provider]]=unseal(dek,row['ciphertext'],aad(tenant_id,provider)).decode()
                except UnicodeError:raise KeyUnavailable('Stored provider credential is malformed') from None
                audit.record(transaction,operator_id,'key_read','provider:'+provider,
                             metadata={'provider':provider,'purpose':purpose})
        return SecretValues(values)

    def delete(self,tenant_id,operator_id,provider):
        self._provider(provider)
        with self.database.scoped(tenant_id) as transaction:
            self._actor(transaction,operator_id,True)
            deleted=transaction.delete('api_keys',{'provider':provider}).rowcount
            if deleted:audit.record(transaction,operator_id,'key_rotated','provider:'+provider,
                                    metadata={'provider':provider,'rotation':'removed'})

    def rewrap_all(self,new_master):
        """Trusted offline maintenance operation; stop application writers first."""
        if not isinstance(new_master,bytes) or len(new_master)!=32:
            raise ValueError('The replacement master key must be exactly 32 bytes')
        count=0
        with self.database.engine.begin() as connection:
            ids=connection.execute(select(tenants.c.id).order_by(tenants.c.id).with_for_update()).scalars().all()
            for tenant_id in ids:
                transaction=TenantTransaction(self.database,connection,tenant_id)
                rows=transaction.select('api_keys').mappings().all()
                for row in rows:
                    dek=unseal(self._master,row['wrapped_dek'],aad(tenant_id))
                    wrapped=seal(new_master,dek,aad(tenant_id))
                    transaction.update('api_keys',{'wrapped_dek':wrapped,'updated_at':now()},{'provider':row['provider']})
                    audit.record(transaction,'maintenance','key_rotated','provider:'+row['provider'],
                        metadata={'provider':row['provider'],'rotation':'master_rewrap'})
                    count+=1
        self._master=new_master
        return count


class TenantEngines:
    def __init__(self,database,vault,directory,*,quotas=None):
        from .quota import Quotas
        self.database,self.vault,self.directory=database,vault,directory
        self.quotas=quotas or Quotas(database,directory)

    def create(self,tenant_id,operator_id,subject_id,**options):
        from pathlib import Path
        from .engine import Engine
        from .store import Store
        from .quota import LeaseLost
        job_id=options.pop('job_id',None);job_token=options.pop('job_token',None)
        live=options.get('mode','live')=='live'
        @contextmanager
        def write_guard():
            with self.database.scoped(tenant_id):
                if live:
                    if not job_id or not job_token:raise LeaseLost()
                    self.quotas.require_lease(tenant_id,job_id,job_token,operator_id=operator_id,subject_id=subject_id)
                else:
                    Store(Path(self.directory)/'tenants'/str(tenant_id),tenant_id=tenant_id,database=self.database).authorize(subject_id,'offline')
                yield
        # Construction creates private directories too, so it shares the fence.
        with write_guard():
            root=Path(self.directory)/'tenants'/str(tenant_id)
            credentials=self.vault.credentials(tenant_id,operator_id)
            if live and not credentials.get('TAVILY_API_KEY'):
                raise KeyUnavailable('Configure this tenant\'s Tavily key before running a live scan')
            store=Store(root,tenant_id=tenant_id,database=self.database)
            before=(lambda method,url:self.quotas.consume_request(tenant_id,method,url,job_id=job_id,job_token=job_token)) if live else None
            return Engine(store,subject_id,root/'receipts',credentials=credentials,search_provider='tavily',before_request=before,write_guard=write_guard,**options)

"""Consentful account erasure: tombstone first, then purge managed files and rows."""
from datetime import datetime,timezone
import hashlib
import hmac
import logging
import os
from pathlib import Path
import shutil
import time
import threading
import uuid

from sqlalchemy import Column,Float,String,Table,Text,select
from sqlalchemy.exc import SQLAlchemyError

from . import audit
from .billing import BillingUnavailable
from .model import now
from .quota import auth_rate_windows
from .tenant_admin import administrator,interrupt_jobs,lock_tenants
from .tenant_db import TenantTransaction,metadata,owned_table,tenants,tenant_id as valid_tenant_id

erasure_requests=owned_table('erasure_requests',Column('id',String(32),nullable=False),
    Column('created_at',Text,nullable=False),Column('due_epoch',Float,nullable=False),Column('mode',String(20),nullable=False))
deletion_log=Table('deletion_log',metadata,Column('id',String(32),primary_key=True),Column('action',String(40),nullable=False),
    Column('created_at',Text,nullable=False),Column('mode',String(20),nullable=False))


class ErasurePending(RuntimeError):
    def __init__(self,receipt):
        super().__init__('Workspace disabled; erasure is pending retry')
        self.receipt=receipt


class TenantErasure:
    def __init__(self,database,directory,billing,rate_secret,*,clock=time.time,auth_clock=time.time,grace_days=None):
        self.database,self.directory,self.billing,self.rate_secret=database,Path(directory).resolve(),billing,rate_secret
        self.clock,self.auth_clock=clock,auth_clock
        try:self.grace_days=int(os.getenv('ERASURE_GRACE_DAYS','30')) if grace_days is None else grace_days
        except ValueError:raise ValueError('ERASURE_GRACE_DAYS must be an integer') from None
        if type(self.grace_days) is not int or not 0<=self.grace_days<=365:raise ValueError('Erasure grace must be between 0 and 365 days')
        database.migrate(6)

    def settings(self,principal):
        with self.database.engine.begin() as connection:
            lock_tenants(connection,principal.tenant_id)
            administrator(self.database,connection,principal,clock=self.auth_clock)
        return {'tenant_id':principal.tenant_id,'grace_days':self.grace_days}

    def request(self,principal,target,confirmation,*,immediate=False):
        target=valid_tenant_id(target)
        if principal.role!='platform_admin' and target!=principal.tenant_id:raise PermissionError('Cannot erase another workspace')
        if confirmation!=str(target) or type(immediate) is not bool:raise ValueError('Type the exact tenant ID to confirm erasure')
        with self.database.engine.begin() as connection:
            lock_tenants(connection,principal.tenant_id,target)
            actor,operator=administrator(self.database,connection,principal,clock=self.auth_clock)
            if operator['role']!='platform_admin' and target!=principal.tenant_id:raise PermissionError('Cannot erase another workspace')
            state=connection.execute(select(tenants.c.status).where(tenants.c.id==target)).scalar()
            if state is None:return None
            scope=TenantTransaction(self.database,connection,target)
            previous=scope.select('erasure_requests').mappings().first()
            if previous:
                receipt=dict(previous)
                if immediate and receipt['mode']!='immediate':
                    receipt.update(due_epoch=self.clock(),mode='immediate')
                    scope.update('erasure_requests',{'due_epoch':receipt['due_epoch'],'mode':'immediate'}, {})
                    audit.record(actor,principal.operator_id,'tenant_deletion_requested',audit.reference('tenant',target))
            else:
                self.billing.cancel_for_erasure(scope)
                interrupt_jobs(scope);scope.delete('auth_sessions',{});scope.delete('auth_actions',{})
                stamp=now();receipt=dict(id=uuid.uuid4().hex,created_at=stamp,due_epoch=self.clock()+(0 if immediate else self.grace_days*86400),mode='immediate' if immediate else 'scheduled')
                scope.insert('erasure_requests',receipt)
                audit.record(actor,principal.operator_id,'tenant_deletion_requested',audit.reference('tenant',target))
                connection.execute(tenants.update().where(tenants.c.id==target).values(status='deleted'))
        accepted=dict(deleted=False,state='scheduled',deletion_receipt=receipt['id'],due_at=datetime.fromtimestamp(receipt['due_epoch'],timezone.utc).isoformat())
        if receipt['due_epoch']<=self.clock():
            try:
                result=self.finalize(target)
                if result is None and self.database.tenant(target) is None:
                    # Another process's reaper may finish after the tombstone
                    # commits but before this request acquires its purge lock.
                    return dict(deleted=True,state='erased',deletion_receipt=receipt['id'])
                return result or accepted
            except (OSError,ValueError,SQLAlchemyError):
                raise ErasurePending(dict(accepted,state='pending_retry')) from None
        return accepted

    @staticmethod
    def _remove(path,parent):
        parent=parent.resolve();expected=parent/path.name
        if path.is_symlink() or path.resolve()!=expected or expected.parent!=parent:
            raise ValueError('Managed erasure path is outside its assigned directory')
        if not path.exists():return
        if path.is_dir():shutil.rmtree(path)
        else:path.unlink()

    def finalize(self,target):
        target=valid_tenant_id(target)
        with self.database.engine.begin() as connection:
            lock_tenants(connection,target)
            state=connection.execute(select(tenants.c.status).where(tenants.c.id==target)).scalar()
            if state is None:return None
            scope=TenantTransaction(self.database,connection,target);receipt=scope.select('erasure_requests').mappings().first()
            if state!='deleted' or not receipt or receipt['due_epoch']>self.clock():return None
            parent=self.directory/'tenants'
            if parent.resolve()!=parent:raise ValueError('Managed tenant directory cannot be a symlink')
            self._remove(parent/str(target),parent)
            # Original single-tenant imports belong to tenant1; their managed
            # source database/receipts must not survive that tenant's erasure.
            if target==1 and scope.select('legacy_imports',['source_id'],limit=1).first():
                for name in ('unincognito.sqlite3','unincognito.sqlite3-wal','unincognito.sqlite3-shm','receipts','email-receipts'):
                    self._remove(self.directory/name,self.directory)
            operators=scope.select('operators',['email']).all()
            for row in operators:
                bucket=hmac.new(self.rate_secret,('email:'+row[0].strip().casefold()).encode(),hashlib.sha256).hexdigest()
                connection.execute(auth_rate_windows.delete().where(auth_rate_windows.c.bucket==bucket))
            audit.record(scope,'erasure','tenant_deleted',audit.reference('tenant',target))
            # Other administrators may have logged operations on this tenant.
            # Retain their action/time, remove the erased target and context.
            for id in connection.execute(select(tenants.c.id)).scalars().all():
                tx=TenantTransaction(self.database,connection,id)
                tx.update('audit_events',dict(target_ref='erased',ip=None,user_agent=None,metadata='{}'),{'target_ref':audit.reference('tenant',target)})
            connection.execute(deletion_log.insert().values(id=receipt['id'],action='tenant_deleted',created_at=now(),mode=receipt['mode']))
            connection.execute(tenants.delete().where(tenants.c.id==target))
            return dict(deleted=True,state='erased',deletion_receipt=receipt['id'])

    def reap_due(self):
        with self.database.engine.connect() as connection:ids=connection.execute(select(tenants.c.id).where(tenants.c.status=='deleted')).scalars().all()
        completed=[];errors=[]
        for id in ids:
            try:result=self.finalize(id)
            except (OSError,ValueError,SQLAlchemyError) as exc:
                # Never log paths, SQL parameters or tenant references after an
                # erasure request. One failed tenant cannot starve the others.
                errors.append(type(exc).__name__)
                continue
            if result:completed.append(result['deletion_receipt'])
        return {'completed':completed,'pending':len(ids)-len(completed),'errors':errors}


class ErasureMaintenance:
    def __init__(self,service,*,interval=60):
        if not isinstance(interval,(int,float)) or not 0<interval<=3600:raise ValueError('Invalid erasure polling interval')
        self.service,self.interval=service,interval
        self.stopped=threading.Event();self.thread=None;self.last_result=None

    def tick(self):
        try:
            self.last_result=self.service.reap_due()
        except SQLAlchemyError as exc:
            self.last_result={'completed':[],'pending':None,'errors':[type(exc).__name__]}
        for kind in self.last_result['errors']:
            logging.getLogger(__name__).warning({'event':'erasure_retry','error_type':kind})
        return self.last_result

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stopped.clear()
        def run():
            while not self.stopped.is_set():
                self.tick()
                if self.stopped.wait(self.interval):break
        self.thread=threading.Thread(target=run,name='erasure-maintenance',daemon=True);self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:self.thread.join()

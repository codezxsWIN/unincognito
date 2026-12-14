"""Atomic monthly usage, API throttles, and tenant-owned scan leases."""
from __future__ import annotations

from dataclasses import dataclass,field
from datetime import datetime,timezone
import hashlib
import hmac
import json
import math
import os
import secrets
import time

from sqlalchemy import Column,Float,ForeignKeyConstraint,Integer,String,Table,Text,select

from .auth import operators
from . import audit
from .billing import enforce_grace
from .model import now
from .store import Store
from .tenant_db import metadata,owned_table,tenants

usage_periods=owned_table('usage_periods',Column('period',String(7),primary_key=True),
    Column('scans',Integer,nullable=False),Column('requests',Integer,nullable=False))
tenant_rate_windows=owned_table('tenant_rate_windows',Column('scope',String(30),primary_key=True),
    Column('window_start',Integer,primary_key=True),Column('count',Integer,nullable=False))
scan_jobs=owned_table('scan_jobs',Column('id',String(64),primary_key=True),
    Column('subject_id',Text,nullable=False),Column('operator_id',String(64),nullable=False),
    Column('consent_sha256',String(64),nullable=False),
    Column('state',String(20),nullable=False),Column('options',Text,nullable=False),
    Column('created_at',Text,nullable=False),Column('started_at',Text),Column('finished_at',Text),
    Column('lease_hash',String(64)),Column('lease_until',Float),
    Column('requests',Integer,nullable=False),Column('error_code',String(80)),
    ForeignKeyConstraint(['tenant_id','operator_id'],['operators.tenant_id','operators.id'],ondelete='CASCADE'),subject=True)
# Anonymous authentication has no tenant yet. Store only keyed digests of the
# rate-limit subject, never the address, IP, password, token, or request body.
auth_rate_windows=Table('auth_rate_windows',metadata,
    Column('bucket',String(64),primary_key=True),Column('window_start',Integer,primary_key=True),
    Column('count',Integer,nullable=False))


class QuotaExceeded(RuntimeError):
    state='budget_exhausted'
    def __init__(self,message,*,code='quota_exhausted',retry_after=60):
        super().__init__(message);self.code=code;self.retry_after=max(1,int(retry_after))


class LeaseLost(QuotaExceeded):
    state='interrupted'
    def __init__(self):super().__init__('Worker lease expired or was revoked; scan interrupted',code='lease_lost')


class SubmissionConflict(ValueError):pass


@dataclass(frozen=True)
class Plan:
    scans: int
    concurrent: int
    requests: int


@dataclass(frozen=True)
class Limits:
    plans: dict=field(default_factory=lambda:{'free':Plan(10,1,1000),'pro':Plan(500,5,50000)})
    api_per_minute: int=60
    auth_per_minute: int=20
    lease_seconds: int=90
    workers: int=10

    @classmethod
    def from_environment(cls):
        def number(name,default,minimum=1):
            try:value=int(os.getenv(name,str(default)))
            except ValueError:raise ValueError(name+' must be an integer') from None
            if not minimum<=value<=10_000_000:raise ValueError(name+' is outside the allowed range')
            return value
        plans={name:Plan(number('UNINCOGNITO_'+name.upper()+'_SCANS',plan.scans,0),
                         number('UNINCOGNITO_'+name.upper()+'_CONCURRENT',plan.concurrent),
                         number('UNINCOGNITO_'+name.upper()+'_REQUESTS',plan.requests,0))
               for name,plan in cls().plans.items()}
        return cls(plans,number('UNINCOGNITO_API_PER_MINUTE',60),number('UNINCOGNITO_AUTH_PER_MINUTE',20),
                   number('UNINCOGNITO_LEASE_SECONDS',90,15),number('UNINCOGNITO_WORKERS',10))


def digest(value):return hashlib.sha256(value.encode()).hexdigest()


class Quotas:
    def __init__(self,database,directory,*,limits=None,clock=time.time):
        self.database,self.directory,self.clock=database,directory,clock
        self.limits=limits or Limits.from_environment()
        database.migrate(4)

    def store(self,tenant_id):
        from pathlib import Path
        return Store(Path(self.directory)/'tenants'/str(tenant_id),tenant_id=tenant_id,database=self.database)

    def period(self):
        date=datetime.fromtimestamp(self.clock(),timezone.utc)
        next_month=date.replace(year=date.year+1,month=1,day=1,hour=0,minute=0,second=0,microsecond=0) if date.month==12 else date.replace(month=date.month+1,day=1,hour=0,minute=0,second=0,microsecond=0)
        return date.strftime('%Y-%m'),math.ceil(next_month.timestamp()-self.clock())

    def _plan(self,tx):
        enforce_grace(tx,self.clock())
        name=tx.connection.execute(select(tenants.c.plan).where(tenants.c.id==tx.tenant_id)).scalar_one()
        if name not in self.limits.plans:raise ValueError('Tenant has an unsupported plan')
        return name,self.limits.plans[name]

    def _usage(self,tx):
        period,_=self.period()
        row=tx.select('usage_periods',filters={'period':period}).mappings().first()
        if row:return dict(row)
        tx.insert('usage_periods',dict(period=period,scans=0,requests=0))
        return dict(period=period,scans=0,requests=0)

    def usage(self,tenant_id):
        with self.database.scoped(tenant_id) as tx:
            name,plan=self._plan(tx);usage=self._usage(tx)
            states=[row[0] for row in tx.select('scan_jobs',['state'])]
            return dict(period=usage['period'],plan=name,scans_used=usage['scans'],scans_limit=plan.scans,
                requests_used=usage['requests'],requests_limit=plan.requests,concurrency_limit=plan.concurrent,
                running=states.count('running'),queued=states.count('queued'))

    @staticmethod
    def options(values):
        if not isinstance(values,dict) or set(values)-{'budget','anonymize'}:
            raise ValueError('Unsupported scan options')
        budget=values.get('budget',1000);anonymize=values.get('anonymize',True)
        if type(budget) is not int or not 1<=budget<=1000:raise ValueError('Request budget must be between 1 and 1000')
        if type(anonymize) is not bool:raise ValueError('Anonymize must be a boolean')
        return dict(budget=budget,anonymize=anonymize)

    def enqueue(self,tenant_id,operator_id,subject_id,options=None,*,idempotency_key=None):
        if not isinstance(subject_id,str) or not subject_id or len(subject_id)>100:
            raise ValueError('A saved consenting subject is required')
        options=self.options({} if options is None else options)
        if idempotency_key is not None and (not isinstance(idempotency_key,str) or not 8<=len(idempotency_key)<=128):
            raise ValueError('Idempotency-Key must contain between 8 and 128 characters')
        id=digest(idempotency_key) if idempotency_key else secrets.token_hex(16)
        with self.database.scoped(tenant_id) as tx:
            actor=tx.select('operators',filters={'id':operator_id}).mappings().first()
            if not actor or not actor['verified_at']:raise PermissionError('Verified operator required')
            store=self.store(tenant_id);subject=store.authorize(subject_id,'live')
            previous=tx.select('scan_jobs',filters={'id':id}).mappings().first()
            if previous:
                previous_options=json.loads(previous['options']);previous_options.pop('_audit',None)
                if previous['subject_id']!=subject_id or previous_options!=options:
                    raise SubmissionConflict('Idempotency-Key was already used for a different scan')
                return self.public(previous)
            _,plan=self._plan(tx);usage=self._usage(tx);_,retry=self.period()
            if usage['scans']>=plan.scans:
                raise QuotaExceeded('Monthly scan quota exhausted',code='scan_quota_exhausted',retry_after=retry)
            if usage['requests']>=plan.requests:
                raise QuotaExceeded('Monthly provider request quota exhausted',code='request_quota_exhausted',retry_after=retry)
            tx.update('usage_periods',{'scans':usage['scans']+1},{'period':usage['period']})
            stamp=now()
            row=dict(id=id,subject_id=subject_id,operator_id=operator_id,consent_sha256=subject['consent_sha256'],state='queued',options=json.dumps(dict(options,_audit=audit.current_context()),sort_keys=True),
                created_at=stamp,started_at=None,finished_at=None,lease_hash=None,lease_until=None,requests=0,error_code=None)
            tx.insert('scan_jobs',row)
            store.save_run(id,subject_id,dict(run_id=id,subject_id=subject_id,mode='live',state='queued',stage='Waiting for a tenant scan slot',
                created_at=stamp,requests=0,graph={'nodes':[],'edges':[]},evidence=[],coverage_matrix=[],
                consent_sha256=subject['consent_sha256'],warning='Discovery has not started.'))
            self._audit_job(tx,row,'scan_queued')
            return self.public(row)

    @staticmethod
    def public(row):
        return {key:row[key] for key in ('id','subject_id','state','created_at','started_at','finished_at','requests','error_code')}

    def jobs(self,tenant_id,id=None):
        with self.database.scoped(tenant_id) as tx:
            rows=tx.select('scan_jobs',filters={'id':id} if id else {},order_by=['-created_at'],limit=100).mappings().all()
            return (self.public(rows[0]) if rows else None) if id else [self.public(row) for row in rows]

    def _lease(self,tx,id,token):
        row=tx.select('scan_jobs',filters={'id':id,'state':'running'}).mappings().first()
        if (not row or not isinstance(token,str) or not hmac.compare_digest(row['lease_hash'] or '',digest(token))
                or row['lease_until']<=self.clock()):raise LeaseLost()
        try:subject=self.store(tx.tenant_id).authorize(row['subject_id'],'live')
        except PermissionError:raise LeaseLost() from None
        if subject['consent_sha256']!=row['consent_sha256']:raise LeaseLost()
        return row

    def require_lease(self,tenant_id,id,token,*,operator_id=None,subject_id=None):
        with self.database.scoped(tenant_id) as tx:
            row=self._lease(tx,id,token)
            if (operator_id is not None and row['operator_id']!=operator_id) or (subject_id is not None and row['subject_id']!=subject_id):raise LeaseLost()

    @staticmethod
    def _audit_job(tx,row,action,*,state=None):
        with audit.using(json.loads(row['options']).get('_audit')):
            values={'count':row['requests']}
            if state:values['state']=state
            audit.record(tx,row['operator_id'],action,audit.reference('investigation',row['id']),metadata=values)

    def _expire(self,tx):
        rows=tx.select('scan_jobs',filters={'state':'running'},where=scan_jobs.c.lease_until<=self.clock()).mappings().all()
        for row in rows:
            tx.update('scan_jobs',dict(state='interrupted',finished_at=now(),lease_hash=None,lease_until=None,error_code='worker_lease_expired'),{'id':row['id']})
            result=self.store(tx.tenant_id).run(row['id'])
            if result:
                result.update(state='interrupted',warning='Worker lease expired. Saved observations are retained; this scan was not restarted.')
                self.store(tx.tenant_id).save_run(row['id'],row['subject_id'],result)
            self._audit_job(tx,row,'scan_completed',state='interrupted')

    def claim(self,tenant_id):
        with self.database.scoped(tenant_id) as tx:
            self._expire(tx);_,plan=self._plan(tx)
            running=tx.select('scan_jobs',['id'],{'state':'running'}).all()
            if len(running)>=plan.concurrent:return None
            job=tx.select('scan_jobs',filters={'state':'queued'},order_by=['created_at','id'],limit=1).mappings().first()
            if not job:return None
            if self._usage(tx)['requests']>=plan.requests:
                tx.update('scan_jobs',{'error_code':'request_quota_exhausted'},{'id':job['id']})
                return None
            token=secrets.token_urlsafe(32)
            tx.update('scan_jobs',dict(state='running',started_at=now(),lease_hash=digest(token),
                lease_until=self.clock()+self.limits.lease_seconds,error_code=None),{'id':job['id']})
            self._audit_job(tx,job,'scan_started')
            options=json.loads(job['options']);context=options.pop('_audit',{})
            return dict(job,state='running',token=token,options=options,audit=context)

    def heartbeat(self,tenant_id,id,token):
        with self.database.scoped(tenant_id) as tx:
            self._lease(tx,id,token)
            tx.update('scan_jobs',{'lease_until':self.clock()+self.limits.lease_seconds},{'id':id})

    def interrupt(self,tenant_id,id,token):
        with self.database.scoped(tenant_id) as tx:
            row=tx.select('scan_jobs',filters={'id':id,'state':'running'}).mappings().first()
            if not row or not isinstance(token,str) or not hmac.compare_digest(row['lease_hash'] or '',digest(token)):return
            result=self.store(tenant_id).run(id) or {}
            result.update(state='interrupted',warning='Scan authorization or worker lease ended; saved observations are retained.')
            self.store(tenant_id).save_run(id,row['subject_id'],result)
            tx.update('scan_jobs',dict(state='interrupted',finished_at=now(),lease_hash=None,lease_until=None,error_code='interrupted'),{'id':id})
            self._audit_job(tx,row,'scan_completed',state='interrupted')

    def consume_request(self,tenant_id,method,url,*,job_id,job_token):
        with self.database.scoped(tenant_id) as tx:
            row=self._lease(tx,job_id,job_token)
            _,plan=self._plan(tx);usage=self._usage(tx)
            if usage['requests']>=plan.requests:
                raise QuotaExceeded('Monthly provider request quota exhausted',code='request_quota_exhausted',retry_after=self.period()[1])
            tx.update('usage_periods',{'requests':usage['requests']+1},{'period':usage['period']})
            tx.update('scan_jobs',{'requests':row['requests']+1},{'id':job_id})

    def save_snapshot(self,tenant_id,id,token,result):
        with self.database.scoped(tenant_id) as tx:
            row=self._lease(tx,id,token)
            self.store(tenant_id).save_run(id,row['subject_id'],dict(result,run_id=id))

    def finish(self,tenant_id,id,token,result,*,state='finished',error_code=None):
        with self.database.scoped(tenant_id) as tx:
            row=self._lease(tx,id,token)
            self.store(tenant_id).save_run(id,row['subject_id'],dict(result,run_id=id))
            tx.update('scan_jobs',dict(state=state,finished_at=now(),lease_hash=None,lease_until=None,error_code=error_code),{'id':id})
            self._audit_job(tx,row,'scan_completed',state=state)

    def api_request(self,tenant_id):
        window=int(self.clock()//60)*60
        with self.database.scoped(tenant_id) as tx:
            tx.delete('tenant_rate_windows',{},where=tenant_rate_windows.c.window_start<window-600)
            row=tx.select('tenant_rate_windows',filters={'scope':'api','window_start':window}).mappings().first()
            count=row['count'] if row else 0
            if count>=self.limits.api_per_minute:
                raise QuotaExceeded('Tenant API rate limit exceeded',code='api_rate_limited',retry_after=window+60-self.clock())
            tx.upsert('tenant_rate_windows',dict(scope='api',window_start=window,count=count+1))

    def auth_request(self,secret,ip,email=None):
        window=int(self.clock()//60)*60
        identities=['ip:'+str(ip)]
        if isinstance(email,str) and len(email)<=254:identities.append('email:'+email.strip().casefold())
        with self.database.engine.begin() as connection:
            connection.execute(auth_rate_windows.delete().where(auth_rate_windows.c.window_start<window-600))
            for identity in identities:
                bucket=hmac.new(secret,identity.encode(),hashlib.sha256).hexdigest()
                statement=self.database.insert(auth_rate_windows).values(bucket=bucket,window_start=window,count=1)
                statement=statement.on_conflict_do_update(index_elements=['bucket','window_start'],
                    set_={'count':auth_rate_windows.c.count+1},where=auth_rate_windows.c.count<self.limits.auth_per_minute).returning(auth_rate_windows.c.count)
                if connection.execute(statement).scalar() is None:
                    raise QuotaExceeded('Authentication rate limit exceeded',code='auth_rate_limited',retry_after=window+60-self.clock())

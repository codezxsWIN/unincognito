"""Explicit platform-role control plane; content remains behind tenant repositories."""
from datetime import datetime,timezone
import json
import time

from sqlalchemy import select

from . import audit
from .auth import AuthenticationError
from .model import now
from .quota import Quotas,scan_jobs
from .tenant_db import TenantTransaction,tenants,tenant_id as valid_tenant_id


def administrator(database,connection,principal,*,platform=False,clock=time.time):
    status=connection.execute(select(tenants.c.status).where(tenants.c.id==principal.tenant_id)).scalar()
    actor=TenantTransaction(database,connection,principal.tenant_id)
    operator=actor.select('operators',filters={'id':principal.operator_id}).mappings().first()
    session=actor.select('auth_sessions',filters={'id':principal.session_hash,'operator_id':principal.operator_id}).mappings().first()
    if status!='active' or not operator or not operator['verified_at'] or not session or session['expires_epoch']<=clock():
        raise AuthenticationError('Sign in to continue')
    if operator['role'] not in ({'platform_admin'} if platform else {'tenant_admin','platform_admin'}):
        raise PermissionError('Administrator access required')
    return actor,operator


def lock_tenants(connection,*ids):
    # Consistent ordering prevents two platform administrators deadlocking when
    # managing one another's tenants.
    connection.execute(select(tenants.c.id).where(tenants.c.id.in_(sorted(set(ids)))).order_by(tenants.c.id).with_for_update()).all()


def interrupt_jobs(tx):
    for job in tx.select('scan_jobs',where=scan_jobs.c.state.in_(['queued','running'])).mappings().all():
        stamp=now()
        tx.update('scan_jobs',dict(state='interrupted',finished_at=stamp,lease_hash=None,lease_until=None,error_code='tenant_unavailable'),{'id':job['id']})
        row=tx.select('investigations',filters={'id':job['id']}).mappings().first()
        if row:
            result=json.loads(row['result']);result.update(state='interrupted',warning='Workspace access ended; saved observations are retained until erasure.')
            tx.update('investigations',{'result':json.dumps(result)},{'id':job['id']});tx.save_projection(job['id'],result)
        Quotas._audit_job(tx,job,'scan_completed',state='interrupted')


class PlatformAdmin:
    def __init__(self,database,*,clock=time.time,usage_clock=None):self.database,self.clock,self.usage_clock=database,clock,usage_clock or clock

    def list(self,principal,*,after=0,limit=100):
        if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid tenant page')
        period=datetime.fromtimestamp(self.usage_clock(),timezone.utc).strftime('%Y-%m')
        with self.database.engine.begin() as connection:
            lock_tenants(connection,principal.tenant_id);administrator(self.database,connection,principal,platform=True,clock=self.clock)
            rows=connection.execute(select(tenants).where(tenants.c.id>after).order_by(tenants.c.id).limit(limit+1)).mappings().all()
            output=[]
            for row in rows[:limit]:
                scope=TenantTransaction(self.database,connection,row['id'])
                usage=scope.select('usage_periods',filters={'period':period}).mappings().first()
                output.append(dict(id=row['id'],name=row['name'],plan=row['plan'],status=row['status'],created_at=row['created_at'],
                    scans_used=usage['scans'] if usage else 0,requests_used=usage['requests'] if usage else 0))
            return dict(tenants=output,next_after=rows[limit-1]['id'] if len(rows)>limit else None)

    def set_status(self,principal,target,status):
        target=valid_tenant_id(target)
        if principal.role!='platform_admin':raise PermissionError('Administrator access required')
        if not isinstance(status,str) or status not in {'active','suspended'}:raise ValueError('Status must be active or suspended')
        with self.database.engine.begin() as connection:
            lock_tenants(connection,principal.tenant_id,target)
            actor,_=administrator(self.database,connection,principal,platform=True,clock=self.clock)
            previous=connection.execute(select(tenants.c.status).where(tenants.c.id==target)).scalar()
            if previous is None:return None
            if previous=='deleted':raise ValueError('Tenant erasure is pending; ordinary resume cannot restore it')
            if previous!=status:
                if status=='suspended':
                    scope=TenantTransaction(self.database,connection,target);interrupt_jobs(scope);scope.delete('auth_sessions',{})
                connection.execute(tenants.update().where(tenants.c.id==target).values(status=status))
                audit.record(actor,principal.operator_id,'tenant_suspended' if status=='suspended' else 'tenant_resumed',
                    audit.reference('tenant',target),metadata={'state':status})
            return dict(tenant_id=target,status=status)

    def all_audit(self,principal,*,limit=100,before=None):
        if type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid audit limit')
        cursor=None
        if before:
            try:
                stamp,event_id,tenant=before.split('|');datetime.fromisoformat(stamp);tenant=int(tenant)
                if len(stamp)>40 or len(event_id)!=32 or tenant<1:raise ValueError()
                cursor=(stamp,event_id,tenant)
            except (ValueError,TypeError):raise ValueError('Invalid audit cursor') from None
        with self.database.engine.begin() as connection:
            lock_tenants(connection,principal.tenant_id);administrator(self.database,connection,principal,platform=True,clock=self.clock)
            ids=connection.execute(select(tenants.c.id)).scalars().all();rows=[]
            for id in ids:
                tx=TenantTransaction(self.database,connection,id);condition=None
                if cursor:
                    c=audit.audit_events.c
                    condition=(c.created_at<cursor[0])|((c.created_at==cursor[0])&(c.id<cursor[1]))
                    if id<cursor[2]:condition=condition|((c.created_at==cursor[0])&(c.id==cursor[1]))
                rows.extend(dict(row,metadata=json.loads(row['metadata'])) for row in tx.select('audit_events',order_by=['-created_at','-id'],limit=limit+1,where=condition).mappings())
            rows.sort(key=lambda row:(row['created_at'],row['id'],row['tenant_id']),reverse=True)
            last=rows[limit-1] if len(rows)>limit else None
            return dict(events=rows[:limit],next_cursor='|'.join([last['created_at'],last['id'],str(last['tenant_id'])]) if last else None)

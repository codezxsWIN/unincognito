"""Transaction-bound audit rows containing references rather than secret values."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import hmac
import json
import re
import uuid
from sqlalchemy import Column,String,Text
from .model import now
from .tenant_db import owned_table

audit_events=owned_table('audit_events',Column('id',String(64),primary_key=True),
    Column('operator_id',String(64),nullable=False),Column('action',String(40),nullable=False),
    Column('target_ref',Text,nullable=False),Column('ip',Text),Column('user_agent',Text),
    Column('created_at',Text,nullable=False),Column('metadata',Text,nullable=False))


ACTIONS={'scan_queued','scan_started','scan_completed','export_downloaded','key_read','key_rotated',
         'login','logout','password_reset','consent_recorded','consent_revoked','tenant_deleted',
         'billing_updated','checkout_started','portal_opened','operator_created',
         'tenant_suspended','tenant_resumed','tenant_deletion_requested'}
AGENTS={'Firefox','Edge','Chrome','Safari','Other'}
_context=ContextVar('audit_request_context',default=None)


def reference(kind,value):
    if kind not in {'operator','investigation','tenant','subject'}:raise ValueError('Unsupported audit reference')
    return kind+':'+hashlib.sha256(str(value).encode()).hexdigest()


def request_context(secret,ip,user_agent):
    # Never trust forwarded IP headers or persist the raw user-agent string.
    agent='Other';value=str(user_agent or '')
    for marker,family in [('Firefox/','Firefox'),('Edg/','Edge'),('Chrome/','Chrome'),('Safari/','Safari')]:
        if marker in value:agent=family;break
    return dict(ip=hmac.new(secret,('audit-ip:'+str(ip)).encode(),hashlib.sha256).hexdigest(),user_agent=agent)


def _validate_context(values):
    if not isinstance(values,dict) or set(values)-{'ip','user_agent'}:
        raise ValueError('Invalid audit context')
    if values.get('ip') is not None and (not isinstance(values['ip'],str) or not re.fullmatch('[a-f0-9]{64}',values['ip'])):
        raise ValueError('Audit IP must be a keyed digest')
    if values.get('user_agent') is not None and (not isinstance(values['user_agent'],str) or values['user_agent'] not in AGENTS):
        raise ValueError('Audit user agent must be a browser family')
    return dict(values)


def current_context():return dict(_context.get() or {})


@contextmanager
def using(values):
    token=_context.set(_validate_context(values or {}))
    try:yield
    finally:_context.reset(token)


def record(transaction,operator_id,action,target_ref,*,metadata=None,ip=None,user_agent=None):
    if not isinstance(operator_id,str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}',operator_id):
        raise ValueError('Audit operator must be an opaque reference')
    if operator_id not in {'maintenance','billing','erasure'} and not transaction.select('operators',['id'],{'id':operator_id}).first():
        raise PermissionError('Audit operator does not belong to this tenant')
    if action not in ACTIONS:raise ValueError('Unsupported audit action')
    if not isinstance(target_ref,str) or not re.fullmatch(r'(?:provider:(?:tavily|hibp)|(?:operator|investigation|tenant|subject):[a-f0-9]{64})',target_ref):
        raise ValueError('Audit target must be an opaque reference')
    allowed={'provider','rotation','purpose','count','export_format','plan','state'}
    values=dict(metadata or {})
    enums={'provider':{'tavily','hibp'},'rotation':{'provider_key','removed','master_rewrap'},
           'purpose':{'scan','preflight'},'export_format':{'json','csv'},'plan':{'free','pro'},
           'state':{'queued','finished','error','interrupted','partial','budget_exhausted','insufficient_evidence','no_accounts_found',
                    'active','trialing','past_due','unpaid','canceled','incomplete','incomplete_expired','paused','grace_expired','suspended'}}
    if (set(values)-allowed or any(type(value) not in (str,int,bool,type(None)) for value in values.values())
            or any(key!='count' and value not in enums[key] for key,value in values.items())
            or ('count' in values and (type(values['count']) is not int or not 0<=values['count']<=10**12))):
        raise ValueError('Audit metadata must contain approved scalar references')
    context=current_context()
    if ip is not None:context['ip']=ip
    if user_agent is not None:context['user_agent']=user_agent
    context=_validate_context(context)
    transaction.insert('audit_events',dict(id=uuid.uuid4().hex,operator_id=operator_id,action=action,
        target_ref=target_ref,ip=context.get('ip'),user_agent=context.get('user_agent'),created_at=now(),metadata=json.dumps(values,sort_keys=True)))


def events(database,tenant_id,operator_id,*,limit=100,before=None):
    if type(limit) is not int or not 1<=limit<=500:raise ValueError('Audit limit must be between 1 and 500')
    with database.scoped(tenant_id) as tx:
        actor=tx.select('operators',filters={'id':operator_id}).mappings().first()
        if not actor or not actor['verified_at'] or actor['role'] not in {'tenant_admin','platform_admin'}:
            raise PermissionError('Administrator access required')
        condition=None
        if before:
            previous=tx.select('audit_events',filters={'id':before}).mappings().first()
            if not previous:raise ValueError('Unknown audit cursor')
            condition=(audit_events.c.created_at<previous['created_at'])|((audit_events.c.created_at==previous['created_at'])&(audit_events.c.id<previous['id']))
        rows=tx.select('audit_events',order_by=['-created_at','-id'],limit=limit+1,where=condition).mappings().all()
        return dict(events=[dict(row,metadata=json.loads(row['metadata'])) for row in rows[:limit]],
                    next_cursor=rows[limit-1]['id'] if len(rows)>limit else None)

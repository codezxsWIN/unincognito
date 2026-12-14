"""Opt-in, verified-mailbox account-status probes. One eligible site, not twenty."""
from __future__ import annotations
import asyncio
from contextlib import closing
import json
import sqlite3
import time
from .model import now
from .net import Transport,Response

MOZILLA_ENDPOINT='https://api.accounts.firefox.com/v1/account/status'
MOZILLA_DOCS='https://mozilla.github.io/ecosystem-platform/api'
SUPPORTED_SITES=('mozilla',)
# Code-owned exclusions, not editable probe URLs. These services document
# identifier/account blocking and have no approved adapter in this build.
EXCLUDED_SITES={
    'microsoft':'https://learn.microsoft.com/en-us/entra/identity/authentication/howto-password-smart-lockout',
    'auth0':'https://auth0.com/docs/secure/attack-protection/brute-force-protection',
}


def validate_oracle_options(enabled,sites,acknowledged):
    if type(enabled) is not bool or type(acknowledged) is not bool:raise ValueError('Oracle flags must be booleans')
    if not isinstance(sites,(list,tuple)) or len(sites)>20 or any(not isinstance(site,str) for site in sites):
        raise ValueError('Supply a list of at most twenty oracle site IDs')
    sites=tuple(dict.fromkeys(sites))
    if not enabled:
        if sites or acknowledged:raise ValueError('Per-site oracle options require --oracle-enabled')
        return ()
    if acknowledged is not True:raise PermissionError('Acknowledge the oracle warning before sending your verified email to a selected provider')
    if not sites:raise ValueError('Opt into at least one supported oracle site')
    for site in sites:
        if site in EXCLUDED_SITES:raise PermissionError('Oracle site excluded by lockout policy: '+site+'; '+EXCLUDED_SITES[site])
        if site not in SUPPORTED_SITES:raise ValueError('Unsupported oracle site: '+site+'; only mozilla is implemented (1/20 target sites)')
    return sites


class OracleCooldown(Exception):
    pass


class OracleTransport(Transport):
    """Fixed endpoint, one attempt, 5s deadline, process-shared 1/s reservation."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,request_timeout=5,max_attempts=1,follow_redirects=False,**kwargs)

    def reserve(self):
        # BEGIN IMMEDIATE makes the check/reservation atomic across CLI processes.
        with closing(sqlite3.connect(self.cache/'oracle-rate.sqlite3',timeout=.1)) as db:
            db.execute('CREATE TABLE IF NOT EXISTS quota(host TEXT PRIMARY KEY, next_epoch REAL NOT NULL)')
            db.commit();db.execute('BEGIN IMMEDIATE')
            timestamp=time.time();row=db.execute('SELECT next_epoch FROM quota WHERE host=?',('api.accounts.firefox.com',)).fetchone()
            if row and row[0]>timestamp:return False
            db.execute('INSERT INTO quota VALUES (?,?) ON CONFLICT(host) DO UPDATE SET next_epoch=excluded.next_epoch',
                       ('api.accounts.firefox.com',timestamp+1))
            db.commit();return True

    async def _request(self,method,url,headers,body,timeout):
        try:self.authorize()
        except PermissionError:
            self.used=max(0,self.used-1);raise
        if method!='POST' or url!=MOZILLA_ENDPOINT:
            self.used=max(0,self.used-1)
            raise PermissionError('Oracle request outside the fixed read-only account-status endpoint')
        try:reserved=self.reserve()
        except sqlite3.Error:
            self.used=max(0,self.used-1);raise
        if not reserved:
            self.used=max(0,self.used-1)
            raise OracleCooldown('One request per second limit; no network request sent')
        try:return await super()._request(method,url,headers,body,5)
        except asyncio.CancelledError:
            self.http_attempts.append(dict(email_channel='oracle',method=method,url=url,status=0,fetched_at=now(),error='DeadlineExceeded'))
            raise

    def put(self,response):
        self.authorize()
        # Retain only the existence boolean, never auth hints, session material,
        # cookies, unrelated fields or the request's plaintext email body.
        if response.state=='ok':
            try:data=json.loads(response.body)
            except (ValueError,TypeError):data=None
            if not isinstance(data,dict) or type(data.get('exists')) is not bool:
                response.state,response.note='malformed','Account-status response lacks a boolean exists field'
                response.body=''
            else:response.body=json.dumps({'exists':data['exists']},sort_keys=True)
        else:response.body=''
        response.headers={key:value for key,value in response.headers.items() if key in ('content-type','retry-after')}
        response.request_body='';response.projection_type='oracle-existence'
        super().put(response)


async def mozilla_status(parent):
    parent.verifier.authorize(parent.subject_id,parent.address)
    net=OracleTransport(parent.net.cache/'oracle',parent.net.mode,max(0,parent.net.budget-parent.net.used),authorize=parent.net.authorize)
    net.started=parent.net.started
    token=net.request_context.set({'email_channel':'oracle','oracle_site':'mozilla'})
    try:
        try:
            async with asyncio.timeout(5):
                async with net:
                    response=await net.async_post_json(MOZILLA_ENDPOINT,{'email':parent.address})
        except OracleCooldown as exc:response=net.log(Response(MOZILLA_ENDPOINT,0,'',{},now(),'rate_limited',str(exc)))
        except TimeoutError:response=net.log(Response(MOZILLA_ENDPOINT,0,'',{},now(),'unavailable','Five-second oracle deadline exceeded; existence unknown'))
        except sqlite3.Error:response=net.log(Response(MOZILLA_ENDPOINT,0,'',{},now(),'unavailable','Oracle rate-limit storage unavailable; existence unknown'))
    finally:
        net.request_context.reset(token)
        parent.net.used+=net.used;parent.net.events.extend(net.events);parent.net.http_attempts.extend(net.http_attempts)
    exists=None
    if response.state=='ok':
        data=response.json()
        if response.projection_type=='oracle-existence' and isinstance(data,dict) and type(data.get('exists')) is bool:exists=data['exists']
        else:response.state,response.note='malformed','Saved account-status response is not a valid existence projection'
    rows=[]
    if response.status:
        quotation=json.dumps({'exists':exists}) if exists is not None else json.dumps({'http_status':response.status,'state':response.state})
        rows.append(dict(site='Mozilla account',evidence_class='login surface',exists=exists,source_url=MOZILLA_ENDPOINT,
            timestamp=response.fetched_at,body_hash=response.body_hash,quote=quotation,
            interpretation='Provider-reported existence at observation time; this does not prove who registered or controls an account.' if exists is not None else 'Access/error response; account existence remains unknown.',
            confidence='Direct account-status response; not an identity probability' if exists is not None else 'Inconclusive'))
    result=parent.outcome('oracle',response,rows,state=response.state if response.state!='absent' else 'unknown',
        note='Mozilla only (1/20 target sites); fixed status endpoint, no login/password/reset requests. '+response.note)
    result.update(site='mozilla',implemented_sites=1,target_sites=20,docs_url=MOZILLA_DOCS)
    return result

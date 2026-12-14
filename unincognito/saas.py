"""Authenticated SaaS HTTP entry point; the legacy CLI server is local-only."""
from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from email.message import EmailMessage
import html
import hmac
import json
import os
from pathlib import Path
import secrets
import smtplib
import ssl
import time
import hashlib
import logging
from urllib.parse import parse_qs,quote,urlsplit

from fastapi import FastAPI,Request
from fastapi.responses import HTMLResponse,JSONResponse,RedirectResponse,Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .auth import AuthService,AuthenticationError,CSRFError
from .email_verification import DeliveryError,SmtpSettings
from .store import Store
from .tenant_db import Database,schema_migrations
from .tenant_keys import KeyVault,KeyUnavailable,TenantEngines,master_key as decode_master
from .quota import Quotas,QuotaExceeded,SubmissionConflict
from .scan_jobs import ScanWorkers
from . import audit
from .billing import Billing,BillingUnavailable,InvalidWebhook
from .tenant_admin import PlatformAdmin
from .tenant_erasure import TenantErasure,ErasurePending,ErasureMaintenance

COOKIE='__Host-unincognito'
FORM_COOKIE='__Host-unincognito-form'
PUBLIC={'/','/health','/login','/signup','/forgot-password','/reset-password','/verify-email','/resend-verification','/auth/csrf','/webhooks/stripe'}
PUBLIC.update({'/assets/saas.css','/assets/saas.js','/assets/tenant-graph.js','/favicon.ico'})
PUBLIC.add('/account-deleted')
PUBLIC.add('/ready')
STATIC=Path(__file__).parent/'static'


class AuthMailer:
    def __init__(self,origin,dev=False):self.origin,self.dev=origin,dev

    def __call__(self,email,kind,token):
        path='verify-email' if kind=='verify' else 'reset-password'
        link=self.origin+'/'+path+'?token='+quote(token,safe='')
        if self.dev:
            # Explicit development-only fallback required by the product spec.
            print('DEV_AUTH_LINK '+kind+' '+link,flush=True)
            return
        settings=SmtpSettings.from_environment()
        message=EmailMessage();message['From']=settings.sender;message['To']=email
        message['Subject']='Verify your unincognito email' if kind=='verify' else 'Reset your unincognito password'
        message.set_content('Open this link to continue. It expires in one hour.\n\n'+link+
                            '\n\nIf you did not request this, ignore this message.\n')
        context=ssl.create_default_context()
        try:
            client=(smtplib.SMTP_SSL(settings.host,settings.port,timeout=15,context=context)
                    if settings.tls=='ssl' else smtplib.SMTP(settings.host,settings.port,timeout=15))
            with client:
                client.ehlo()
                if settings.tls=='starttls':client.starttls(context=context);client.ehlo()
                if settings.username:client.login(settings.username,settings.password)
                if client.send_message(message):raise DeliveryError('Authentication email delivery failed')
        except (smtplib.SMTPException,OSError,ValueError):
            raise DeliveryError('Authentication email delivery failed') from None


def page(title,body):
    return HTMLResponse('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>'+html.escape(title)+' · unincognito</title><link rel="stylesheet" href="/assets/saas.css"><body><main><a href="/">unincognito</a><h1>'+
        html.escape(title)+'</h1>'+body+'<nav class="auth-links"><a href="/login">Sign in</a><a href="/signup">Create an account</a><a href="/forgot-password">Reset password</a></nav></main></body></html>')


async def data(request):
    if hasattr(request.state,'form_data'):return request.state.form_data
    body=bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>16384:raise ValueError('Request body exceeds the allowed size')
    if request.headers.get('content-type','').startswith('application/json'):
        result=json.loads(body)
        if not isinstance(result,dict):raise ValueError('Expected an object')
    else:result={key:values[0] for key,values in parse_qs(body.decode(),keep_blank_values=True).items()}
    request.state.form_data=result
    return result


def create_app(database,signing_key,*,directory='data/saas',origin='https://localhost',dev_auth_links=False,deliver=None,master_key=None,limits=None,quota_clock=None,enable_workers=True,billing_settings=None,stripe_client=None):
    if dev_auth_links and os.getenv('APP_ENV','development').casefold() not in ('development','test'):
        raise ValueError('Development authentication links are disabled in production')
    parsed=urlsplit(origin)
    if (parsed.scheme!='https' or not parsed.netloc or parsed.username or parsed.password
            or parsed.path not in ('','/') or parsed.query or parsed.fragment):
        raise ValueError('APP_ORIGIN must be an HTTPS origin')
    origin=origin.rstrip('/')
    @asynccontextmanager
    async def lifespan(app):
        workers=app.state.workers
        if enable_workers and workers:workers.start()
        if enable_workers:app.state.erasure_maintenance.start()
        try:yield
        finally:
            if workers:await run_in_threadpool(workers.stop)
            await run_in_threadpool(app.state.erasure_maintenance.stop)
            await run_in_threadpool(app.state.billing.close)
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    auth=AuthService(database,signing_key,deliver=deliver or AuthMailer(origin,dev_auth_links))
    app.state.auth=auth;app.state.database=database
    if master_key is None and os.getenv('MASTER_ENCRYPTION_KEY'):
        master_key=decode_master(os.environ['MASTER_ENCRYPTION_KEY'])
    if master_key is None and os.getenv('APP_ENV','development').casefold() not in ('development','test'):
        raise ValueError('Set MASTER_ENCRYPTION_KEY before starting the SaaS application')
    vault=KeyVault(database,master_key) if master_key is not None else None
    app.state.vault=vault
    quotas=Quotas(database,directory,limits=limits,clock=quota_clock or time.time)
    app.state.quotas=quotas
    app.state.engines=TenantEngines(database,vault,directory,quotas=quotas) if vault else None
    app.state.workers=ScanWorkers(quotas,app.state.engines) if vault else None
    billing=Billing(database,origin,settings=billing_settings,clock=quota_clock or time.time,client=stripe_client)
    app.state.billing=billing
    platform=PlatformAdmin(database,clock=auth.clock,usage_clock=quotas.clock)
    erasure=TenantErasure(database,directory,billing,signing_key,clock=quotas.clock,auth_clock=auth.clock)
    app.state.platform=platform;app.state.erasure=erasure
    app.state.erasure_maintenance=ErasureMaintenance(erasure)

    def store(principal):
        return Store(Path(directory)/'tenants'/str(principal.tenant_id),
                     tenant_id=principal.tenant_id,database=database)

    @app.middleware('http')
    async def access(request,call_next):
        try:
            if request.method not in ('GET','HEAD','OPTIONS'):
                supplied=request.headers.get('origin')
                if supplied and supplied!=origin:
                    return JSONResponse({'detail':'Origin is not allowed'},403)
                if request.url.path in PUBLIC and request.url.path not in ('/','/health','/auth/csrf','/webhooks/stripe') and not request.url.path.startswith('/assets/'):
                    values=await data(request)
                    await run_in_threadpool(quotas.auth_request,signing_key,request.client.host if request.client else '',values.get('email'))
            if request.url.path not in PUBLIC:
                if request.url.path.startswith('/api/'):
                    header=request.headers.get('authorization','')
                    if not header.startswith('Bearer '):raise AuthenticationError('Sign in to continue')
                    token=header[7:]
                else:token=request.cookies.get(COOKIE)
                request.state.principal=await run_in_threadpool(auth.authenticate,token)
                request.state.session_token=token
                if request.url.path.startswith('/api/'):
                    await run_in_threadpool(quotas.api_request,request.state.principal.tenant_id)
                if request.method not in ('GET','HEAD','OPTIONS') and not request.url.path.startswith('/api/'):
                    values=await data(request)
                    candidate=request.headers.get('x-csrf-token') or values.get('csrf','')
                    if not isinstance(candidate,str) or not hmac.compare_digest(candidate,auth.csrf(token)):
                        return JSONResponse({'detail':'Invalid CSRF token'},403)
            response=await call_next(request)
        except AuthenticationError:
            response=(JSONResponse({'detail':'Sign in to continue'},401)
                      if request.url.path.startswith('/api/') else RedirectResponse('/login',303))
        except QuotaExceeded as exc:
            response=JSONResponse({'detail':str(exc),'code':exc.code},429,headers={'Retry-After':str(exc.retry_after)})
        except ValueError as exc:response=JSONResponse({'detail':str(exc)},400)
        response.headers['Cache-Control']='no-store'
        # no-referrer makes native browser POST forms send Origin:null.
        # strict-origin retains origin checks without disclosing paths or tokens.
        response.headers['Referrer-Policy']='strict-origin'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Content-Security-Policy']="default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        return response

    @app.middleware('http')
    async def audit_context(request,call_next):
        context=audit.request_context(signing_key,request.client.host if request.client else '',request.headers.get('user-agent'))
        started=time.monotonic();status=500
        try:
            with audit.using(context):response=await call_next(request)
            status=response.status_code;return response
        finally:
            route=request.scope.get('route')
            logging.getLogger('unincognito.http').info({'event':'http_request','method':request.method if request.method in {'GET','POST','PUT','DELETE','HEAD','PATCH','OPTIONS'} else 'OTHER',
                'route':getattr(route,'path','unmatched'),'status':status,'duration_ms':round((time.monotonic()-started)*1000)})

    def action_error(request,message,status,title):
        if request.url.path.startswith('/api/') or request.headers.get('content-type','').startswith('application/json'):
            return JSONResponse({'detail':message},status)
        response=page(title,'<p role="alert" class="notice error">'+html.escape(message)+'</p>');response.status_code=status;return response

    @app.exception_handler(AuthenticationError)
    async def auth_error(request,exc):return action_error(request,str(exc),401,'Sign-in needs attention')

    @app.exception_handler(CSRFError)
    async def csrf_error(request,exc):return action_error(request,'This form expired. Reload it and try again.',403,'Reload the form')

    @app.exception_handler(ValueError)
    async def invalid(request,exc):return action_error(request,str(exc),400,'Check your details')

    @app.exception_handler(PermissionError)
    async def denied(request,exc):return action_error(request,'Action is not allowed',403,'Access is not available')

    @app.exception_handler(KeyUnavailable)
    async def key_error(request,exc):return JSONResponse({'detail':str(exc)},503)

    @app.exception_handler(QuotaExceeded)
    async def quota_error(request,exc):
        return JSONResponse({'detail':str(exc),'code':exc.code},429,headers={'Retry-After':str(exc.retry_after)})

    @app.exception_handler(SubmissionConflict)
    async def submission_conflict(request,exc):return JSONResponse({'detail':str(exc)},409)

    @app.exception_handler(BillingUnavailable)
    async def billing_error(request,exc):return JSONResponse({'detail':str(exc)},503)

    @app.exception_handler(InvalidWebhook)
    async def webhook_error(request,exc):return JSONResponse({'detail':str(exc)},400)

    @app.exception_handler(ErasurePending)
    async def erasure_pending(request,exc):
        response=JSONResponse({'detail':str(exc),**exc.receipt},503)
        if request.url.path in {'/api/settings/account','/settings/account'}:clear_session(response)
        return response

    @app.exception_handler(SQLAlchemyError)
    async def database_unavailable(request,exc):
        logging.getLogger(__name__).error('database_unavailable',exc_info=exc)
        return JSONResponse({'detail':'Database temporarily unavailable'},503)

    def clear_session(response):
        for name in (COOKIE,FORM_COOKIE):response.delete_cookie(name,secure=True,httponly=True,samesite='lax',path='/')

    def keys():
        if vault is None:raise KeyUnavailable('Server key encryption is not configured')
        return vault

    async def public_values(request):
        values=await data(request)
        auth.check_form_token(request.cookies.get(FORM_COOKIE),values.get('csrf'))
        return values

    def form_csrf(request):
        candidate=request.cookies.get(FORM_COOKIE)
        try:auth.unsign('form',candidate)
        except AuthenticationError:candidate=auth.form_token()
        return candidate

    def form_response(request,title,fields,token=None):
        csrf=form_csrf(request)
        fields_html=''.join('<label>'+html.escape(label)+'<input required name="'+name+'" type="'+kind+'" autocomplete="'+autocomplete+'"></label>'
                            for name,label,kind,autocomplete in fields)
        body='<form method="post"><input type="hidden" name="csrf" value="'+csrf+'">'+fields_html
        if token:body+='<input type="hidden" name="token" value="'+html.escape(token,quote=True)+'">'
        body+='<button type="submit">Continue</button></form>'
        response=page(title,body)
        response.set_cookie(FORM_COOKIE,csrf,secure=True,httponly=True,samesite='lax',max_age=1800,path='/')
        return response

    @app.get('/')
    def landing():return HTMLResponse((STATIC/'landing.html').read_text(encoding='utf-8'))

    @app.get('/assets/saas.css')
    def stylesheet():return Response((STATIC/'saas.css').read_bytes(),media_type='text/css')

    @app.get('/assets/saas.js')
    def workspace_script():return Response((STATIC/'saas.js').read_bytes(),media_type='application/javascript')

    @app.get('/assets/tenant-graph.js')
    def graph_script():return Response((STATIC/'tenant-graph.js').read_bytes(),media_type='application/javascript')

    @app.get('/favicon.ico')
    def favicon():return Response(status_code=204)

    @app.get('/health')
    def health():return {'state':'ok'}

    @app.get('/ready')
    def ready():
        try:
            with database.engine.connect() as connection:available=connection.execute(select(schema_migrations.c.version).limit(1)).first() is not None
        except SQLAlchemyError:available=False
        try:SmtpSettings.from_environment();mail=True
        except ValueError:mail=False
        workers=app.state.workers;maintenance=app.state.erasure_maintenance
        checks={'database':available,'key_vault_configured':vault is not None,'auth_delivery_configured':bool(deliver or dev_auth_links or mail),
            'scan_workers':not enable_workers or bool(workers and workers.thread and workers.thread.is_alive() and not workers.last_error),
            'erasure_maintenance':not enable_workers or bool(maintenance.thread and maintenance.thread.is_alive() and not (maintenance.last_result or {}).get('errors'))}
        return JSONResponse({'state':'ready' if all(checks.values()) else 'not_ready','checks':checks},200 if all(checks.values()) else 503)

    @app.get('/auth/csrf')
    def csrf(request:Request):
        token=form_csrf(request);response=JSONResponse({'csrf':token})
        response.set_cookie(FORM_COOKIE,token,secure=True,httponly=True,samesite='lax',max_age=1800,path='/')
        return response

    @app.get('/signup')
    def signup_form(request:Request):return form_response(request,'Create an account',[
        ('name','Organization','text','organization'),('email','Email','email','email'),('password','Password','password','new-password')])

    @app.post('/signup')
    async def signup(request:Request):
        values=await public_values(request)
        await run_in_threadpool(auth.signup,values.get('name'),values.get('email'),values.get('password'))
        message='If an account can be created, check the verification link sent to your email.'
        if request.headers.get('content-type','').startswith('application/json'):return JSONResponse({'message':message},202)
        return page('Check your email','<p>'+message+'</p><a href="/resend-verification">Resend verification</a>')

    @app.get('/verify-email')
    def verify_form(request:Request,token:str=''):return form_response(request,'Verify your email',[],token)

    @app.post('/verify-email')
    async def verify(request:Request):
        values=await public_values(request);await run_in_threadpool(auth.verify,values.get('token'))
        return RedirectResponse('/login',303)

    @app.get('/resend-verification')
    def resend_form(request:Request):return form_response(request,'Resend verification',[('email','Email','email','email')])

    @app.post('/resend-verification')
    async def resend(request:Request):
        values=await public_values(request)
        await run_in_threadpool(auth.resend_verification,values.get('email'))
        return JSONResponse({'message':'If an unverified account exists, a new verification link has been sent.'},202)

    @app.get('/login')
    def login_form(request:Request):return form_response(request,'Sign in',[
        ('email','Email','email','email'),('password','Password','password','current-password')])

    @app.post('/login')
    async def login(request:Request):
        values=await public_values(request)
        token=await run_in_threadpool(auth.login,values.get('email'),values.get('password'))
        principal=await run_in_threadpool(auth.authenticate,token)
        response=(JSONResponse({'access_token':token,'token_type':'bearer','csrf':auth.csrf(token),
                                'tenant_id':principal.tenant_id})
                  if request.headers.get('content-type','').startswith('application/json')
                  else RedirectResponse('/app',303))
        response.set_cookie(COOKIE,token,secure=True,httponly=True,samesite='lax',max_age=auth.SESSION_SECONDS,path='/')
        response.delete_cookie(FORM_COOKIE,secure=True,httponly=True,samesite='lax',path='/')
        return response

    @app.get('/forgot-password')
    def forgot_form(request:Request):return form_response(request,'Reset your password',[('email','Email','email','email')])

    @app.post('/forgot-password')
    async def forgot(request:Request):
        values=await public_values(request);await run_in_threadpool(auth.request_reset,values.get('email'))
        return JSONResponse({'message':'If an account exists, a reset link has been sent.'},202)

    @app.get('/reset-password')
    def reset_form(request:Request,token:str=''):return form_response(request,'Choose a new password',[
        ('password','New password','password','new-password')],token)

    @app.post('/reset-password')
    async def reset(request:Request):
        values=await public_values(request);await run_in_threadpool(auth.reset,values.get('token'),values.get('password'))
        response=RedirectResponse('/login',303)
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite='lax',path='/')
        return response

    @app.post('/logout')
    def logout(request:Request):
        auth.logout(request.state.principal);response=RedirectResponse('/login',303)
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite='lax',path='/')
        return response

    @app.get('/auth/session')
    def browser_session(request:Request):return {'csrf':auth.csrf(request.state.session_token)}

    @app.post('/auth/token')
    def browser_token(request:Request):
        # Existing cookie session + CSRF required by middleware. Kept in JS memory only.
        return {'access_token':request.state.session_token,'token_type':'bearer'}

    @app.get('/app')
    def dashboard(request:Request):
        return HTMLResponse((STATIC/'saas.html').read_text(encoding='utf-8'))

    @app.get('/settings/keys')
    def key_settings(request:Request):
        principal=request.state.principal
        rows=keys().status(principal.tenant_id,principal.operator_id)
        body='<p>Save a Tavily key for web search. HIBP is optional. Stored values are encrypted; only the last four characters are shown.</p>'
        for row in rows:
            provider=row['provider'];csrf=auth.csrf(request.state.session_token)
            body+='<section><h2>'+html.escape(provider.title())+'</h2><p>'+html.escape(row['masked'] or 'Not configured')+'</p>'
            body+='<form method="post"><input type="hidden" name="csrf" value="'+csrf+'"><input type="hidden" name="provider" value="'+provider+'">'
            body+='<label>New key<input name="api_key" type="password" autocomplete="off" required></label><button name="action" value="save">Save key</button></form>'
            if row['configured']:
                body+='<form method="post"><input type="hidden" name="csrf" value="'+csrf+'"><input type="hidden" name="provider" value="'+provider+'"><button name="action" value="delete">Remove key</button></form>'
            body+='</section>'
        return page('Provider keys',body)

    @app.post('/settings/keys')
    async def save_settings(request:Request):
        values=await data(request);principal=request.state.principal
        action=values.get('action','save')
        if action=='delete':await run_in_threadpool(keys().delete,principal.tenant_id,principal.operator_id,values.get('provider'))
        elif action=='save':await run_in_threadpool(keys().put,principal.tenant_id,principal.operator_id,values.get('provider'),values.get('api_key'))
        else:raise ValueError('Unsupported settings action')
        return RedirectResponse('/settings/keys',303)

    @app.get('/api/settings/keys')
    def key_status(request:Request):
        principal=request.state.principal
        return {'keys':keys().status(principal.tenant_id,principal.operator_id)}

    @app.put('/api/settings/keys/{provider}')
    async def set_key(provider:str,request:Request):
        values=await data(request);principal=request.state.principal
        return await run_in_threadpool(keys().put,principal.tenant_id,principal.operator_id,provider,values.get('api_key'))

    @app.delete('/api/settings/keys/{provider}')
    def delete_key(provider:str,request:Request):
        principal=request.state.principal;keys().delete(principal.tenant_id,principal.operator_id,provider)
        return {'removed':True}

    @app.get('/api/me')
    def me(request:Request):
        principal=request.state.principal
        tenant=database.tenant(principal.tenant_id)
        return dict(tenant_id=principal.tenant_id,operator_id=principal.operator_id,role=principal.role,tenant_name=tenant['name'])

    @app.get('/api/usage')
    def usage(request:Request):return quotas.usage(request.state.principal.tenant_id)

    @app.get('/api/subjects')
    def subjects(request:Request):
        return [dict(id=row['id'],name=row['name'],context={k:v for k,v in row['context'].items() if k!='seed_email'},
                     consent_sha256=row['consent_sha256'],revoked_at=row.get('revoked_at'))
                for row in store(request.state.principal).subjects()]

    @app.post('/api/subjects')
    async def enroll_subject(request:Request):
        from .email_verification import normalize_email
        values=await data(request);context=values.get('context',{})
        if not isinstance(context,dict):raise ValueError('Context must be an object')
        context=dict(context);context_name=context.pop('name',None);name=values.get('name') or context_name
        if values.get('email') and values.get('profile'):raise ValueError('Supply one email or profile seed')
        if values.get('email'):
            context['seed_email']=normalize_email(values['email']);name=name or 'Email seed'
        profile=values.get('profile');name=name or profile
        if not name:raise ValueError('A name, public profile or email seed is required')
        subject_id=secrets.token_hex(16)
        record=await run_in_threadpool(store(request.state.principal).confirm,subject_id,name,context,
            values.get('confirm_consent') is True,values.get('adult') is True,None,[profile] if profile else [],False)
        return JSONResponse({'subject_id':record['id'],'consent_sha256':record['consent_sha256'],'consent_at':record['consent_at']},201)

    @app.post('/api/scans')
    async def enqueue_scan(request:Request):
        values=await data(request);principal=request.state.principal
        configured=await run_in_threadpool(keys().status,principal.tenant_id,principal.operator_id)
        if not any(row['provider']=='tavily' and row['configured'] for row in configured):
            raise KeyUnavailable('Configure this tenant\'s Tavily key before running a live scan')
        result=await run_in_threadpool(quotas.enqueue,principal.tenant_id,principal.operator_id,
            values.get('subject_id'),values.get('options'),idempotency_key=request.headers.get('idempotency-key'))
        return JSONResponse(result,202)

    @app.get('/api/scans')
    def scans(request:Request):return quotas.jobs(request.state.principal.tenant_id)

    @app.get('/api/scans/{run_id}')
    def scan(run_id:str,request:Request):
        record=quotas.jobs(request.state.principal.tenant_id,run_id)
        return record if record else JSONResponse({'detail':'Scan not found'},404)

    @app.get('/api/investigations')
    def investigations(request:Request,limit:int=50,before:str|None=None):return store(request.state.principal).run_page(limit=limit,before=before)

    @app.get('/api/investigations/{run_id}')
    def investigation(run_id:str,request:Request):
        record=store(request.state.principal).run(run_id)
        return record if record is not None else JSONResponse({'detail':'Investigation not found'},404)

    @app.get('/api/investigations/{run_id}/export')
    def export(run_id:str,request:Request,format:str='json',table:str='evidence',q:str=''):
        principal=request.state.principal
        content=store(principal).export_run(run_id,principal.operator_id,format=format,table=table,query=q)
        if content is None:return JSONResponse({'detail':'Investigation not found'},404)
        return Response(content,media_type='text/csv' if format=='csv' else 'application/json',headers={'Content-Disposition':'attachment; filename="investigation.'+format+'"'})

    @app.get('/api/audit')
    def audit_log(request:Request,limit:int=100,before:str|None=None):
        principal=request.state.principal
        return audit.events(database,principal.tenant_id,principal.operator_id,limit=limit,before=before)

    @app.get('/settings/audit')
    def audit_settings(request:Request,before:str|None=None):
        principal=request.state.principal
        result=audit.events(database,principal.tenant_id,principal.operator_id,before=before)
        body='<p>Audit events retain opaque references, keyed IP digests and browser families.</p><table><thead><tr><th>Time</th><th>Action</th><th>Operator</th><th>Target</th></tr></thead><tbody>'
        body+=''.join('<tr>'+''.join('<td>'+html.escape(str(row[key]))+'</td>' for key in ('created_at','action','operator_id','target_ref'))+'</tr>' for row in result['events'])
        body+='</tbody></table>'
        if result['next_cursor']:body+='<a href="?before='+quote(result['next_cursor'],safe='')+'">Older events</a>'
        if not result['events']:body+='<p>No audit events yet.</p>'
        return page('Audit log',body)

    @app.get('/api/billing')
    def billing_status(request:Request):
        principal=request.state.principal
        return billing.status(principal.tenant_id,principal.operator_id)

    @app.get('/account-deleted')
    def account_deleted():
        return page('Workspace access ended','<p>Your workspace is disabled and its sessions are revoked. Erasure follows the schedule in your deletion receipt; temporary cleanup failures are retried automatically.</p><p><a href="/">Return to the home page</a></p>')

    @app.get('/api/settings/account')
    def account_settings(request:Request):return erasure.settings(request.state.principal)

    async def erase_own(request):
        values=await data(request)
        immediate=values.get('immediate',False)
        if not request.headers.get('content-type','').startswith('application/json'):immediate=immediate=='on'
        principal=request.state.principal
        return await run_in_threadpool(erasure.request,principal,principal.tenant_id,values.get('confirmation'),immediate=immediate)

    @app.delete('/api/settings/account')
    async def erase_account(request:Request):
        result=await erase_own(request);response=JSONResponse(result);clear_session(response);return response

    @app.get('/settings/account')
    def account_form(request:Request):
        values=erasure.settings(request.state.principal);id=str(values['tenant_id'])
        body='<p>Deleting this workspace revokes all sessions and interrupts its scans immediately. Stored evidence, keys and accounts are erased after '+str(values['grace_days'])+' days. Any subscription is canceled when you submit.</p>'
        body+='<form method="post" action="/settings/account"><input type="hidden" name="csrf" value="'+auth.csrf(request.state.session_token)+'"><label>Type tenant ID '+id+'<input name="confirmation" required autocomplete="off"></label><label><input type="checkbox" name="immediate"> Erase permanently now, without the grace period</label><button>Delete my workspace</button></form>'
        return page('Delete my account and workspace',body)

    @app.post('/settings/account')
    async def erase_account_form(request:Request):
        result=await erase_own(request)
        response=page('Workspace disabled','<p>Keep this non-identifying deletion receipt.</p><pre>'+html.escape(json.dumps(result,indent=2))+'</pre><p><a href="/">Return to the home page</a></p>')
        clear_session(response);return response

    @app.get('/api/admin/tenants')
    def platform_tenants(request:Request,after:int=0,limit:int=100):
        return platform.list(request.state.principal,after=after,limit=limit)

    @app.post('/api/admin/tenants/{tenant_id}/status')
    async def platform_status(tenant_id:int,request:Request):
        values=await data(request)
        result=await run_in_threadpool(platform.set_status,request.state.principal,tenant_id,values.get('status'))
        return result if result else JSONResponse({'detail':'Tenant not found'},404)

    @app.delete('/api/admin/tenants/{tenant_id}')
    async def platform_erase(tenant_id:int,request:Request):
        values=await data(request)
        result=await run_in_threadpool(erasure.request,request.state.principal,tenant_id,values.get('confirmation'),immediate=True)
        return result if result else JSONResponse({'detail':'Tenant not found'},404)

    @app.get('/api/admin/audit')
    def platform_audit(request:Request,limit:int=100,before:str|None=None):
        return platform.all_audit(request.state.principal,limit=limit,before=before)

    @app.post('/api/billing/checkout')
    def billing_checkout(request:Request):
        principal=request.state.principal
        return billing.checkout(principal.tenant_id,principal.operator_id)

    @app.post('/api/billing/portal')
    def billing_portal(request:Request):
        principal=request.state.principal
        return billing.portal(principal.tenant_id,principal.operator_id)

    @app.get('/settings/billing')
    def billing_settings_page(request:Request):
        principal=request.state.principal;values=billing.status(principal.tenant_id,principal.operator_id)
        usage=quotas.usage(principal.tenant_id)
        body='<p>Plan: '+html.escape(values['plan'])+' · Subscription: '+html.escape(values['state'])+'</p>'
        body+='<p>'+str(usage['scans_used'])+' / '+str(usage['scans_limit'])+' scans and '+str(usage['requests_used'])+' / '+str(usage['requests_limit'])+' HTTP attempts this UTC month.</p>'
        if values['enabled']:
            for action,label in [('checkout','Review Pro plan on Stripe'),('portal','Manage subscription')]:
                if action=='portal' and not values['has_customer']:continue
                if action=='checkout' and values['state'] not in {'none','canceled','incomplete_expired'}:continue
                body+='<form method="post" action="/settings/billing/'+action+'"><input type="hidden" name="csrf" value="'+auth.csrf(request.state.session_token)+'"><button>'+label+'</button></form>'
        else:body+='<p>Billing is disabled on this server.</p>'
        return page('Plan and billing',body)

    @app.post('/settings/billing/{action}')
    def billing_form(action:str,request:Request):
        principal=request.state.principal
        if action not in {'checkout','portal'}:raise ValueError('Unsupported billing action')
        result=getattr(billing,action)(principal.tenant_id,principal.operator_id)
        return RedirectResponse(result['url'],303)

    @app.post('/webhooks/stripe')
    async def stripe_webhook(request:Request):
        payload=bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload)>262144:raise InvalidWebhook('Stripe webhook body exceeds the allowed size')
        return await run_in_threadpool(billing.webhook,bytes(payload),request.headers.get('stripe-signature'))

    return app


def serve_saas(directory,host='127.0.0.1',port=8774,dev_auth_links=False,tls_cert=None,tls_key=None):
    import uvicorn
    from .runtime_logging import configure_logging
    configure_logging()
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    encoded=os.getenv('SESSION_SIGNING_KEY')
    if encoded:
        try:key=base64.b64decode(encoded,validate=True)
        except ValueError:raise ValueError('SESSION_SIGNING_KEY must be base64-encoded') from None
    elif dev_auth_links and os.getenv('APP_ENV','development').casefold() in ('development','test'):
        path=directory/'auth-signing.key'
        try:
            with path.open('xb') as stream:stream.write(secrets.token_bytes(32))
            path.chmod(0o600)
        except FileExistsError:pass
        key=path.read_bytes()
    else:raise ValueError('Set SESSION_SIGNING_KEY before starting the SaaS server')
    if os.getenv('APP_ENV','development').casefold() not in ('development','test') and not os.getenv('MASTER_ENCRYPTION_KEY'):
        raise ValueError('Set MASTER_ENCRYPTION_KEY before starting the SaaS server')
    database=Database(os.environ['DATABASE_URL']) if os.getenv('DATABASE_URL') else Database.local(directory)
    app=create_app(database,key,directory=directory,origin=os.getenv('APP_ORIGIN','https://localhost'),dev_auth_links=dev_auth_links)
    if bool(tls_cert)!=bool(tls_key):raise ValueError('Supply both TLS certificate and key paths')
    uvicorn.run(app,host=host,port=port,access_log=False,log_config=None,ssl_certfile=tls_cert,ssl_keyfile=tls_key,proxy_headers=False)

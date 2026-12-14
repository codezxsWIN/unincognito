"""Operator credentials, one-use email actions, and tenant-bound signed sessions."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
import time
import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import Column, Float, ForeignKey, ForeignKeyConstraint, String, Table, Text, select
from sqlalchemy.exc import IntegrityError

from .email_verification import normalize_email
from . import audit
from .model import now
from .tenant_db import TenantTransaction, metadata, owned_table, tenants


operators = owned_table('operators',Column('id',String(64),primary_key=True),
    Column('email',Text,nullable=False),Column('password_hash',Text,nullable=False),
    Column('role',String(30),nullable=False),Column('created_at',Text,nullable=False),Column('verified_at',Text))
# Authentication must locate a tenant before opening a tenant repository. This
# control-plane directory contains only a digest and opaque membership refs.
operator_logins = Table('operator_logins',metadata,
    Column('email_sha256',String(64),primary_key=True),
    Column('tenant_ref',ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
    Column('operator_ref',String(64),nullable=False),
    ForeignKeyConstraint(['tenant_ref','operator_ref'],['operators.tenant_id','operators.id'],ondelete='CASCADE'))
auth_sessions = owned_table('auth_sessions',Column('id',String(64),primary_key=True),
    Column('operator_id',String(64),nullable=False),Column('created_epoch',Float,nullable=False),
    Column('expires_epoch',Float,nullable=False),
    ForeignKeyConstraint(['tenant_id','operator_id'],['operators.tenant_id','operators.id'],ondelete='CASCADE'))
auth_actions = owned_table('auth_actions',Column('id',String(64),primary_key=True),
    Column('operator_id',String(64),nullable=False),Column('kind',String(20),nullable=False),
    Column('expires_epoch',Float,nullable=False),Column('used_epoch',Float),
    ForeignKeyConstraint(['tenant_id','operator_id'],['operators.tenant_id','operators.id'],ondelete='CASCADE'))


class AuthenticationError(PermissionError):
    pass


class CSRFError(AuthenticationError):
    pass


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password(value):
    if not isinstance(value,str) or not 12 <= len(value) <= 256:
        raise ValueError('Use a password between 12 and 256 characters')
    return value


@dataclass(frozen=True)
class Principal:
    tenant_id: int
    operator_id: str
    role: str
    session_hash: str


class AuthService:
    SESSION_SECONDS = 12*3600
    ACTION_SECONDS = 3600

    def __init__(self,database,signing_key,*,clock=time.time,deliver=None):
        if not isinstance(signing_key,bytes) or len(signing_key)!=32:
            raise ValueError('SESSION_SIGNING_KEY must decode to exactly 32 bytes')
        self.database,self.signing_key,self.clock = database,signing_key,clock
        self.deliver = deliver
        self.hasher = PasswordHasher()
        self.password_slots=threading.BoundedSemaphore(2)
        self.dummy_hash = self._password_work('hash',secrets.token_urlsafe(32))
        database.migrate(2)

    def _password_work(self,method,*args):
        if not self.password_slots.acquire(timeout=2):
            from .quota import QuotaExceeded
            raise QuotaExceeded('Password service is busy; retry shortly',code='auth_busy',retry_after=2)
        try:return getattr(self.hasher,method)(*args)
        finally:self.password_slots.release()

    def sign(self,purpose,payload,seconds):
        data=[purpose,payload,self.clock()+seconds]
        body=base64.urlsafe_b64encode(json.dumps(data,separators=(',',':')).encode()).decode().rstrip('=')
        signature=hmac.new(self.signing_key,body.encode(),hashlib.sha256).hexdigest()
        return body+'.'+signature

    def unsign(self,purpose,token):
        try:
            if not isinstance(token,str) or len(token)>2048:raise ValueError()
            body,signature=token.split('.')
            expected=hmac.new(self.signing_key,body.encode(),hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature,expected):raise ValueError()
            kind,payload,expires=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
            if kind!=purpose or not isinstance(expires,(int,float)) or expires<=self.clock():raise ValueError()
            return payload
        except (ValueError,TypeError,KeyError,UnicodeError):
            raise AuthenticationError('Invalid or expired authentication token') from None

    def _lookup(self,email):
        try:digest=sha(normalize_email(email).casefold())
        except ValueError:return None
        with self.database.engine.connect() as connection:
            row=connection.execute(select(operator_logins).where(operator_logins.c.email_sha256==digest)).mappings().first()
            return dict(row) if row else None

    def _action(self,transaction,operator_id,kind):
        token=self.sign(kind,[transaction.tenant_id,operator_id,secrets.token_urlsafe(32)],self.ACTION_SECONDS)
        transaction.insert('auth_actions',dict(id=sha(token),operator_id=operator_id,kind=kind,
            expires_epoch=self.clock()+self.ACTION_SECONDS,used_epoch=None))
        return token

    def signup(self,name,email,secret):
        email=normalize_email(email).casefold()
        hashed=self._password_work('hash',password(secret))
        if not isinstance(name,str) or not 1<=len(name.strip())<=120:
            raise ValueError('Enter an organization name between 1 and 120 characters')
        operator_id=secrets.token_hex(16)
        try:
            with self.database.engine.begin() as connection:
                result=connection.execute(tenants.insert().values(name=name.strip(),email=email,
                    created_at=now(),plan='free',status='active'))
                tenant_id=int(result.inserted_primary_key[0])
                transaction=TenantTransaction(self.database,connection,tenant_id)
                transaction.insert('operators',dict(id=operator_id,email=email,password_hash=hashed,
                    role='tenant_admin',created_at=now(),verified_at=None))
                connection.execute(operator_logins.insert().values(email_sha256=sha(email),
                    tenant_ref=tenant_id,operator_ref=operator_id))
                token=self._action(transaction,operator_id,'verify')
        except IntegrityError:
            return  # Duplicate sign-up has the same public response.
        if self.deliver:self.deliver(email,'verify',token)

    def verify(self,token):
        tenant_id,operator_id,_=self.unsign('verify',token)
        with self.database.scoped(tenant_id) as transaction:
            self._consume(transaction,operator_id,'verify',token)
            transaction.update('operators',{'verified_at':now()},{'id':operator_id})

    def provision(self,tenant_id,email,secret,*,role='tenant_admin',verified=False):
        """Trusted server CLI only; public signup cannot choose an existing tenant or role."""
        if role not in {'operator','tenant_admin','platform_admin'}:raise ValueError('Unsupported operator role')
        email=normalize_email(email).casefold()
        if self._lookup(email):raise ValueError('An operator login already exists for this address')
        hashed=self._password_work('hash',password(secret));operator_id=secrets.token_hex(16)
        try:
            with self.database.scoped(tenant_id) as tx:
                tx.insert('operators',dict(id=operator_id,email=email,password_hash=hashed,role=role,created_at=now(),verified_at=now() if verified else None))
                tx.connection.execute(operator_logins.insert().values(email_sha256=sha(email),tenant_ref=tenant_id,operator_ref=operator_id))
                audit.record(tx,'maintenance','operator_created',audit.reference('operator',operator_id))
        except IntegrityError:raise ValueError('An operator login already exists for this address') from None
        return dict(tenant_id=tenant_id,operator_id=operator_id,role=role,verified=bool(verified))

    def resend_verification(self,email):
        membership=self._lookup(email)
        if not membership:return
        try:
            with self.database.scoped(membership['tenant_ref']) as transaction:
                row=transaction.select('operators',filters={'id':membership['operator_ref']}).mappings().one()
                if row['verified_at']:return
                transaction.delete('auth_actions',{'operator_id':row['id'],'kind':'verify'})
                token=self._action(transaction,row['id'],'verify')
        except PermissionError:return
        if self.deliver:self.deliver(row['email'],'verify',token)

    def _consume(self,transaction,operator_id,kind,token):
        row=transaction.select('auth_actions',filters={'id':sha(token),'operator_id':operator_id,'kind':kind}).mappings().first()
        if not row or row['used_epoch'] is not None or row['expires_epoch']<=self.clock():
            raise AuthenticationError('Invalid or expired authentication token')
        changed=transaction.update('auth_actions',{'used_epoch':self.clock()},
            {'id':sha(token),'used_epoch':None}).rowcount
        if changed!=1:raise AuthenticationError('Invalid or expired authentication token')

    def login(self,email,secret):
        membership=self._lookup(email)
        row=None
        if membership:
            try:
                with self.database.scoped(membership['tenant_ref']) as transaction:
                    row=transaction.select('operators',filters={'id':membership['operator_ref']}).mappings().first()
            except PermissionError:pass
        try:
            if not isinstance(secret,str) or len(secret)>256:raise ValueError()
            self._password_work('verify',row['password_hash'] if row else self.dummy_hash,secret)
        except (VerificationError,InvalidHashError,ValueError):
            raise AuthenticationError('Invalid email or password') from None
        if not row:raise AuthenticationError('Invalid email or password')
        if not row['verified_at']:raise AuthenticationError('Verify your email before signing in')
        tenant_id,operator_id=row['tenant_id'],row['id']
        with self.database.scoped(tenant_id) as transaction:
            # Re-read under the tenant lock to prevent a concurrent reset from
            # accepting an obsolete password after it revoked existing sessions.
            current=transaction.select('operators',filters={'id':operator_id}).mappings().one()
            if current['password_hash']!=row['password_hash']:
                raise AuthenticationError('Invalid email or password')
            if self.hasher.check_needs_rehash(row['password_hash']):
                transaction.update('operators',{'password_hash':self._password_work('hash',secret)},{'id':operator_id})
            token=self.sign('session',[tenant_id,operator_id,secrets.token_urlsafe(32)],self.SESSION_SECONDS)
            transaction.insert('auth_sessions',dict(id=sha(token),operator_id=operator_id,
                created_epoch=self.clock(),expires_epoch=self.clock()+self.SESSION_SECONDS))
            audit.record(transaction,operator_id,'login',audit.reference('operator',operator_id))
        return token

    def authenticate(self,token):
        try:
            tenant_id,operator_id,_=self.unsign('session',token)
            with self.database.scoped(tenant_id) as transaction:
                session=transaction.select('auth_sessions',filters={'id':sha(token),'operator_id':operator_id}).mappings().first()
                operator=transaction.select('operators',filters={'id':operator_id}).mappings().first()
                if not session or session['expires_epoch']<=self.clock() or not operator or not operator['verified_at']:
                    raise AuthenticationError('Sign in to continue')
                return Principal(tenant_id,operator_id,operator['role'],sha(token))
        except (PermissionError,ValueError,TypeError):
            raise AuthenticationError('Sign in to continue') from None

    def logout(self,principal):
        with self.database.scoped(principal.tenant_id) as transaction:
            deleted=transaction.delete('auth_sessions',{'id':principal.session_hash,'operator_id':principal.operator_id}).rowcount
            if deleted:audit.record(transaction,principal.operator_id,'logout',audit.reference('operator',principal.operator_id))

    def request_reset(self,email):
        membership=self._lookup(email)
        if not membership:return
        try:
            with self.database.scoped(membership['tenant_ref']) as transaction:
                row=transaction.select('operators',filters={'id':membership['operator_ref']}).mappings().one()
                token=self._action(transaction,row['id'],'reset')
        except PermissionError:return
        if self.deliver:self.deliver(row['email'],'reset',token)

    def reset(self,token,secret):
        tenant_id,operator_id,_=self.unsign('reset',token)
        hashed=self._password_work('hash',password(secret))
        with self.database.scoped(tenant_id) as transaction:
            self._consume(transaction,operator_id,'reset',token)
            transaction.update('operators',{'password_hash':hashed},{'id':operator_id})
            transaction.delete('auth_sessions',{'operator_id':operator_id})
            transaction.delete('auth_actions',{'operator_id':operator_id,'kind':'reset'})
            audit.record(transaction,operator_id,'password_reset',audit.reference('operator',operator_id))

    def form_token(self):
        return self.sign('form',secrets.token_urlsafe(32),1800)

    def check_form_token(self,cookie,submitted):
        if not isinstance(cookie,str) or not isinstance(submitted,str) or not hmac.compare_digest(cookie,submitted):
            raise CSRFError('Invalid CSRF token')
        try:self.unsign('form',submitted)
        except AuthenticationError:raise CSRFError('Invalid CSRF token') from None

    def csrf(self,session_token):
        return hmac.new(self.signing_key,('csrf:'+session_token).encode(),hashlib.sha256).hexdigest()

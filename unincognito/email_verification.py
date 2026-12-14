"""Delivered-code ownership verification. No code is returned by the public API."""
from __future__ import annotations
from dataclasses import dataclass,field
from email.message import EmailMessage
from email.utils import formatdate,make_msgid
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import time
from sqlalchemy import func, or_
from .tenant_db import email_challenges, verified_emails

CODE_LIFETIME=600
VERIFICATION_LIFETIME=30*24*3600
MAX_ATTEMPTS=5
RESEND_SECONDS=60
MAX_SENDS_PER_HOUR=5


class DeliveryError(ValueError):pass


def normalize_email(value):
    if not isinstance(value,str):raise ValueError('Enter your own email address')
    value=value.strip()
    if len(value)>254 or not value.isascii() or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}",value):
        raise ValueError('Enter an ASCII email address without display names or whitespace')
    local,domain=value.rsplit('@',1)
    if len(local)>64 or local.startswith('.') or local.endswith('.') or '..' in value:
        raise ValueError('Invalid email address')
    if any(not label or len(label)>63 or label.startswith('-') or label.endswith('-') for label in domain.split('.')):
        raise ValueError('Invalid email domain')
    # Preserve local-part case; a grant for one mailbox must not authorize a
    # potentially different case-sensitive mailbox. Provider hashes normalize
    # separately according to their own documented protocol.
    return local+'@'+domain.lower()


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    sender: str
    username: str=''
    password: str=field(default='',repr=False)
    tls: str='ssl'

    @classmethod
    def from_environment(cls):
        host=os.getenv('UNINCOGNITO_SMTP_HOST','').strip()
        sender=os.getenv('UNINCOGNITO_SMTP_FROM','').strip()
        if not host or not sender:raise DeliveryError('Configure UNINCOGNITO_SMTP_HOST and UNINCOGNITO_SMTP_FROM locally before requesting a code')
        if any(ch.isspace() for ch in host) or any(ch in host for ch in '/\\@'):
            raise DeliveryError('SMTP host must be a hostname, not a URL')
        tls=os.getenv('UNINCOGNITO_SMTP_TLS','ssl').strip().lower()
        if tls not in ('ssl','starttls'):raise DeliveryError('SMTP requires ssl or starttls; plaintext delivery is refused')
        try:port=int(os.getenv('UNINCOGNITO_SMTP_PORT','465' if tls=='ssl' else '587'))
        except ValueError:raise DeliveryError('SMTP port must be a number') from None
        if not 1<=port<=65535:raise DeliveryError('SMTP port is outside the valid range')
        username=os.getenv('UNINCOGNITO_SMTP_USERNAME','')
        password=os.getenv('UNINCOGNITO_SMTP_PASSWORD','')
        if bool(username)!=bool(password):raise DeliveryError('Configure both SMTP username and password, or use a trusted TLS relay that requires neither')
        return cls(host,port,normalize_email(sender),username,password,tls)


def smtp_readiness():
    try:SmtpSettings.from_environment()
    except ValueError as exc:return dict(state='not_configured',message=str(exc))
    return dict(state='configured',message='SMTP settings are present. Delivery is verified only when a code is submitted and entered.')


def deliver_code(settings,address,code):
    if settings.tls not in ('ssl','starttls'):raise DeliveryError('Plaintext SMTP delivery is refused')
    message=EmailMessage()
    message['From']=settings.sender;message['To']=address
    message['Subject']='Your unincognito self-audit confirmation code'
    message['Date']=formatdate(usegmt=True)
    message['Message-ID']=make_msgid(domain=settings.sender.rsplit('@',1)[1])
    message.set_content('Your unincognito confirmation code is: '+code+'\n\n'
        'It expires in 10 minutes. Enter it in your local self-audit dashboard. '
        'Do not share it. If you did not request this code, ignore this message.\n')
    context=ssl.create_default_context()
    try:
        if settings.tls=='ssl':
            client=smtplib.SMTP_SSL(settings.host,settings.port,timeout=15,context=context)
        else:
            client=smtplib.SMTP(settings.host,settings.port,timeout=15)
        with client:
            client.ehlo()
            if settings.tls=='starttls':client.starttls(context=context);client.ehlo()
            if settings.username:client.login(settings.username,settings.password)
            rejected=client.send_message(message,from_addr=settings.sender,to_addrs=[address])
            if rejected:raise DeliveryError('The SMTP server did not accept the recipient')
    except (smtplib.SMTPException,OSError,ValueError):
        # Server diagnostics can contain private addresses or credentials. The
        # public API reports a generic delivery failure and never prints the code.
        raise DeliveryError('SMTP delivery failed. Check the configured host, TLS mode, sender and credentials locally.') from None


def code_digest(code,salt):
    return hashlib.scrypt(code.encode('ascii'),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()


class EmailVerifier:
    def __init__(self,store,clock=time.time):self.store,self.clock=store,clock

    def own_subject(self,subject_id):
        subject=self.store.authorize(subject_id,'live')
        if subject.get('operator_is_subject') is not True:
            raise PermissionError('Mailbox verification requires the operator to be the subject')
        return subject

    def issue(self,subject_id,address,confirmed):
        subject=self.own_subject(subject_id)
        if confirmed is not True:raise PermissionError('Confirm that you own the email address before requesting its code')
        address=normalize_email(address)
        settings=SmtpSettings.from_environment()
        timestamp=self.clock();challenge_id=secrets.token_hex(16)
        code=f'{secrets.randbelow(100_000_000):08d}';salt=secrets.token_hex(16)
        hashed=code_digest(code,salt)
        with self.store.connect() as db:
            recent=db.select('email_challenges',['created_epoch'],where=(
                or_(email_challenges.c.subject_id==subject_id,func.lower(email_challenges.c.email)==address.lower())
                & (email_challenges.c.created_epoch>timestamp-3600))).fetchall()
            latest=max((row[0] for row in recent),default=None)
            count=len(recent)
            if latest is not None and timestamp-latest<RESEND_SECONDS:
                raise ValueError('Wait at least 60 seconds before requesting another email code')
            if count>=MAX_SENDS_PER_HOUR:raise ValueError('Email code request limit reached; try again after an hour')
            db.update('email_challenges',{'delivery_status':'superseded'},{'subject_id':subject_id,'email':address},
                where=email_challenges.c.delivery_status.in_(['pending','sent']))
            db.insert('email_challenges',dict(id=challenge_id,subject_id=subject_id,email=address,
                consent_sha256=subject['consent_sha256'],salt=salt,code_hash=hashed,created_epoch=timestamp,
                expires_epoch=timestamp+CODE_LIFETIME,delivery_status='pending',attempts=0,verified_epoch=None))
        try:
            deliver_code(settings,address,code)
            # Consent may have been revoked while SMTP was in progress.
            current=self.own_subject(subject_id)
            if current['consent_sha256']!=subject['consent_sha256']:raise PermissionError('Consent changed while submitting the code')
        except Exception:
            with self.store.connect() as db:db.update('email_challenges',{'delivery_status':'failed'},{'id':challenge_id})
            raise
        finally:
            code=''
        with self.store.connect() as db:
            changed=db.update('email_challenges',{'delivery_status':'sent'},{'id':challenge_id,'delivery_status':'pending'}).rowcount
        if not changed:raise PermissionError('This request was superseded; use the newest confirmation code')
        return dict(challenge_id=challenge_id,email=address,state='awaiting_code',expires_in_seconds=CODE_LIFETIME,
            message='Code submitted to the mail server. Enter the code from your mailbox; no email lookups are unlocked yet.')

    def verify(self,subject_id,challenge_id,code):
        subject=self.own_subject(subject_id)
        if not isinstance(challenge_id,str) or not re.fullmatch(r'[a-f0-9]{32}',challenge_id):raise ValueError('Invalid email challenge')
        timestamp=self.clock();error=None;address=None
        with self.store.connect() as db:
            row=db.select('email_challenges',['email','consent_sha256','salt','code_hash','expires_epoch','delivery_status','attempts'],
                {'id':challenge_id,'subject_id':subject_id}).fetchone()
            if not row:error='Email challenge does not exist for this identity'
            elif row[1]!=subject['consent_sha256']:error='Consent changed; request a new code'
            elif row[5]!='sent':error='This email challenge is not awaiting a code; request a new one'
            elif timestamp>=row[4]:
                db.update('email_challenges',{'delivery_status':'expired'},{'id':challenge_id});error='The code expired; request a new one'
            elif row[6]>=MAX_ATTEMPTS:error='Too many attempts; request a new code'
            else:
                valid=isinstance(code,str) and bool(re.fullmatch(r'[0-9]{8}',code))
                matched=valid and hmac.compare_digest(code_digest(code,row[2]),row[3])
                db.update('email_challenges',{'attempts':email_challenges.c.attempts+1},{'id':challenge_id})
                if not matched:
                    if row[6]+1>=MAX_ATTEMPTS:db.update('email_challenges',{'delivery_status':'locked'},{'id':challenge_id})
                    error='Incorrect confirmation code'
                else:
                    address=row[0]
                    db.update('email_challenges',{'delivery_status':'verified','verified_epoch':timestamp},{'id':challenge_id})
                    db.upsert('verified_emails',dict(subject_id=subject_id,email=address,
                        consent_sha256=subject['consent_sha256'],verified_epoch=timestamp,
                        expires_epoch=timestamp+VERIFICATION_LIFETIME,challenge_id=challenge_id))
        # Raise after the transaction commits: failed attempts must not roll back.
        if error:raise PermissionError(error)
        return dict(email=address,state='verified',verified_at_epoch=timestamp,expires_at_epoch=timestamp+VERIFICATION_LIFETIME)

    def authorize(self,subject_id,address):
        subject=self.own_subject(subject_id);address=normalize_email(address)
        with self.store.connect() as db:
            row=db.select('verified_emails',['consent_sha256','verified_epoch','expires_epoch','challenge_id'],
                {'subject_id':subject_id,'email':address}).fetchone()
        if not row or row[0]!=subject['consent_sha256'] or self.clock()>=row[2]:
            raise PermissionError('Delivered-code verification is required before any lookup for this email address')
        return dict(email=address,subject_id=subject_id,verified_at_epoch=row[1],expires_at_epoch=row[2],challenge_id=row[3],consent_sha256=row[0])

    def list_verified(self,subject_id):
        subject=self.own_subject(subject_id)
        with self.store.connect() as db:
            rows=db.select('verified_emails',['email','verified_epoch','expires_epoch'],
                {'subject_id':subject_id,'consent_sha256':subject['consent_sha256']},
                where=verified_emails.c.expires_epoch>self.clock(),order_by=['email']).fetchall()
        return [dict(email=row[0],verified_at_epoch=row[1],expires_at_epoch=row[2]) for row in rows]

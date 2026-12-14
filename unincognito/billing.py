"""Stripe-hosted billing; no card data or raw webhook payload is persisted."""
from dataclasses import dataclass,field
import os
import re
import secrets
import time
import uuid
from urllib.parse import urlsplit

import stripe
from sqlalchemy import Column,Float,ForeignKey,String,Table,Text,select

from . import audit
from .model import now
from .tenant_db import metadata,owned_table,tenants

API_VERSION='2026-11-18.endive'
EVENT_TYPES={'customer.subscription.created','customer.subscription.updated','customer.subscription.deleted',
             'invoice.paid','invoice.payment_failed','checkout.session.completed'}
billing_accounts=owned_table('billing_accounts',Column('customer_id',String(128),unique=True,nullable=False),
    Column('subscription_id',String(128)),Column('state',String(30),nullable=False),Column('price_id',String(128)),
    Column('period_end',Float),Column('grace_until',Float),Column('cancel_at_period_end',String(5),nullable=False),
    Column('checkout_id',String(128)),Column('checkout_url',Text),Column('checkout_expires',Float),Column('updated_at',Text,nullable=False))
billing_events=owned_table('billing_events',Column('id',String(128),primary_key=True),Column('type',String(80),nullable=False),
    Column('created_epoch',Float,nullable=False),Column('processed_at',Text,nullable=False),Column('result',String(40),nullable=False))
billing_identity=owned_table('billing_identity',Column('nonce',String(32),nullable=False))
# Webhooks arrive without an operator session. This control-plane directory maps
# only Stripe customer IDs to tenant references; it cannot read tenant content.
billing_customers=Table('billing_customers',metadata,Column('customer_id',String(128),primary_key=True),
    Column('tenant_ref',ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False,unique=True))


class BillingUnavailable(RuntimeError):pass
class InvalidWebhook(ValueError):pass


@dataclass(frozen=True)
class Settings:
    disabled: bool=True
    secret_key: str=field(default='',repr=False)
    webhook_secret: str=field(default='',repr=False)
    pro_price: str=''
    grace_seconds: int=7*86400

    @classmethod
    def from_environment(cls):
        flag=os.getenv('BILLING_DISABLED','true').casefold()
        if flag not in {'true','false'}:raise ValueError('BILLING_DISABLED must be true or false')
        try:days=int(os.getenv('STRIPE_PAYMENT_GRACE_DAYS','7'))
        except ValueError:raise ValueError('STRIPE_PAYMENT_GRACE_DAYS must be an integer') from None
        if not 0<=days<=30:raise ValueError('STRIPE_PAYMENT_GRACE_DAYS must be between 0 and 30')
        return cls(flag=='true',os.getenv('STRIPE_SECRET_KEY',''),os.getenv('STRIPE_WEBHOOK_SECRET',''),os.getenv('STRIPE_PRO_PRICE_ID',''),days*86400)


def enforce_grace(tx,clock):
    row=tx.select('billing_accounts').mappings().first()
    if row and row['grace_until'] is not None and row['grace_until']<=clock:
        changed=tx.connection.execute(tenants.update().where(tenants.c.id==tx.tenant_id,tenants.c.plan!='free').values(plan='free')).rowcount
        if changed:audit.record(tx,'billing','billing_updated',audit.reference('tenant',tx.tenant_id),metadata={'plan':'free','state':'grace_expired'})


class Billing:
    def __init__(self,database,origin,*,settings=None,clock=time.time,client=None):
        self.database,self.origin,self.clock=database,origin,clock
        self.settings=settings or Settings.from_environment()
        self.http=None;self.client=client
        if not self.settings.disabled:
            if (not self.settings.secret_key.startswith(('sk_test_','sk_live_')) or not self.settings.webhook_secret.startswith('whsec_')
                    or not re.fullmatch(r'price_[A-Za-z0-9]+',self.settings.pro_price)):
                raise ValueError('Enabled billing requires Stripe secret, webhook secret and Pro Price settings')
            if client is None:
                self.http=stripe.HTTPXClient(timeout=10,allow_sync_methods=True)
                self.client=stripe.StripeClient(self.settings.secret_key,stripe_version=API_VERSION,max_network_retries=1,http_client=self.http)
        database.migrate(7)

    def close(self):
        if self.http:self.http.close()

    def _enabled(self):
        if self.settings.disabled:raise BillingUnavailable('Billing is disabled on this server')

    @staticmethod
    def _actor(tx,operator_id):
        actor=tx.select('operators',filters={'id':operator_id}).mappings().first()
        if not actor or not actor['verified_at'] or actor['role'] not in {'tenant_admin','platform_admin'}:
            raise PermissionError('Administrator access required')

    def _call(self,method,*args,**kwargs):
        try:return method(*args,**kwargs).to_dict()
        except stripe.StripeError:raise BillingUnavailable('Stripe is unavailable; retry later') from None

    @staticmethod
    def _url(value,host):
        parsed=urlsplit(value or '')
        if parsed.scheme!='https' or parsed.hostname!=host or parsed.username or parsed.password or parsed.port not in (None,443):
            raise BillingUnavailable('Stripe returned an invalid hosted-session URL')
        return value

    def _customer(self,tx):
        row=tx.select('billing_accounts').mappings().first()
        if row:return dict(row)
        customer=self._call(self.client.v1.customers.create,{'metadata':{'tenant_ref':str(tx.tenant_id)}},
                            options={'idempotency_key':'unincognito-customer-'+tx.select('billing_identity',['nonce']).scalar_one()})
        if not re.fullmatch(r'cus_[A-Za-z0-9]+',customer.get('id','')):raise BillingUnavailable('Stripe returned an invalid customer reference')
        tx.connection.execute(billing_customers.insert().values(customer_id=customer['id'],tenant_ref=tx.tenant_id))
        row=dict(customer_id=customer['id'],subscription_id=None,state='none',price_id=None,period_end=None,grace_until=None,
            cancel_at_period_end='false',checkout_id=None,checkout_url=None,checkout_expires=None,updated_at=now())
        tx.insert('billing_accounts',row);return row

    def status(self,tenant_id,operator_id):
        with self.database.scoped(tenant_id) as tx:
            self._actor(tx,operator_id);enforce_grace(tx,self.clock())
            row=tx.select('billing_accounts').mappings().first()
            plan=tx.connection.execute(select(tenants.c.plan).where(tenants.c.id==tenant_id)).scalar_one()
            return dict(enabled=not self.settings.disabled,plan=plan,state=row['state'] if row else 'none',
                grace_until=row['grace_until'] if row else None,period_end=row['period_end'] if row else None,
                cancel_at_period_end=bool(row and row['cancel_at_period_end']=='true'),has_customer=row is not None)

    def checkout(self,tenant_id,operator_id):
        self._enabled()
        # Persist before the remote request. A retry after rollback reuses this
        # identity; a newly created tenant with a recycled numeric ID never does.
        with self.database.scoped(tenant_id) as tx:
            self._actor(tx,operator_id)
            if not tx.select('billing_identity').first():tx.insert('billing_identity',{'nonce':uuid.uuid4().hex})
        with self.database.scoped(tenant_id) as tx:
            self._actor(tx,operator_id);row=self._customer(tx)
            if row['subscription_id'] and row['state'] not in {'canceled','incomplete_expired'}:
                raise ValueError('Manage the existing subscription through the customer portal')
            if row['checkout_url'] and (row['checkout_expires'] or 0)>self.clock()+60:
                return {'url':self._url(row['checkout_url'],'checkout.stripe.com')}
            session=self._call(self.client.v1.checkout.sessions.create,{
                'mode':'subscription','customer':row['customer_id'],'line_items':[{'price':self.settings.pro_price,'quantity':1}],
                'success_url':self.origin+'/settings/billing?checkout=returned','cancel_url':self.origin+'/settings/billing',
                'subscription_data':{'metadata':{'tenant_ref':str(tenant_id)}}},
                options={'idempotency_key':'unincognito-checkout-'+str(tenant_id)+'-'+secrets.token_hex(16)})
            url=self._url(session.get('url'),'checkout.stripe.com')
            if not isinstance(session.get('expires_at'),(int,float)):raise BillingUnavailable('Stripe omitted the checkout expiry')
            tx.update('billing_accounts',dict(checkout_id=session['id'],checkout_url=url,checkout_expires=session['expires_at'],updated_at=now()),{})
            audit.record(tx,operator_id,'checkout_started',audit.reference('tenant',tenant_id))
            return {'url':url}

    def portal(self,tenant_id,operator_id):
        self._enabled()
        with self.database.scoped(tenant_id) as tx:
            self._actor(tx,operator_id);row=tx.select('billing_accounts').mappings().first()
            if not row:raise ValueError('Create a billing account through Checkout first')
            session=self._call(self.client.v1.billing_portal.sessions.create,{'customer':row['customer_id'],'return_url':self.origin+'/settings/billing'})
            url=self._url(session.get('url'),'billing.stripe.com')
            audit.record(tx,operator_id,'portal_opened',audit.reference('tenant',tenant_id))
            return {'url':url}

    def cancel_for_erasure(self,tx):
        row=tx.select('billing_accounts').mappings().first()
        if not row or not row['subscription_id'] or row['state'] in {'canceled','incomplete_expired'}:return
        self._enabled()
        value=self._call(self.client.v1.subscriptions.retrieve,row['subscription_id'])
        if value.get('id')!=row['subscription_id'] or value.get('customer')!=row['customer_id']:
            raise BillingUnavailable('Subscription ownership is not confirmed; erasure was not started')
        if value.get('status')!='canceled':value=self._call(self.client.v1.subscriptions.cancel,row['subscription_id'])
        if value.get('id')!=row['subscription_id'] or value.get('status')!='canceled':
            raise BillingUnavailable('Subscription cancellation is not confirmed; erasure was not started')
        tx.update('billing_accounts',{'state':'canceled','grace_until':None,'updated_at':now()}, {})
        tx.connection.execute(tenants.update().where(tenants.c.id==tx.tenant_id).values(plan='free'))
        audit.record(tx,'billing','billing_updated',audit.reference('tenant',tx.tenant_id),metadata={'plan':'free','state':'canceled'})

    def webhook(self,payload,signature):
        self._enabled()
        try:
            event=stripe.Webhook.construct_event(payload,signature,self.settings.webhook_secret,tolerance=300).to_dict()
            if event.get('livemode')!=self.settings.secret_key.startswith('sk_live_') or event.get('account'):
                raise ValueError()
            if event.get('api_version')!=API_VERSION:raise ValueError()
            kind=event['type'];obj=event['data']['object']
            if not isinstance(obj,dict):raise ValueError()
            customer=obj.get('customer')
            if not re.fullmatch(r'evt_[A-Za-z0-9]+',event['id']) or type(event['created']) is not int:raise ValueError()
            if kind not in EVENT_TYPES:return {'received':True,'result':'unsupported_event'}
            if not isinstance(customer,str) or not re.fullmatch(r'cus_[A-Za-z0-9]+',customer):raise ValueError()
        except (ValueError,KeyError,TypeError,AttributeError,stripe.SignatureVerificationError):
            raise InvalidWebhook('Invalid Stripe webhook') from None
        with self.database.engine.connect() as connection:
            tenant_id=connection.execute(select(billing_customers.c.tenant_ref).where(billing_customers.c.customer_id==customer)).scalar()
        if tenant_id is None:return {'received':True,'result':'unmapped_customer'}
        try:
            with self.database.scoped(tenant_id) as tx:
                if tx.select('billing_events',['id'],{'id':event['id']}).first():return {'received':True,'result':'duplicate'}
                if kind.startswith('customer.subscription.'):subscription_id=obj.get('id')
                elif kind=='checkout.session.completed':subscription_id=obj.get('subscription')
                else:subscription_id=((obj.get('parent') or {}).get('subscription_details') or {}).get('subscription')
                if not isinstance(subscription_id,str) or not re.fullmatch(r'sub_[A-Za-z0-9]+',subscription_id):
                    raise InvalidWebhook('Subscription reference missing from Stripe event')
                row=tx.select('billing_accounts').mappings().one()
                if row['subscription_id'] and row['subscription_id']!=subscription_id and row['state'] not in {'canceled','incomplete_expired'}:
                    result='other_subscription'
                else:
                    # Fetch while holding the tenant lock: out-of-order event
                    # delivery cannot overwrite newer state with a stale payload.
                    subscription=self._call(self.client.v1.subscriptions.retrieve,subscription_id)
                    if subscription.get('customer')!=customer:raise InvalidWebhook('Stripe customer reference mismatch')
                    state=subscription.get('status')
                    if state not in {'active','trialing','past_due','unpaid','canceled','incomplete','incomplete_expired','paused'}:
                        raise InvalidWebhook('Unsupported Stripe subscription state')
                    items=(subscription.get('items') or {}).get('data') or []
                    pro=len(items)==1 and (items[0].get('price') or {}).get('id')==self.settings.pro_price and items[0].get('quantity')==1
                    plan='free';grace=None
                    if pro and state in {'active','trialing'}:plan='pro'
                    elif pro and state=='past_due':
                        current_plan=tx.connection.execute(select(tenants.c.plan).where(tenants.c.id==tenant_id)).scalar_one()
                        if current_plan=='pro' or row['grace_until'] is not None:
                            grace=row['grace_until'] if row['grace_until'] is not None else min(self.clock(),event['created'])+self.settings.grace_seconds
                            if grace>self.clock():plan='pro'
                    period=items[0].get('current_period_end') if len(items)==1 else None
                    tx.update('billing_accounts',dict(subscription_id=subscription_id,state=state,price_id=self.settings.pro_price if pro else None,
                        period_end=period,grace_until=grace,cancel_at_period_end='true' if subscription.get('cancel_at_period_end') else 'false',
                        checkout_id=None,checkout_url=None,checkout_expires=None,updated_at=now()),{})
                    tx.connection.execute(tenants.update().where(tenants.c.id==tenant_id).values(plan=plan))
                    audit.record(tx,'billing','billing_updated',audit.reference('tenant',tenant_id),metadata={'plan':plan,'state':state})
                    result='applied'
                tx.insert('billing_events',dict(id=event['id'],type=kind,created_epoch=event['created'],processed_at=now(),result=result))
                return {'received':True,'result':result}
        except PermissionError:
            tenant=self.database.tenant(tenant_id)
            if tenant is None or tenant['status']!='active':return {'received':True,'result':'tenant_unavailable'}
            raise

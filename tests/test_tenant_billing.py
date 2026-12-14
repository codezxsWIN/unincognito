from collections import Counter
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import time
import unittest
from urllib.parse import parse_qs
from unittest.mock import patch

import httpx
import stripe
from fastapi.testclient import TestClient

from unincognito import audit
from unincognito.billing import API_VERSION,Billing,BillingUnavailable,InvalidWebhook,Settings
from unincognito.quota import Quotas
from unincognito.saas import create_app
from unincognito.tenant_db import Database

SECRET='sk_test_synthetic_billing_secret'
WEBHOOK='whsec_synthetic_billing_secret'


class TenantBillingTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.clock=[time.time()];self.requests=[];self.failure=False;self.bad_url=False
        self.settings=Settings(False,SECRET,WEBHOOK,'price_Pro',7*86400)
        self.subscriptions={'sub_A':self.subscription(),'sub_B':self.subscription(customer='cus_B',id='sub_B')}
        for id in (1,2):
            self.database.create_tenant('Synthetic tenant',id=id)
            with self.database.scoped(id) as tx:
                tx.insert('operators',dict(id='operator'+str(id),email='private-'+str(id)+'@example.org',password_hash='unused',
                    role='tenant_admin',created_at='2026-01-01',verified_at='2026-01-01'))
        transport=stripe.HTTPXClient(timeout=1,allow_sync_methods=True)
        transport._client.close();transport._client=httpx.Client(transport=httpx.MockTransport(self.respond))
        self.addCleanup(transport.close)
        self.client=stripe.StripeClient(SECRET,stripe_version=API_VERSION,max_network_retries=0,http_client=transport)
        self.billing=Billing(self.database,'https://app.test',settings=self.settings,clock=lambda:self.clock[0],client=self.client)
        self.quota=Quotas(self.database,self.root,clock=lambda:self.clock[0])

    def subscription(self,**changes):
        result=dict(id='sub_A',object='subscription',customer='cus_A',status='active',cancel_at_period_end=False,
            items={'data':[{'id':'siA','object':'subscription_item','price':{'id':'price_Pro','object':'price'},'quantity':1,'current_period_end':time.time()+30*86400}]})
        result.update(changes);return result

    def respond(self,request):
        self.requests.append(request)
        self.assertEqual(request.headers['Authorization'],'Bearer '+SECRET)
        self.assertEqual(request.headers['Stripe-Version'],API_VERSION)
        if self.failure:return httpx.Response(503,json={'error':{'type':'api_error','message':'Synthetic outage'}})
        form=parse_qs(request.content.decode());path=request.url.path
        if path=='/v1/customers':value={'id':'cus_'+('B' if form['metadata[tenant_ref]']==['2'] else 'A'),'object':'customer'}
        elif path=='/v1/checkout/sessions':value={'id':'cs_test_A','object':'checkout.session','expires_at':self.clock[0]+1800,
            'url':'https://evil.test/redirect' if self.bad_url else 'https://checkout.stripe.com/c/pay/cs_test_A'}
        elif path=='/v1/billing_portal/sessions':value={'id':'bps_A','object':'billing_portal.session','url':'https://billing.stripe.com/p/session/testA'}
        elif path.startswith('/v1/subscriptions/'):
            value=self.subscriptions[path.rsplit('/',1)[-1]]
            if request.method=='DELETE':value['status']='canceled'
        else:raise AssertionError('Unexpected Stripe endpoint '+path)
        return httpx.Response(200,json=value,headers={'request-id':'req_synthetic'})

    def signed(self,kind='customer.subscription.created',*,event_id='evt_A',customer='cus_A',subscription='sub_A',created=None,**changes):
        obj={'id':subscription,'object':'subscription','customer':customer,'status':'active'}
        if kind.startswith('invoice.'):
            obj={'id':'inA','object':'invoice','customer':customer,'parent':{'type':'subscription_details','subscription_details':{'subscription':subscription}}}
        elif kind=='checkout.session.completed':obj={'id':'csA','object':'checkout.session','customer':customer,'subscription':subscription}
        event={'id':event_id,'object':'event','type':kind,'created':int(self.clock[0]) if created is None else created,
            'api_version':API_VERSION,'livemode':False,'data':{'object':obj}}
        event.update(changes);body=json.dumps(event).encode();timestamp=str(int(time.time()))
        signature='t='+timestamp+',v1='+hmac.new(WEBHOOK.encode(),timestamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
        return body,signature

    def deliver(self,*args,**kwargs):return self.billing.webhook(*self.signed(*args,**kwargs))
    def checkout(self,id=1):return self.billing.checkout(id,'operator'+str(id))
    def rows(self,table,id=1):
        with self.database.scoped(id) as tx:return [dict(row) for row in tx.select(table).mappings()]
    def activate(self):self.checkout();self.deliver()

    def test_disabled_billing_has_no_network_and_does_not_require_keys(self):
        service=Billing(self.database,'https://app.test',settings=Settings(),client=self.client)
        self.assertFalse(service.status(1,'operator1')['enabled'])
        for method in (service.checkout,service.portal):
            with self.assertRaises(BillingUnavailable):method(1,'operator1')
        with self.assertRaises(BillingUnavailable):service.webhook(b'{}','')
        self.assertEqual(self.requests,[])
        self.assertNotIn(SECRET,repr(self.settings));self.assertNotIn(WEBHOOK,repr(self.settings))

    def test_checkout_uses_fixed_price_and_reuses_customer_and_open_session(self):
        first=self.checkout();second=self.checkout()
        self.assertEqual(first,second);self.assertEqual(len(self.requests),2)
        form=parse_qs(self.requests[-1].content.decode())
        self.assertEqual(form['line_items[0][price]'],['price_Pro']);self.assertEqual(form['customer'],['cus_A'])
        self.assertEqual(form['mode'],['subscription']);self.assertTrue(self.requests[0].headers['Idempotency-Key'])
        self.assertEqual(self.quota.usage(1)['plan'],'free')
        self.assertEqual(Counter(row['action'] for row in self.rows('audit_events')),{'checkout_started':1})
        self.assertNotIn('private-1@example.org',''.join(str(request.content) for request in self.requests))

    def test_existing_subscription_routes_operator_to_portal_not_second_checkout(self):
        self.activate()
        with self.assertRaises(ValueError):self.checkout()
        result=self.billing.portal(1,'operator1');self.assertTrue(result['url'].startswith('https://billing.stripe.com/'))
        self.assertEqual(parse_qs(self.requests[-1].content.decode())['customer'],['cus_A'])
        self.assertEqual(sum(row['action']=='portal_opened' for row in self.rows('audit_events')),1)

    def test_customer_retry_identity_is_stable_but_not_reused_after_tenant_erasure(self):
        self.bad_url=True
        with self.assertRaises(BillingUnavailable):self.checkout()
        original=self.requests[0].headers['Idempotency-Key']
        self.bad_url=False;self.checkout()
        keys=[request.headers['Idempotency-Key'] for request in self.requests if request.url.path=='/v1/customers']
        self.assertEqual(keys,[original,original])
        # Simulate the FK cascade after erasure, then a recycled numeric ID.
        from unincognito.tenant_db import tenants
        with self.database.engine.begin() as connection:connection.execute(tenants.delete().where(tenants.c.id==1))
        self.database.create_tenant('Different synthetic customer',id=1)
        with self.database.scoped(1) as tx:tx.insert('operators',dict(id='operator1',email='new@example.org',password_hash='unused',role='tenant_admin',created_at='2026-01-01',verified_at='2026-01-01'))
        self.checkout()
        latest=[request.headers['Idempotency-Key'] for request in self.requests if request.url.path=='/v1/customers'][-1]
        self.assertNotEqual(latest,original)

    def test_hosted_url_is_validated_and_failure_rolls_back_account_and_audit(self):
        self.bad_url=True
        with self.assertRaises(BillingUnavailable):self.checkout()
        self.assertEqual(self.rows('billing_accounts'),[]);self.assertEqual(self.rows('audit_events'),[])

    def test_signed_creation_upgrades_only_the_mapped_tenant_quota(self):
        self.checkout();self.checkout(2)
        self.assertEqual(self.deliver()['result'],'applied')
        self.assertEqual(self.quota.usage(1)['scans_limit'],500)
        self.assertEqual(self.quota.usage(1)['concurrency_limit'],5)
        self.assertEqual(self.quota.usage(2)['scans_limit'],10)
        self.assertEqual(self.rows('billing_events',2),[])

    def test_duplicate_event_does_not_refetch_or_duplicate_audit(self):
        self.activate();before=len(self.requests)
        self.assertEqual(self.deliver()['result'],'duplicate')
        self.assertEqual(len(self.requests),before);self.assertEqual(len(self.rows('billing_events')),1)
        self.assertEqual(sum(row['action']=='billing_updated' for row in self.rows('audit_events')),1)

    def test_erasure_cancels_the_mapped_subscription_and_is_idempotent(self):
        self.activate()
        with self.database.scoped(1) as tx:self.billing.cancel_for_erasure(tx)
        self.assertEqual([request.method for request in self.requests[-2:]],['GET','DELETE'])
        self.assertEqual(self.rows('billing_accounts')[0]['state'],'canceled');self.assertEqual(self.quota.usage(1)['plan'],'free')
        count=len(self.requests)
        with self.database.scoped(1) as tx:self.billing.cancel_for_erasure(tx)
        self.assertEqual(len(self.requests),count)

    def test_payment_failure_downgrades_after_grace_during_quota_read(self):
        self.activate();self.subscriptions['sub_A']['status']='past_due'
        self.deliver('invoice.payment_failed',event_id='evt_Failed')
        self.assertEqual(self.quota.usage(1)['plan'],'pro')
        until=self.rows('billing_accounts')[0]['grace_until'];self.clock[0]=until+1
        self.assertEqual(self.quota.usage(1)['plan'],'free');self.assertEqual(self.quota.usage(1)['requests_limit'],1000)
        self.quota.usage(1);self.billing.status(1,'operator1')
        events=[row for row in self.rows('audit_events') if json.loads(row['metadata']).get('state')=='grace_expired']
        self.assertEqual(len(events),1)

    def test_paid_invoice_refetches_subscription_and_clears_grace(self):
        self.activate();self.subscriptions['sub_A']['status']='past_due';self.deliver('invoice.payment_failed',event_id='evt_Failed')
        self.assertIsNotNone(self.rows('billing_accounts')[0]['grace_until'])
        self.subscriptions['sub_A']['status']='active';self.deliver('invoice.paid',event_id='evt_Paid')
        self.assertIsNone(self.rows('billing_accounts')[0]['grace_until']);self.assertEqual(self.quota.usage(1)['plan'],'pro')

    def test_paid_invoice_alone_does_not_upgrade_non_active_subscription(self):
        self.checkout();self.subscriptions['sub_A']['status']='incomplete';self.deliver('invoice.paid')
        self.assertEqual(self.quota.usage(1)['plan'],'free')

    def test_updated_and_deleted_events_use_current_state_not_stale_payload(self):
        self.activate();self.subscriptions['sub_A']['cancel_at_period_end']=True
        self.deliver('customer.subscription.updated',event_id='evt_Update')
        self.assertTrue(self.billing.status(1,'operator1')['cancel_at_period_end']);self.assertEqual(self.quota.usage(1)['plan'],'pro')
        self.subscriptions['sub_A']['status']='canceled';self.deliver('customer.subscription.deleted',event_id='evt_Delete')
        self.assertEqual(self.quota.usage(1)['plan'],'free')
        self.deliver('customer.subscription.created',event_id='evt_Delayed',created=int(self.clock[0])-600)
        self.assertEqual(self.quota.usage(1)['plan'],'free')

    def test_unknown_price_never_grants_pro(self):
        self.checkout();self.subscriptions['sub_A']['items']['data'][0]['price']['id']='price_Other';self.deliver()
        self.assertEqual(self.quota.usage(1)['plan'],'free')

    def test_signature_body_timestamp_mode_and_api_version_are_enforced(self):
        self.checkout();body,signature=self.signed()
        old=str(int(time.time())-600)
        expired='t='+old+',v1='+hmac.new(WEBHOOK.encode(),old.encode()+b'.'+body,hashlib.sha256).hexdigest()
        for payload,header in ((body,bad) for bad in ('','t=0,v1=bad',expired)):
            with self.subTest(header=header),self.assertRaises(InvalidWebhook):self.billing.webhook(payload,header)
        with self.assertRaises(InvalidWebhook):self.billing.webhook(body+b' ',signature)
        for changes in ({'livemode':True},{'api_version':'2020-08-27'},{'account':'acctOther'}):
            with self.subTest(changes=changes),self.assertRaises(InvalidWebhook):self.billing.webhook(*self.signed(**changes))
        self.assertEqual(self.rows('billing_events'),[]);self.assertEqual(len(self.requests),2)

    def test_unmapped_customer_and_foreign_subscription_do_not_move_another_plan(self):
        self.assertEqual(self.deliver()['result'],'unmapped_customer');self.assertEqual(self.requests,[])
        self.activate()
        self.assertEqual(self.deliver(event_id='evt_Foreign',subscription='sub_B')['result'],'other_subscription')
        self.assertEqual(self.quota.usage(1)['plan'],'pro')

    def test_audit_failure_rolls_back_billing_plan_and_event_receipt(self):
        self.checkout()
        with patch('unincognito.billing.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.deliver()
        self.assertEqual(self.quota.usage(1)['plan'],'free');self.assertEqual(self.rows('billing_events'),[])
        self.assertEqual(self.rows('billing_accounts')[0]['state'],'none')

    def test_provider_failure_is_retryable_and_does_not_mark_event_processed(self):
        self.checkout();self.failure=True
        with self.assertRaisesRegex(BillingUnavailable,'Stripe is unavailable'):self.deliver()
        self.assertEqual(self.rows('billing_events'),[]);self.assertEqual(self.quota.usage(1)['plan'],'free')

    def test_ordinary_operator_cannot_open_billing_or_foreign_customer_portal(self):
        with self.database.scoped(1) as tx:tx.update('operators',{'role':'operator'},{'id':'operator1'})
        for method in (self.billing.status,self.billing.checkout,self.billing.portal):
            with self.assertRaises(PermissionError):method(1,'operator1')
            with self.assertRaises(PermissionError):method(2,'operator1')
        self.assertEqual(self.requests,[])

    def test_http_webhook_verifies_signature_without_operator_session(self):
        self.checkout();messages=[]
        app=create_app(self.database,b's'*32,directory=self.root,origin='https://app.test',master_key=b'm'*32,enable_workers=False,
            deliver=lambda *args:messages.append(args),quota_clock=lambda:self.clock[0],billing_settings=self.settings,stripe_client=self.client)
        with TestClient(app,base_url='https://app.test') as client:
            body,signature=self.signed()
            self.assertEqual(client.post('/webhooks/stripe',content=body).status_code,400)
            response=client.post('/webhooks/stripe',content=body,headers={'Stripe-Signature':signature})
            self.assertEqual(response.status_code,200);self.assertEqual(response.json()['result'],'applied')
            self.assertEqual(client.post('/api/billing/checkout').status_code,401)
            self.assertEqual(client.get('/api/billing').status_code,401)
            self.assertEqual(client.post('/webhooks/stripe',content=b'x'*262145).status_code,400)


if __name__=='__main__':unittest.main()

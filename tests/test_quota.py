import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock,patch

import httpx
from fastapi.testclient import TestClient

from unincognito.auth import AuthService
from unincognito.coverage import classify
from unincognito.net import Transport
from unincognito.quota import Quotas,Limits,Plan,QuotaExceeded,LeaseLost,SubmissionConflict
from unincognito.scan_jobs import ScanWorkers
from unincognito.saas import create_app
from unincognito.store import Store
from unincognito.tenant_db import Database,tenants
from unincognito.tenant_keys import KeyVault,TenantEngines


class QuotaTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.clock=[datetime(2026,12,15,tzinfo=timezone.utc).timestamp()]
        self.quota=Quotas(self.database,self.root,clock=lambda:self.clock[0])
        self.ids=[self.database.create_tenant('Tenant A'),self.database.create_tenant('Tenant B')]
        for id in self.ids:
            with self.database.scoped(id) as tx:
                tx.insert('operators',dict(id='operator',email=f'test-{id}@example.org',password_hash='SYNTHETIC-unused-hash',
                    role='tenant_admin',created_at='2026-01-01',verified_at='2026-01-01'))
            self.quota.store(id).confirm('subject','Consenting test adult',{'seed_email':'test@example.org','city':'Example City'},True,True)

    def enqueue(self,id=1,**kwargs):return self.quota.enqueue(id,'operator','subject',{'budget':1},**kwargs)
    def claimed(self,id=1):self.enqueue(id);return self.quota.claim(id)

    def test_eleventh_free_scan_is_rejected_and_tenant_b_is_independent(self):
        for _ in range(10):self.enqueue()
        with self.assertRaises(QuotaExceeded) as error:self.enqueue()
        self.assertEqual(error.exception.code,'scan_quota_exhausted')
        self.assertEqual(self.quota.usage(1)['scans_used'],10)
        self.assertEqual(self.quota.usage(1)['queued'],10)
        self.assertEqual(self.quota.usage(2)['scans_used'],0)
        self.enqueue(2)

    def test_idempotent_retry_does_not_consume_a_second_scan(self):
        first=self.enqueue(idempotency_key='synthetic-operation-123')
        second=self.enqueue(idempotency_key='synthetic-operation-123')
        self.assertEqual(first['id'],second['id'])
        self.assertEqual(self.quota.usage(1)['scans_used'],1)
        with self.assertRaises(SubmissionConflict):
            self.quota.enqueue(1,'operator','subject',{'budget':2},idempotency_key='synthetic-operation-123')

    def test_two_instances_and_threads_cannot_overbook_free_concurrency(self):
        for _ in range(5):self.enqueue()
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(lambda _:self.quota.claim(1),range(6)))
        self.assertEqual(sum(value is not None for value in results),1)
        self.assertEqual(self.quota.usage(1)['running'],1)
        self.assertEqual(self.quota.usage(1)['queued'],4)

    def test_independent_processes_share_the_concurrency_limit(self):
        for _ in range(4):self.enqueue()
        script="from unincognito.quota import Quotas;from unincognito.tenant_db import Database;import sys,json;q=Quotas(Database.local(sys.argv[1]),sys.argv[1]);r=q.claim(1);print(json.dumps({'claimed':r is not None}))"
        def claim(_):
            result=subprocess.run([sys.executable,'-c',script,str(self.root)],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            return json.loads(result.stdout)['claimed']
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(claim,range(4)))
        self.assertEqual(sum(results),1)

    def test_pro_plan_allows_five_running_and_plan_changes_are_live(self):
        with self.database.engine.begin() as connection:connection.execute(tenants.update().where(tenants.c.id==1).values(plan='pro'))
        for _ in range(7):self.enqueue()
        self.assertEqual(sum(self.quota.claim(1) is not None for _ in range(7)),5)
        self.assertEqual(self.quota.usage(1)['scans_limit'],500)

    def test_month_rollover_starts_new_counters_without_deleting_history(self):
        job=self.claimed()
        self.quota.consume_request(1,'GET','https://example.org',job_id=job['id'],job_token=job['token'])
        self.clock[0]=datetime(2027,1,1,tzinfo=timezone.utc).timestamp()
        usage=self.quota.usage(1)
        self.assertEqual((usage['period'],usage['scans_used'],usage['requests_used']),('2027-01',0,0))
        self.enqueue()
        with self.database.scoped(1) as tx:periods=tx.select('usage_periods').mappings().all()
        self.assertEqual(len(periods),2)

    def test_expired_worker_cannot_send_or_overwrite_and_is_not_restarted(self):
        old=self.claimed();self.enqueue();self.clock[0]+=91
        new=self.quota.claim(1)
        self.assertNotEqual(new['id'],old['id'])
        self.assertEqual(self.quota.jobs(1,old['id'])['state'],'interrupted')
        with self.assertRaises(LeaseLost):self.quota.consume_request(1,'GET','https://example.org',job_id=old['id'],job_token=old['token'])
        with self.assertRaises(LeaseLost):self.quota.save_snapshot(1,old['id'],old['token'],{'state':'finished'})
        self.assertEqual(self.quota.usage(1)['requests_used'],0)

    def test_request_quota_blocks_before_an_extra_wire_call_and_failed_attempts_count(self):
        self.quota.limits=replace(self.quota.limits,plans={'free':Plan(10,1,3),'pro':Plan(500,5,100)})
        job=self.claimed();wire=[]
        net=Transport(self.root/'receipts',budget=20,max_attempts=3,
            before_request=lambda method,url:self.quota.consume_request(1,method,url,job_id=job['id'],job_token=job['token']))
        async def request(method,url,headers,body,timeout):
            wire.append(url);return (500 if len(wire)<3 else 200),{'content-type':'text/plain'},b'public body'
        async def run():
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request),patch('asyncio.sleep',new=AsyncMock()):
                first=await net.async_get('https://example.org/one',api=True)
                cached=await net.async_get('https://example.org/one',api=True)
                blocked=await net.async_get('https://example.org/two',api=True)
                return first,cached,blocked
        first,cached,blocked=asyncio.run(run())
        self.assertEqual(first.status,200);self.assertEqual(cached.body_hash,first.body_hash)
        self.assertEqual((len(wire),net.used,self.quota.usage(1)['requests_used']),(3,3,3))
        self.assertEqual(blocked.state,'budget_exhausted')
        self.assertEqual(classify({'state':blocked.state,'reason':blocked.note}),'budget_exhausted')

    def test_robots_and_redirects_are_counted_as_separate_requests(self):
        job=self.claimed();wire=[]
        net=Transport(self.root/'receipts',budget=10,
            before_request=lambda method,url:self.quota.consume_request(1,method,url,job_id=job['id'],job_token=job['token']))
        async def request(method,url,headers,body,timeout):
            wire.append(url)
            if url.endswith('/robots.txt'):return 200,{'content-type':'text/plain'},b'User-agent: *\nAllow: /'
            if url.endswith('/start'):return 302,{'location':'/end'},b''
            return 200,{'content-type':'text/html'},b'<p>public page</p>'
        async def run():
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request),patch('asyncio.sleep',new=AsyncMock()):
                return await net.async_get('https://example.org/start')
        result=asyncio.run(run())
        self.assertEqual(result.status,200)
        self.assertEqual((len(wire),net.used,self.quota.usage(1)['requests_used']),(3,3,3))

    def test_cross_tenant_lease_and_job_reads_are_rejected(self):
        job=self.claimed()
        self.assertIsNone(self.quota.jobs(2,job['id']))
        with self.assertRaises(LeaseLost):self.quota.require_lease(2,job['id'],job['token'])

    def test_changed_consent_fences_requests_and_owner_can_record_interruption(self):
        job=self.claimed()
        self.quota.store(1).confirm('subject','Changed consent',{'seed_email':'other@example.org'},True,True)
        with self.assertRaises(LeaseLost):self.quota.consume_request(1,'GET','https://example.org',job_id=job['id'],job_token=job['token'])
        self.quota.interrupt(1,job['id'],job['token'])
        self.assertEqual(self.quota.jobs(1,job['id'])['state'],'interrupted')
        self.assertEqual(self.quota.usage(1)['requests_used'],0)

    def test_worker_executes_actual_engine_and_persists_partial_graph(self):
        vault=KeyVault(self.database,b'm'*32);vault.put(1,'operator','tavily','tvly-synthetic-only-1234')
        factory=TenantEngines(self.database,vault,self.root,quotas=self.quota)
        original=factory.create;wire=[]
        def create(*args,**kwargs):
            engine=original(*args,**kwargs)
            async def request(method,url,headers,body,timeout):wire.append(url);return 404,{'content-type':'application/json'},b'{}'
            engine.net._request=request
            return engine
        worker=ScanWorkers(self.quota,factory);job=self.claimed()
        with patch.object(factory,'create',create),patch('unincognito.net.check_public'):
            worker.run_claimed(1,job)
        saved=self.quota.store(1).run(job['id'])
        self.assertEqual(self.quota.jobs(1,job['id'])['state'],'finished')
        self.assertEqual(self.quota.usage(1)['requests_used'],len(wire))
        self.assertEqual(len(wire),1)
        self.assertEqual(len(saved['graph']['nodes']),1)
        self.assertNotIn('tvly-synthetic-only-1234',json.dumps(saved))

    def test_parallel_request_reservations_cannot_exceed_remaining_budget(self):
        self.quota.limits=replace(self.quota.limits,plans={'free':Plan(10,1,1),'pro':Plan(500,5,100)})
        job=self.claimed()
        def reserve(_):
            try:
                self.quota.consume_request(1,'GET','https://example.org',job_id=job['id'],job_token=job['token'])
                return True
            except QuotaExceeded:return False
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(reserve,range(6)))
        self.assertEqual(sum(results),1)
        self.assertEqual(self.quota.usage(1)['requests_used'],1)

    def test_background_scheduler_drains_queued_jobs_and_stops_cleanly(self):
        vault=KeyVault(self.database,b'm'*32);vault.put(1,'operator','tavily','tvly-synthetic-only-1234')
        factory=TenantEngines(self.database,vault,self.root,quotas=self.quota);original=factory.create
        def create(*args,**kwargs):
            engine=original(*args,**kwargs)
            async def request(*args):return 404,{'content-type':'application/json'},b'{}'
            engine.net._request=request;return engine
        for _ in range(2):self.enqueue()
        worker=ScanWorkers(self.quota,factory)
        with patch.object(factory,'create',create),patch('unincognito.net.check_public'):
            worker.start()
            try:
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    if all(row['state']=='finished' for row in self.quota.jobs(1)):break
                    time.sleep(.05)
                else:self.fail('Background queue did not drain')
            finally:worker.stop()
        self.assertFalse(worker.thread.is_alive())
        self.assertEqual(self.quota.usage(1)['running'],0)


class QuotaHTTPTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.messages=[];self.clock=[datetime(2026,12,15,tzinfo=timezone.utc).timestamp()]
        self.app=create_app(self.database,b's'*32,master_key=b'm'*32,directory=self.root,origin='https://app.test',
            deliver=lambda *args:self.messages.append(args),quota_clock=lambda:self.clock[0],enable_workers=False)
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False);self.addCleanup(self.client.close)
        self.password='Synthetic test password 123!'
        def post(path,values):
            csrf=self.client.get('/auth/csrf').json()['csrf']
            return self.client.post(path,json=dict(values,csrf=csrf))
        self.post_auth=post
        self.assertEqual(post('/signup',dict(name='Example org',email='a@example.org',password=self.password)).status_code,202)
        post('/verify-email',{'token':self.messages[-1][2]})
        login=post('/login',dict(email='a@example.org',password=self.password));self.assertEqual(login.status_code,200)
        self.headers={'Authorization':'Bearer '+login.json()['access_token']}
        self.assertEqual(self.client.put('/api/settings/keys/tavily',json={'api_key':'tvly-synthetic-test-1234'},headers=self.headers).status_code,200)
        enrolled=self.client.post('/api/subjects',json=dict(name='Example Adult',email='test@example.org',context={'city':'Example City'},confirm_consent=True,adult=True),headers=self.headers)
        self.assertEqual(enrolled.status_code,201);self.subject=enrolled.json()['subject_id']

    def test_eleventh_scan_returns_http429_and_counts_are_visible(self):
        for _ in range(10):
            response=self.client.post('/api/scans',json={'subject_id':self.subject,'options':{'budget':1}},headers=self.headers)
            self.assertEqual(response.status_code,202)
        response=self.client.post('/api/scans',json={'subject_id':self.subject},headers=self.headers)
        self.assertEqual(response.status_code,429);self.assertEqual(response.json()['code'],'scan_quota_exhausted')
        self.assertIn('retry-after',response.headers)
        usage=self.client.get('/api/usage',headers=self.headers).json()
        self.assertEqual((usage['scans_used'],usage['queued'],usage['requests_used']),(10,10,0))

    def test_api_rate_limit_is_per_tenant_and_resets_in_next_window(self):
        self.app.state.quotas.limits=replace(self.app.state.quotas.limits,api_per_minute=2)
        self.clock[0]+=61
        self.assertEqual(self.client.get('/api/me',headers=self.headers).status_code,200)
        self.assertEqual(self.client.get('/api/me',headers=self.headers).status_code,200)
        response=self.client.get('/api/me',headers=self.headers)
        self.assertEqual(response.status_code,429);self.assertEqual(response.json()['code'],'api_rate_limited')
        self.clock[0]+=61;self.assertEqual(self.client.get('/api/me',headers=self.headers).status_code,200)

    def test_auth_rate_limit_stops_before_password_work(self):
        self.app.state.quotas.limits=replace(self.app.state.quotas.limits,auth_per_minute=2)
        self.clock[0]+=61
        auth=self.app.state.auth
        with patch.object(auth,'_password_work',wraps=auth._password_work) as work:
            for _ in range(2):self.assertEqual(self.post_auth('/login',dict(email='a@example.org',password='wrong password')).status_code,401)
            response=self.post_auth('/login',dict(email='a@example.org',password='wrong password'))
            self.assertEqual(response.status_code,429)
            self.assertEqual(work.call_count,2)

    def test_intake_requires_adult_consent_and_no_scan_is_created_on_failure(self):
        response=self.client.post('/api/subjects',json=dict(name='No consent',confirm_consent=False,adult=True),headers=self.headers)
        self.assertEqual(response.status_code,403)
        self.assertEqual(self.client.get('/api/scans',headers=self.headers).json(),[])

    def test_idempotency_header_reuses_job_without_double_charging(self):
        headers=dict(self.headers,**{'Idempotency-Key':'synthetic-client-operation-123'})
        first=self.client.post('/api/scans',json={'subject_id':self.subject},headers=headers)
        second=self.client.post('/api/scans',json={'subject_id':self.subject},headers=headers)
        self.assertEqual(first.status_code,202);self.assertEqual(first.json()['id'],second.json()['id'])
        self.assertEqual(self.client.get('/api/usage',headers=self.headers).json()['scans_used'],1)


if __name__=='__main__':unittest.main()

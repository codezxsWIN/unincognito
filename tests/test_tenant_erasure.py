import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import html
import json
import os
from pathlib import Path
import tempfile
import threading
import subprocess
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import event,select
from sqlalchemy.exc import OperationalError

from unincognito.auth import operator_logins
from unincognito.billing import BillingUnavailable,billing_customers
from unincognito.net import Response
from unincognito.saas import COOKIE,create_app
from unincognito.tenant_db import Database,TenantTransaction,TENANT_TABLES,tenants
from unincognito.tenant_erasure import deletion_log,ErasurePending


class TenantErasureTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.db=Database.local(self.root);self.addCleanup(self.db.engine.dispose)
        self.clock=[1800000000.0]
        self.app=create_app(self.db,b's'*32,directory=self.root,origin='https://app.test',master_key=b'm'*32,
                            quota_clock=lambda:self.clock[0],enable_workers=False)
        self.erasure=self.app.state.erasure;self.auth=self.app.state.auth;self.quota=self.app.state.quotas
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False);self.addCleanup(self.client.close)
        self.tokens={};self.principals={};self.operators={}
        for id,role in ((1,'platform_admin'),(2,'tenant_admin')):
            self.db.create_tenant('Synthetic tenant '+str(id),id=id)
            actor=self.auth.provision(id,'owner-'+str(id)+'@example.org','Synthetic erasure password 123!',role=role,verified=True)
            self.operators[id]=actor['operator_id']
            token=self.auth.login('owner-'+str(id)+'@example.org','Synthetic erasure password 123!')
            self.tokens[id]=token;self.principals[id]=self.auth.authenticate(token)
            self.quota.store(id).confirm('subject','Synthetic adult',{'seed_email':'subject@example.org'},True,True)

    def headers(self,id=2):return {'Authorization':'Bearer '+self.tokens[id]}

    def erase(self,id=2,immediate=False):return self.erasure.request(self.principals[id],id,str(id),immediate=immediate)

    def assert_purged(self,id):
        self.assertIsNone(self.db.tenant(id));self.assertFalse((self.root/'tenants'/str(id)).exists())
        with self.db.engine.connect() as connection:
            tx=TenantTransaction(self.db,connection,id)
            for name in TENANT_TABLES:
                with self.subTest(table=name):self.assertEqual(tx.select(name).all(),[])
            for table in (operator_logins,billing_customers):self.assertEqual(connection.execute(select(table).where(table.c.tenant_ref==id)).all(),[])

    def test_default_grace_revokes_sessions_interrupts_jobs_and_expires(self):
        job=self.quota.enqueue(2,self.operators[2],'subject',{'budget':1});self.quota.claim(2)
        private=self.root/'tenants'/'2'/'receipts';private.mkdir();(private/'body').write_text('Synthetic receipt')
        response=self.client.request('DELETE','/api/settings/account',headers=self.headers(),json={'confirmation':'2'})
        self.assertEqual(response.status_code,200,response.text);receipt=response.json()
        self.assertEqual(receipt['state'],'scheduled');self.assertEqual(self.erasure.grace_days,30)
        self.assertEqual(self.db.tenant(2)['status'],'deleted');self.assertTrue(private.exists())
        self.assertIn('Max-Age=0',response.headers['set-cookie'])
        self.assertEqual(self.client.get('/api/me',headers=self.headers()).status_code,401)
        with self.db.engine.connect() as connection:
            tx=TenantTransaction(self.db,connection,2)
            self.assertEqual(tx.select('scan_jobs',filters={'id':job['id']}).mappings().one()['state'],'interrupted')
            self.assertEqual(tx.select('auth_sessions').all(),[])
        self.clock[0]+=30*86400-1;self.assertEqual(self.erasure.reap_due()['completed'],[])
        self.clock[0]+=1;self.assertEqual(self.erasure.reap_due()['completed'],[receipt['deletion_receipt']])
        self.assert_purged(2);self.assertIsNotNone(self.db.tenant(1));self.assertEqual(self.erasure.reap_due()['completed'],[])
        with self.db.engine.connect() as connection:rows=connection.execute(select(deletion_log)).mappings().all()
        self.assertEqual(len(rows),1);self.assertEqual(set(rows[0]),{'id','action','created_at','mode'})
        self.assertEqual(rows[0]['mode'],'scheduled')

    def test_native_form_needs_csrf_and_typed_confirmation_then_clears_cookies(self):
        self.client.cookies.set(COOKIE,self.tokens[2],domain='app.test',path='/')
        form=self.client.get('/settings/account');self.assertEqual(form.status_code,200);self.assertIn('30 days',form.text)
        self.assertEqual(self.client.post('/settings/account',data={'confirmation':'2'}).status_code,403)
        csrf=self.auth.csrf(self.tokens[2])
        self.assertEqual(self.client.post('/settings/account',data={'confirmation':'wrong','csrf':csrf}).status_code,400)
        response=self.client.post('/settings/account',data={'confirmation':'2','csrf':csrf,'immediate':'on'})
        self.assertEqual(response.status_code,200,response.text);self.assertIn('"state": "erased"',html.unescape(response.text))
        self.assertNotIn(COOKIE,self.client.cookies);self.assert_purged(2)

    def test_strict_immediate_boolean_and_current_operator_role(self):
        self.assertEqual(self.client.request('DELETE','/api/settings/account',headers=self.headers(),json={'confirmation':'2','immediate':'false'}).status_code,400)
        with self.db.scoped(2) as tx:tx.update('operators',{'role':'operator'},{'id':self.operators[2]})
        self.client.cookies.set(COOKIE,self.tokens[2],domain='app.test',path='/')
        for path in ('/api/settings/account','/settings/account'):
            self.assertEqual(self.client.get(path,headers=self.headers()).status_code,403)
        self.assertEqual(self.client.request('DELETE','/api/settings/account',headers=self.headers(),json={'confirmation':'2','immediate':True}).status_code,403)
        self.assertEqual(self.db.tenant(2)['status'],'active')

    def test_platform_admin_can_expedite_an_existing_scheduled_erasure(self):
        receipt=self.erase()
        result=self.erasure.request(self.principals[1],2,'2',immediate=True)
        self.assertTrue(result['deleted']);self.assertEqual(result['deletion_receipt'],receipt['deletion_receipt']);self.assert_purged(2)

    def test_reaper_finishing_between_tombstone_and_response_still_returns_receipt(self):
        finalize=self.erasure.finalize
        def other_process(id):finalize(id);return None
        with patch.object(self.erasure,'finalize',side_effect=other_process):result=self.erase(immediate=True)
        self.assertTrue(result['deleted']);self.assertEqual(result['state'],'erased');self.assertTrue(result['deletion_receipt']);self.assert_purged(2)

    def test_failed_paid_cancellation_does_not_disable_or_delete_anything(self):
        with patch.object(self.app.state.billing,'cancel_for_erasure',side_effect=BillingUnavailable('Synthetic unavailable')):
            response=self.client.request('DELETE','/api/settings/account',headers=self.headers(),json={'confirmation':'2','immediate':True})
        self.assertEqual(response.status_code,503);self.assertEqual(self.db.tenant(2)['status'],'active')
        self.assertEqual(self.client.get('/api/me',headers=self.headers()).status_code,200)
        with self.db.scoped(2) as tx:self.assertEqual(tx.select('erasure_requests').all(),[])

    def test_filesystem_failure_is_pending_and_one_tenant_does_not_starve_another(self):
        self.erase(1);self.erase(2);self.clock[0]+=30*86400
        remove=self.erasure._remove
        def fail_one(path,parent):
            if path.name=='1':raise PermissionError('Private path must never be logged')
            return remove(path,parent)
        with patch.object(self.erasure,'_remove',side_effect=fail_one):
            with self.assertLogs('unincognito.tenant_erasure',level='WARNING') as logs:result=self.app.state.erasure_maintenance.tick()
        self.assertEqual(len(result['completed']),1);self.assertEqual(result['pending'],1);self.assertEqual(result['errors'],['PermissionError'])
        self.assertNotIn('Private path',''.join(logs.output));self.assert_purged(2)
        self.assertEqual(self.db.tenant(1)['status'],'deleted')
        self.assertEqual(len(self.erasure.reap_due()['completed']),1);self.assert_purged(1)

    def test_immediate_database_failure_retains_tombstone_and_retries_after_rollback(self):
        def failure(connection,clause,*args):
            if getattr(clause,'is_delete',False) and clause.table is tenants:
                raise OperationalError('Synthetic statement containing private data',{},Exception('Synthetic outage'))
        event.listen(self.db.engine,'before_execute',failure)
        try:
            response=self.client.request('DELETE','/api/settings/account',headers=self.headers(),json={'confirmation':'2','immediate':True})
        finally:event.remove(self.db.engine,'before_execute',failure)
        self.assertEqual(response.status_code,503,response.text);self.assertEqual(response.json()['state'],'pending_retry')
        self.assertNotIn('private',response.text);self.assertEqual(self.db.tenant(2)['status'],'deleted')
        self.assertEqual(self.client.get('/api/me',headers=self.headers()).status_code,401)
        self.assertEqual(self.erasure.reap_due()['completed'],[response.json()['deletion_receipt']]);self.assert_purged(2)

    def test_symlink_boundary_blocks_erasure_and_preserves_external_directory(self):
        folder=self.root/'outside';folder.mkdir();secret=folder/'retain.txt';secret.write_text('Synthetic external file')
        tenant=self.root/'tenants'/'2'
        # Remove the empty fixture directory only, then use an actual OS link.
        tenant.rmdir()
        try:tenant.symlink_to(folder,target_is_directory=True)
        except OSError as exc:
            if os.name!='nt':raise
            # Windows junctions need no elevation and exercise the same escape.
            result=subprocess.run(['cmd','/c','mklink','/J',str(tenant),str(folder)],capture_output=True)
            self.assertEqual(result.returncode,0,'Cannot create test junction: '+type(exc).__name__)
        try:
            with self.assertRaises(ErasurePending):self.erase(immediate=True)
            self.assertEqual(secret.read_text(),'Synthetic external file');self.assertEqual(self.db.tenant(2)['status'],'deleted')
            self.assertEqual(self.erasure.reap_due()['errors'],['ValueError'])
        finally:
            if tenant.is_junction():tenant.rmdir()
            else:tenant.unlink()
        self.assertEqual(len(self.erasure.reap_due()['completed']),1);self.assert_purged(2)

    def test_migrated_tenant_removes_managed_legacy_sources_and_auth_email_buckets(self):
        with self.db.scoped(1) as tx:tx.insert('legacy_imports',dict(source_id='a'*64,source_sha256='b'*64,record='{}'))
        for name in ('unincognito.sqlite3','unincognito.sqlite3-wal','unincognito.sqlite3-shm'):(self.root/name).write_text('Synthetic original')
        for name in ('receipts','email-receipts'):
            (self.root/name).mkdir();(self.root/name/'body').write_text('Synthetic legacy body')
        external=self.root/'operator-backup';external.mkdir();(external/'retain').write_text('Operator backup')
        self.quota.auth_request(b's'*32,'192.0.2.1','owner-1@example.org')
        self.erase(1,immediate=True);self.assert_purged(1)
        for name in ('unincognito.sqlite3','unincognito.sqlite3-wal','unincognito.sqlite3-shm','receipts','email-receipts'):self.assertFalse((self.root/name).exists())
        self.assertTrue((external/'retain').exists())
        from unincognito.quota import auth_rate_windows
        bucket=hmac.new(b's'*32,b'email:owner-1@example.org',hashlib.sha256).hexdigest()
        with self.db.engine.connect() as connection:self.assertEqual(connection.execute(select(auth_rate_windows).where(auth_rate_windows.c.bucket==bucket)).all(),[])

    def engine(self):
        self.app.state.vault.put(2,self.operators[2],'tavily','tvly-synthetic-erasure-1234')
        self.quota.enqueue(2,self.operators[2],'subject',{'budget':1});job=self.quota.claim(2)
        return self.app.state.engines.create(2,self.operators[2],'subject',job_id=job['id'],job_token=job['token'],budget=1)

    def test_inflight_response_cannot_recreate_receipts_after_erasure(self):
        engine=self.engine();started=threading.Event();release=threading.Event()
        async def request(*args):
            started.set();await asyncio.to_thread(release.wait,5)
            return 200,{'content-type':'application/json'},b'{"login":"synthetic"}'
        with patch('unincognito.net.check_public'),patch.object(engine.net,'_request',side_effect=request):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(asyncio.run,engine.net.async_get('https://api.github.com/users/synthetic',api=True))
                try:
                    self.assertTrue(started.wait(5));self.erase(immediate=True)
                finally:release.set()
                with self.assertRaises(PermissionError):future.result(timeout=5)
        self.assert_purged(2)
        with self.assertRaises(PermissionError):engine.net.remember_cooldown('api.github.com',30)
        with self.assertRaises(PermissionError):self.quota.store(2)
        with self.assertRaises(PermissionError):self.app.state.engines.create(2,self.operators[2],'subject',mode='offline')
        self.assertFalse((self.root/'tenants'/'2').exists())

    def test_delete_waits_for_authorized_write_then_removes_it(self):
        engine=self.engine();entered=threading.Event();release=threading.Event();finished=threading.Event();put=engine.net._put
        def delayed(response):entered.set();release.wait(5);put(response)
        def erase():
            try:return self.erase(immediate=True)
            finally:finished.set()
        with patch.object(engine.net,'_put',side_effect=delayed),ThreadPoolExecutor(max_workers=2) as pool:
            write=pool.submit(engine.net.put,Response('https://example.org/',200,'Synthetic body',{},'2026-12-01','ok',''))
            self.assertTrue(entered.wait(5));deletion=pool.submit(erase)
            try:self.assertFalse(finished.wait(.1),'Erasure must wait for the write lock')
            finally:release.set()
            write.result(timeout=5);self.assertTrue(deletion.result(timeout=5)['deleted'])
        self.assert_purged(2)

    def test_lifespan_runs_erasure_even_without_key_vault_and_stops_thread(self):
        # Workers may be absent, but due erasure must still be processed.
        with patch.dict(os.environ,{'APP_ENV':'test','MASTER_ENCRYPTION_KEY':''}):
            app=create_app(self.db,b's'*32,directory=self.root,origin='https://app.test',enable_workers=True)
        self.assertIsNone(app.state.workers)
        seen=threading.Event()
        def reap():seen.set();return {'completed':[],'pending':0,'errors':[]}
        with patch.object(app.state.erasure,'reap_due',side_effect=reap):
            with TestClient(app,base_url='https://app.test'):self.assertTrue(seen.wait(5));self.assertTrue(app.state.erasure_maintenance.thread.is_alive())
        self.assertFalse(app.state.erasure_maintenance.thread.is_alive())


if __name__=='__main__':unittest.main()

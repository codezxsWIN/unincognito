import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from unincognito import audit
from unincognito.auth import AuthService,AuthenticationError
from unincognito.quota import Quotas,LeaseLost
from unincognito.scan_jobs import ScanWorkers
from unincognito.saas import create_app
from unincognito.tenant_db import Database
from unincognito.tenant_keys import KeyVault,TenantEngines


class AuditTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.clock=[1900000000.0];self.quota=Quotas(self.database,self.root,clock=lambda:self.clock[0])
        for suffix in ('a','b'):
            tenant=self.database.create_tenant('Synthetic tenant '+suffix)
            with self.database.scoped(tenant) as tx:
                tx.insert('operators',dict(id='operator-'+suffix,email=suffix+'@example.org',password_hash='unused-synthetic-hash',
                    role='tenant_admin',created_at='2026-01-01',verified_at='2026-01-01'))
            subject=self.quota.store(tenant).confirm('subject','Synthetic adult',{'seed_email':'synthetic@example.org','city':'Example City'},True,True)
            self.quota.store(tenant).save_run('saved','subject',dict(subject_id='anonymized-subject',mode='live',state='partial',
                consent_sha256=subject['consent_sha256'],graph={'nodes':[],'edges':[]},evidence=[]))

    def rows(self,tenant=1,action=None):
        with self.database.scoped(tenant) as tx:
            return [dict(row) for row in tx.select('audit_events',filters={'action':action} if action else {}).mappings()]

    def enqueue(self):return self.quota.enqueue(1,'operator-a','subject',{'budget':1},idempotency_key='audit-test-idempotency')

    def test_scan_queue_start_completion_are_exactly_once_and_owned(self):
        self.enqueue();self.enqueue();job=self.quota.claim(1)
        self.assertIsNone(self.quota.claim(1))
        self.quota.finish(1,job['id'],job['token'],{'state':'partial'})
        with self.assertRaises(LeaseLost):self.quota.finish(1,job['id'],job['token'],{})
        self.quota.interrupt(1,job['id'],job['token'])
        rows=self.rows();self.assertCountEqual([row['action'] for row in rows],['scan_queued','scan_started','scan_completed'])
        self.assertTrue(all(row['tenant_id']==1 and row['operator_id']=='operator-a' for row in rows))
        self.assertTrue(all(row['target_ref']==audit.reference('investigation',job['id']) for row in rows))
        self.assertEqual(self.rows(2),[])

    def test_expired_and_revoked_workers_emit_one_terminal_event(self):
        self.enqueue();job=self.quota.claim(1);self.clock[0]+=91
        self.assertIsNone(self.quota.claim(1));self.assertIsNone(self.quota.claim(1))
        self.quota.interrupt(1,job['id'],job['token'])
        self.assertEqual(len(self.rows(action='scan_completed')),1)
        self.assertEqual(json.loads(self.rows(action='scan_completed')[0]['metadata'])['state'],'interrupted')

    def test_worker_interruption_is_idempotent_even_after_consent_revocation(self):
        self.enqueue();job=self.quota.claim(1);self.quota.store(1).revoke('subject')
        self.quota.interrupt(1,job['id'],job['token']);self.quota.interrupt(1,job['id'],job['token'])
        self.assertEqual(len(self.rows(action='scan_completed')),1)

    def test_audit_failure_rolls_back_scan_admission_claim_and_completion(self):
        with patch('unincognito.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.enqueue()
        self.assertEqual(self.quota.usage(1)['scans_used'],0);self.assertEqual(self.quota.jobs(1),[])
        self.enqueue()
        with patch('unincognito.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.quota.claim(1)
        self.assertEqual(self.quota.jobs(1)[0]['state'],'queued')
        job=self.quota.claim(1)
        with patch('unincognito.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.quota.finish(1,job['id'],job['token'],{'state':'finished'})
        self.assertEqual(self.quota.jobs(1)[0]['state'],'running')
        self.assertEqual(self.quota.store(1).run(job['id'])['state'],'queued')
        self.assertEqual(self.rows(action='scan_completed'),[])

    def test_export_uses_persisted_subject_fk_and_audits_once(self):
        content=self.quota.store(1).export_run('saved','operator-a')
        self.assertEqual(json.loads(content)['subject_id'],'anonymized-subject')
        rows=self.rows(action='export_downloaded');self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['target_ref'],audit.reference('investigation','saved'))
        self.assertEqual(json.loads(rows[0]['metadata']),{'export_format':'json','count':len(content)})
        self.assertIsNone(self.quota.store(2).export_run('missing','operator-b'))
        self.assertEqual(self.rows(2),[])

    def test_revoked_and_replaced_consent_prevent_export_without_a_receipt(self):
        self.quota.store(1).revoke('subject')
        with self.assertRaises(PermissionError):self.quota.store(1).export_run('saved','operator-a')
        self.quota.store(1).confirm('subject','Replacement consent',{},True,True)
        with self.assertRaises(PermissionError):self.quota.store(1).export_run('saved','operator-a')
        self.assertEqual(self.rows(),[])

    def test_export_is_not_returned_when_audit_transaction_fails(self):
        with patch('unincognito.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.quota.store(1).export_run('saved','operator-a')
        self.assertEqual(self.rows(),[])

    def test_login_audit_is_atomic_and_failed_login_adds_no_success_event(self):
        messages=[];auth=AuthService(self.database,b'x'*32,deliver=lambda *args:messages.append(args))
        auth.signup('Synthetic operator','login@example.org','Synthetic password 123!');auth.verify(messages[-1][2])
        with patch('unincognito.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):auth.login('login@example.org','Synthetic password 123!')
        with self.database.scoped(3) as tx:self.assertEqual(tx.select('auth_sessions').all(),[])
        token=auth.login('login@example.org','Synthetic password 123!')
        self.assertEqual(len(self.rows(3,'login')),1)
        with self.assertRaises(AuthenticationError):auth.login('login@example.org','Wrong password')
        self.assertEqual(len(self.rows(3,'login')),1)
        principal=auth.authenticate(token);auth.logout(principal);auth.logout(principal)
        self.assertEqual(len(self.rows(3,'logout')),1)
        auth.request_reset('login@example.org');auth.reset(messages[-1][2],'Replacement password 456!')
        self.assertEqual(len(self.rows(3,'password_reset')),1)
        self.assertNotIn('login@example.org',json.dumps(self.rows(3)))

    def test_request_context_survives_background_key_read_without_private_headers(self):
        vault=KeyVault(self.database,b'k'*32);vault.put(1,'operator-a','tavily','tvly-synthetic-audit-key')
        context=audit.request_context(b's'*32,'192.0.2.12','Mozilla/5.0 Chrome/123 private@example.org secret-query')
        with audit.using(context):self.enqueue()
        self.assertEqual(audit.current_context(),{})
        job=self.quota.claim(1);self.assertEqual(job['audit'],context)
        self.assertNotIn('_audit',job['options'])
        workers=ScanWorkers(self.quota,TenantEngines(self.database,vault,self.root,quotas=self.quota))
        async def request(*args):return 404,{'content-type':'text/plain'},b'Not found'
        with patch('unincognito.net.Transport._request',side_effect=request):workers.run_claimed(1,job)
        self.assertEqual(self.quota.jobs(1,job['id'])['state'],'finished')
        rows=[row for row in self.rows() if row['action']!='key_rotated']
        self.assertCountEqual([row['action'] for row in rows],['scan_queued','scan_started','scan_completed','key_read'])
        self.assertTrue(all(row['ip']==context['ip'] and row['user_agent']=='Chrome' for row in rows))
        for secret in ('192.0.2.12','private@example.org','secret-query','tvly-synthetic-audit-key','synthetic@example.org'):
            self.assertNotIn(secret,json.dumps(rows))

    def test_metadata_and_refs_reject_values_that_could_carry_secrets(self):
        with self.database.scoped(1) as tx:
            for metadata in ({'api_key':'secret'},{'purpose':'secret'},{'provider':'secret'},{'count':'secret'},{'plan':['secret']}):
                with self.subTest(metadata=metadata),self.assertRaises(ValueError):
                    audit.record(tx,'operator-a','key_read','provider:tavily',metadata=metadata)
            for values in ({'target_ref':'person@example.org'},{'ip':'192.0.2.1'},{'user_agent':'Secret raw header'}):
                kwargs=dict(target_ref='provider:tavily');kwargs.update(values)
                with self.subTest(values=values),self.assertRaises(ValueError):audit.record(tx,'operator-a','key_read',**kwargs)
            with self.assertRaises(PermissionError):audit.record(tx,'operator-b','login',audit.reference('operator','operator-b'))
        self.assertEqual(self.rows(),[])

    def test_admin_log_is_tenant_scoped_paginated_and_rejects_foreign_cursor(self):
        for _ in range(5):self.quota.store(1).export_run('saved','operator-a')
        self.quota.store(2).export_run('saved','operator-b')
        seen=[];cursor=None
        while True:
            page=audit.events(self.database,1,'operator-a',limit=2,before=cursor)
            seen.extend(page['events']);cursor=page['next_cursor']
            if not cursor:break
        self.assertEqual(len(seen),5);self.assertEqual(len({row['id'] for row in seen}),5)
        self.assertTrue(all(row['tenant_id']==1 for row in seen))
        with self.assertRaises(ValueError):audit.events(self.database,2,'operator-b',before=seen[0]['id'])
        with self.database.scoped(1) as tx:tx.update('operators',{'role':'operator'},{'id':'operator-a'})
        with self.assertRaises(PermissionError):audit.events(self.database,1,'operator-a')


class AuditHTTPTests(unittest.TestCase):
    def test_http_login_export_and_audit_view_have_correct_context_and_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            database=Database.local(folder);self.addCleanup(database.engine.dispose);messages=[]
            app=create_app(database,b's'*32,directory=folder,origin='https://app.test',master_key=b'm'*32,
                deliver=lambda *args:messages.append(args),enable_workers=False)
            with TestClient(app,base_url='https://app.test',headers={'User-Agent':'Firefox/123 private@example.org'}) as client:
                def post(path,values):
                    csrf=client.get('/auth/csrf').json()['csrf'];return client.post(path,json=dict(values,csrf=csrf),follow_redirects=False)
                credentials=dict(email='operator@example.org',password='Synthetic password 123!')
                self.assertEqual(post('/signup',dict(credentials,name='Synthetic tenant')).status_code,202)
                self.assertEqual(post('/verify-email',{'token':messages[-1][2]}).status_code,303)
                login=post('/login',credentials);self.assertEqual(login.status_code,200)
                headers={'Authorization':'Bearer '+login.json()['access_token']}
                store=app.state.quotas.store(1);subject=store.confirm('real-fk','Adult',{},True,True)
                store.save_run('saved','real-fk',dict(subject_id='anonymized-fk',mode='live',state='partial',consent_sha256=subject['consent_sha256']))
                exported=client.get('/api/investigations/saved/export',headers=headers)
                self.assertEqual(exported.status_code,200);self.assertEqual(exported.json()['subject_id'],'anonymized-fk')
                response=client.get('/api/audit',headers=headers);self.assertEqual(response.status_code,200)
                rows=response.json()['events'];self.assertCountEqual([row['action'] for row in rows],['login','export_downloaded'])
                self.assertTrue(all(len(row['ip'])==64 and row['user_agent']=='Firefox' for row in rows))
                self.assertNotIn('operator@example.org',response.text);self.assertNotIn('private@example.org',response.text)
                self.assertEqual(client.get('/settings/audit').status_code,200)
                self.assertEqual(client.get('/api/audit').status_code,401)
                store.revoke('real-fk')
                self.assertEqual(client.get('/api/investigations/saved/export',headers=headers).status_code,403)
                self.assertEqual(len(client.get('/api/audit',headers=headers).json()['events']),2)
                with database.scoped(1) as tx:tx.update('operators',{'role':'operator'},{'id':rows[0]['operator_id']})
                self.assertEqual(client.get('/api/audit',headers=headers).status_code,403)
                self.assertEqual(client.get('/settings/audit').status_code,403)


if __name__=='__main__':unittest.main()

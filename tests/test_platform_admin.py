import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import select

from unincognito.auth import AuthenticationError,operator_logins
from unincognito.billing import billing_customers
from unincognito.saas import create_app
from unincognito.quota import LeaseLost
from unincognito.tenant_db import Database,TenantTransaction,TENANT_TABLES
from unincognito.tenant_erasure import deletion_log


class PlatformAdminTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.app=create_app(self.database,b's'*32,directory=self.root,origin='https://app.test',master_key=b'm'*32,enable_workers=False)
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False);self.addCleanup(self.client.close)
        self.tokens={};self.operators={}
        for id,role in ((1,'platform_admin'),(2,'tenant_admin')):
            self.database.create_tenant('Synthetic tenant '+str(id),id=id)
            actor=self.app.state.auth.provision(id,'owner-'+str(id)+'@example.org','Synthetic admin password 123!',role=role,verified=True)
            self.tokens[id]=self.app.state.auth.login('owner-'+str(id)+'@example.org','Synthetic admin password 123!');self.operators[id]=actor['operator_id']
            store=self.app.state.quotas.store(id);subject=store.confirm('s','Synthetic adult',{},True,True)
            store.save_run('saved','s',dict(subject_id='anonymized',state='partial',mode='live',consent_sha256=subject['consent_sha256'],
                graph={'nodes':[{'url':'https://published.example.org/'+str(id)}],'edges':[]},evidence=[{'quote':'Synthetic evidence'}]))

    def headers(self,id=1):return {'Authorization':'Bearer '+self.tokens[id]}

    def test_only_platform_admin_can_list_manage_or_read_all_audit(self):
        for path in ('/api/admin/tenants','/api/admin/audit'):
            self.assertEqual(self.client.get(path,headers=self.headers(2)).status_code,403)
            self.assertEqual(self.client.get(path,headers=self.headers()).status_code,200)
        response=self.client.post('/api/admin/tenants/1/status',headers=self.headers(2),json={'status':'suspended','role':'platform_admin'})
        self.assertEqual(response.status_code,403);self.assertEqual(self.database.tenant(1)['status'],'active')
        self.assertEqual(self.client.request('DELETE','/api/admin/tenants/1',headers=self.headers(2),json={'confirmation':'1'}).status_code,403)

    def test_tenant_and_global_audit_pages_have_explicit_cursors(self):
        first=self.client.get('/api/admin/tenants',params={'limit':1},headers=self.headers()).json()
        self.assertEqual([row['id'] for row in first['tenants']],[1]);self.assertEqual(first['next_after'],1)
        second=self.client.get('/api/admin/tenants',params={'after':first['next_after'],'limit':1},headers=self.headers()).json()
        self.assertEqual([row['id'] for row in second['tenants']],[2]);self.assertIsNone(second['next_after'])
        all_rows=[];before=None
        while True:
            result=self.client.get('/api/admin/audit',params={'limit':1,**({'before':before} if before else {})},headers=self.headers()).json()
            all_rows.extend(result['events']);before=result['next_cursor']
            if not before:break
        self.assertEqual(len({row['id'] for row in all_rows}),len(all_rows));self.assertEqual({row['tenant_id'] for row in all_rows},{1,2})
        own=self.client.get('/api/audit',headers=self.headers(2)).json()['events'];self.assertTrue(all(row['tenant_id']==2 for row in own))

    def test_suspend_interrupts_jobs_fences_leases_and_revokes_sessions_on_resume(self):
        quota=self.app.state.quotas
        queued=quota.enqueue(2,self.operators[2],'s',{'budget':1});running=quota.claim(2)
        self.assertEqual(queued['id'],running['id'])
        response=self.client.post('/api/admin/tenants/2/status',headers=self.headers(),json={'status':'suspended'})
        self.assertEqual(response.status_code,200);self.assertEqual(self.client.get('/api/me',headers=self.headers(2)).status_code,401)
        self.assertEqual(self.client.post('/api/admin/tenants/2/status',headers=self.headers(),json={'status':'active'}).status_code,200)
        self.assertEqual(self.client.get('/api/me',headers=self.headers(2)).status_code,401)
        self.assertEqual(quota.jobs(2,queued['id'])['state'],'interrupted')
        with self.database.scoped(2) as tx:
            events=tx.select('audit_events',filters={'action':'scan_completed'}).mappings().all()
        self.assertEqual(len(events),1)
        with self.assertRaises(LeaseLost):quota.require_lease(2,running['id'],running['token'])
        self.assertEqual(self.client.get('/api/me',headers=self.headers()).status_code,200)

    def test_confirmed_delete_purges_owned_tables_and_private_files_but_keeps_other_tenant(self):
        private=self.root/'tenants'/'2'/'receipts'/'bodies';private.mkdir(parents=True);(private/'synthetic').write_text('Synthetic private receipt')
        self.app.state.vault.put(2,self.operators[2],'tavily','tvly-synthetic-admin-1234')
        before=self.app.state.quotas.store(1).run('saved')
        self.assertEqual(self.client.request('DELETE','/api/admin/tenants/2',headers=self.headers(),json={'confirmation':'wrong'}).status_code,400)
        response=self.client.request('DELETE','/api/admin/tenants/2',headers=self.headers(),json={'confirmation':'2'})
        self.assertEqual(response.status_code,200,response.text);self.assertTrue(response.json()['deleted'])
        self.assertIsNone(self.database.tenant(2));self.assertFalse((self.root/'tenants'/'2').exists())
        self.assertEqual(self.app.state.quotas.store(1).run('saved'),before)
        with self.database.engine.connect() as connection:
            scope=TenantTransaction(self.database,connection,2)
            for name in TENANT_TABLES:
                with self.subTest(table=name):self.assertEqual(scope.select(name).all(),[])
            self.assertEqual(connection.execute(select(operator_logins).where(operator_logins.c.tenant_ref==2)).all(),[])
            self.assertEqual(connection.execute(select(billing_customers).where(billing_customers.c.tenant_ref==2)).all(),[])
            receipts=connection.execute(select(deletion_log)).mappings().all()
        self.assertEqual(len(receipts),1);self.assertEqual(set(receipts[0]),{'id','action','created_at','mode'})
        self.assertEqual(receipts[0]['action'],'tenant_deleted');self.assertEqual(receipts[0]['id'],response.json()['deletion_receipt'])
        self.assertEqual(self.client.get('/api/me',headers=self.headers(2)).status_code,401)

    def test_current_database_role_is_rechecked_before_privileged_action(self):
        with self.database.scoped(1) as tx:tx.update('operators',{'role':'tenant_admin'},{'id':self.operators[1]})
        self.assertEqual(self.client.post('/api/admin/tenants/2/status',headers=self.headers(),json={'status':'suspended'}).status_code,403)
        self.assertEqual(self.database.tenant(2)['status'],'active')


if __name__=='__main__':unittest.main()

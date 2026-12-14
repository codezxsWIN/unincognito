import csv
import io
import json
import os
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from unincognito.auth import AuthService
from unincognito.cli import main
from unincognito.findings import csv_download
from unincognito.saas import create_app
from unincognito.tenant_db import Database


class WorkspaceHTTPTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose);self.messages=[]
        self.app=create_app(self.database,b's'*32,master_key=b'm'*32,directory=self.root,origin='https://app.test',enable_workers=False,
            deliver=lambda *args:self.messages.append(args))
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False);self.addCleanup(self.client.close)

    def post(self,path,values):
        csrf=self.client.get('/auth/csrf').json()['csrf'];return self.client.post(path,json=dict(values,csrf=csrf))

    def login(self):
        self.post('/signup',dict(name='UI test workspace',email='operator@example.org',password='Synthetic password 123!'))
        self.post('/verify-email',{'token':self.messages[-1][2]})
        return self.post('/login',dict(email='operator@example.org',password='Synthetic password 123!')).json()

    def test_browser_bootstrap_requires_cookie_csrf_and_preserves_api_bearer_boundary(self):
        self.assertEqual(self.client.get('/auth/session').status_code,303)
        self.assertEqual(self.client.post('/auth/token',json={}).status_code,303)
        credentials=self.login();session=self.client.get('/auth/session').json()
        self.assertEqual(session,{'csrf':credentials['csrf']})
        self.assertEqual(self.client.post('/auth/token',json={}).status_code,403)
        self.assertEqual(self.client.post('/auth/token',json={},headers={'X-CSRF-Token':session['csrf'],'Origin':'https://other.test'}).status_code,403)
        token=self.client.post('/auth/token',json={},headers={'X-CSRF-Token':session['csrf']}).json()['access_token']
        self.assertEqual(self.client.get('/api/me').status_code,401)
        me=self.client.get('/api/me',headers={'Authorization':'Bearer '+token}).json()
        self.assertEqual(me['tenant_name'],'UI test workspace');self.assertEqual(me['role'],'tenant_admin')

    def test_landing_auth_and_scoped_dashboard_serve_local_assets_and_center_graph(self):
        landing=self.client.get('/');self.assertEqual(landing.status_code,200);self.assertIn('Illustrative graph',landing.text)
        for asset in ('saas.css','saas.js','tenant-graph.js'):
            response=self.client.get('/assets/'+asset);self.assertEqual(response.status_code,200);self.assertIn('nosniff',response.headers['x-content-type-options'])
        self.assertEqual(self.client.get('/app').status_code,303);self.login()
        page=self.client.get('/app');self.assertEqual(page.status_code,200)
        for id in ('account-graph','inspector','new-scan-form','findings-tables','key-settings','billing-settings','audit-table'):
            self.assertIn('id="'+id+'"',page.text)
        self.assertNotIn('access_token',page.text);self.assertNotIn('operator@example.org',page.text)

    def test_native_signup_displays_verification_instructions(self):
        csrf=self.client.get('/auth/csrf').json()['csrf']
        self.assertEqual(self.client.get('/signup').headers['referrer-policy'],'strict-origin')
        response=self.client.post('/signup',data=dict(name='Native form',email='native@example.org',password='Synthetic password 123!',csrf=csrf))
        self.assertEqual(response.status_code,200);self.assertIn('Check your email',response.text);self.assertIn('text/html',response.headers['content-type'])

    def test_favicon_and_other_auth_forms_do_not_invalidate_an_open_signup(self):
        response=self.client.get('/signup');csrf=re.search('name="csrf" value="([^"]+)"',response.text)[1]
        self.assertEqual(self.client.get('/favicon.ico').status_code,204)
        self.client.get('/login');self.client.get('/forgot-password')
        self.assertEqual(self.client.get('/auth/csrf').json()['csrf'],csrf)
        response=self.client.post('/signup',data=dict(name='Open signup tab',email='tab@example.org',password='Synthetic password 123!',csrf=csrf),headers={'Origin':'https://app.test'})
        self.assertEqual(response.status_code,200)

    def test_filtered_csv_is_scoped_audited_and_spreadsheet_safe(self):
        login=self.login();headers={'Authorization':'Bearer '+login['access_token']};store=self.app.state.quotas.store(1)
        subject=store.confirm('subject','Synthetic adult',{},True,True)
        rows=[{'method':'public_web_search','type':'email_in_public_page','quote':'=SUM(1,2) branch','source_url':'https://published.example/about'},
              {'method':'gravatar','type':'gravatar_not_found','quote':'Unrelated row'}]
        store.save_run('saved','subject',dict(subject_id='anonymized',mode='live',state='partial',consent_sha256=subject['consent_sha256'],email_discovery_evidence=rows))
        response=self.client.get('/api/investigations/saved/export',params={'format':'csv','table':'email_evidence','q':'branch'},headers=headers)
        self.assertEqual(response.status_code,200);parsed=list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(parsed),1);self.assertEqual(parsed[0]['quote'],"'=SUM(1,2) branch")
        with self.database.scoped(1) as tx:events=tx.select('audit_events',filters={'action':'export_downloaded'}).mappings().all()
        self.assertEqual(len(events),1);self.assertEqual(json.loads(events[0]['metadata'])['export_format'],'csv')
        self.assertEqual(self.client.get('/api/investigations/saved/export',params={'format':'csv','table':'unknown'},headers=headers).status_code,400)
        store.revoke('subject')
        self.assertEqual(self.client.get('/api/investigations/saved/export',params={'format':'csv'},headers=headers).status_code,403)

    def test_history_pagination_reaches_more_than_100_runs_including_timestamp_ties(self):
        login=self.login();headers={'Authorization':'Bearer '+login['access_token']};store=self.app.state.quotas.store(1)
        store.confirm('s','Synthetic adult',{},True,True)
        for number in range(105):store.save_run('run'+str(number).zfill(3),'s',{'state':'partial'})
        with store.connect() as tx:tx.update('investigations',{'created_at':'2026-01-01T00:00:00+00:00'}, {})
        seen=[];before=None
        while True:
            response=self.client.get('/api/investigations',params={'limit':30,**({'before':before} if before else {})},headers=headers)
            self.assertEqual(response.status_code,200);result=response.json();seen.extend(row['id'] for row in result['investigations']);before=result['next_cursor']
            if not before:break
        self.assertEqual(len(seen),105);self.assertEqual(len(set(seen)),105)

    def test_native_login_errors_render_actionable_html_without_echoing_password(self):
        csrf=self.client.get('/auth/csrf').json()['csrf']
        response=self.client.post('/login',data={'email':'unknown@example.org','password':'Synthetic wrong password','csrf':csrf},headers={'Origin':'https://app.test'})
        self.assertEqual(response.status_code,401);self.assertIn('text/html',response.headers['content-type']);self.assertIn('Invalid email or password',response.text)
        self.assertNotIn('Synthetic wrong password',response.text);self.assertIn('href="/login"',response.text)

    def test_cli_provision_attaches_operator_to_migrated_tenant_without_new_tenant(self):
        self.database.create_tenant('Migrated operator',id=1);store=self.app.state.quotas.store(1)
        store.confirm('legacy','Legacy adult',{},True,True);store.save_run('legacy-run','legacy',{'state':'partial','graph':{'nodes':[],'edges':[]}})
        before=store.run('legacy-run');output=io.StringIO()
        with patch.dict(os.environ,{'DATABASE_URL':str(self.database.engine.url),'SYNTHETIC_BOOTSTRAP_PASSWORD':'Synthetic password 123!'}),patch('sys.stdout',output):
            code=main(['operator-add','--tenant','1','--email','owner@example.org','--role','platform_admin','--verified','--confirm-local-admin','--password-env','SYNTHETIC_BOOTSTRAP_PASSWORD'])
        self.assertEqual(code,0);result=json.loads(output.getvalue());self.assertEqual(result['tenant_id'],1);self.assertEqual(result['role'],'platform_admin')
        self.assertNotIn('Synthetic password',output.getvalue());self.assertEqual(store.run('legacy-run'),before)
        auth=self.app.state.auth;self.assertEqual(auth.authenticate(auth.login('owner@example.org','Synthetic password 123!')).tenant_id,1)
        self.assertIsNone(self.database.tenant(2))
        with self.database.scoped(1) as tx:
            created=tx.select('audit_events',filters={'action':'operator_created'}).mappings().one()
        self.assertEqual(created['operator_id'],'maintenance')


class FindingsCSVTests(unittest.TestCase):
    def test_all_unsafe_formula_prefixes_are_quoted(self):
        values=['=SUM(A1)',' +1','-2','@mention',' safe text']
        data={'discovered_identities':[{'handle':value} for value in values]}
        rows=list(csv.DictReader(io.StringIO(csv_download(data,'identities').decode('utf-8-sig'))))
        self.assertEqual([row['handle'] for row in rows],["'"+value if index<4 else value for index,value in enumerate(values)])


if __name__=='__main__':unittest.main()

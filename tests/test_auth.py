import contextlib
import io
import json
import os
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from unincognito.auth import AuthService,AuthenticationError,sha
from unincognito.saas import AuthMailer,COOKIE,FORM_COOKIE,PUBLIC,create_app
from unincognito.store import Store
from unincognito.email_verification import DeliveryError
from unincognito.tenant_db import Database,tenants

SECRET='Synthetic example password 123!'
NEW_SECRET='Another synthetic password 456!'


class AuthTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.messages=[];self.clock=[1000.0]
        self.auth=AuthService(self.database,b't'*32,clock=lambda:self.clock[0],deliver=lambda *args:self.messages.append(args))

    def signup(self,email='a@example.org'):
        self.auth.signup('Example organization',email,SECRET)
        return self.messages[-1][2]

    def verified(self,email='a@example.org'):
        self.auth.verify(self.signup(email))
        return self.auth.login(email,SECRET)

    def test_password_uses_argon2id_and_tokens_are_hashed_in_storage(self):
        verification=self.signup()
        with self.database.scoped(1) as tx:
            operator=tx.select('operators').mappings().one()
            action=tx.select('auth_actions').mappings().one()
        self.assertTrue(operator['password_hash'].startswith('$argon2id$'))
        self.assertNotIn(SECRET,json.dumps(dict(operator)))
        self.assertEqual(action['id'],sha(verification))
        self.assertNotIn(verification,json.dumps(dict(action)))

    def test_verification_is_required_and_token_is_one_use(self):
        token=self.signup()
        with self.assertRaises(AuthenticationError):self.auth.login('a@example.org',SECRET)
        self.auth.verify(token)
        with self.assertRaises(AuthenticationError):self.auth.verify(token)
        principal=self.auth.authenticate(self.auth.login('a@example.org',SECRET))
        self.assertEqual((principal.tenant_id,principal.role),(1,'tenant_admin'))

    def test_expired_wrong_purpose_and_tampered_tokens_are_rejected(self):
        verify=self.signup()
        with self.assertRaises(AuthenticationError):self.auth.authenticate(verify)
        with self.assertRaises(AuthenticationError):self.auth.verify(verify[:-1]+('0' if verify[-1]!='0' else '1'))
        self.clock[0]+=3601
        with self.assertRaises(AuthenticationError):self.auth.verify(verify)

    def test_login_failure_does_not_disclose_account_existence(self):
        self.verified()
        messages=[]
        for email in ('a@example.org','missing@example.org'):
            with self.assertRaises(AuthenticationError) as failure:self.auth.login(email,'wrong password')
            messages.append(str(failure.exception))
        self.assertEqual(messages,['Invalid email or password']*2)

    def test_duplicate_signup_does_not_create_orphan_tenant_or_second_operator(self):
        self.signup();self.auth.signup('Duplicate','A@example.org',SECRET)
        with self.database.engine.connect() as connection:
            rows=connection.execute(select(tenants)).all()
        self.assertEqual(len(rows),1)
        self.assertEqual(len(self.messages),1)

    def test_logout_revokes_session_and_expiry_is_enforced(self):
        token=self.verified();principal=self.auth.authenticate(token);self.auth.logout(principal)
        with self.assertRaises(AuthenticationError):self.auth.authenticate(token)
        token=self.auth.login('a@example.org',SECRET);self.clock[0]+=self.auth.SESSION_SECONDS+1
        with self.assertRaises(AuthenticationError):self.auth.authenticate(token)

    def test_reset_revokes_all_sessions_and_all_reset_tokens(self):
        old=self.verified();second=self.auth.login('a@example.org',SECRET)
        self.auth.request_reset('a@example.org');first=self.messages[-1][2]
        self.auth.request_reset('a@example.org');reset=self.messages[-1][2]
        self.auth.reset(reset,NEW_SECRET)
        for token in (old,second):
            with self.assertRaises(AuthenticationError):self.auth.authenticate(token)
        for token in (first,reset):
            with self.assertRaises(AuthenticationError):self.auth.reset(token,NEW_SECRET)
        with self.assertRaises(AuthenticationError):self.auth.login('a@example.org',SECRET)
        self.auth.authenticate(self.auth.login('a@example.org',NEW_SECRET))

    def test_sessions_are_bound_to_tenant_and_suspension_is_immediate(self):
        a=self.verified();b=self.verified('b@example.org')
        self.assertEqual(self.auth.authenticate(a).tenant_id,1)
        self.assertEqual(self.auth.authenticate(b).tenant_id,2)
        with self.database.engine.begin() as connection:
            connection.execute(tenants.update().where(tenants.c.id==1).values(status='suspended'))
        with self.assertRaises(AuthenticationError):self.auth.authenticate(a)
        self.assertEqual(self.auth.authenticate(b).tenant_id,2)

    def test_development_mailer_prints_only_explicit_dev_link(self):
        stream=io.StringIO()
        with contextlib.redirect_stdout(stream):AuthMailer('https://app.test',True)('a@example.org','verify','synthetic-token')
        self.assertEqual(stream.getvalue(),'DEV_AUTH_LINK verify https://app.test/verify-email?token=synthetic-token\n')
        with patch.dict(os.environ,{'APP_ENV':'production'}),self.assertRaises(ValueError):
            create_app(self.database,b't'*32,directory=self.root,dev_auth_links=True)

    def test_failed_verification_delivery_can_be_retried_without_new_tenant(self):
        def failed(*args):raise DeliveryError('Authentication email delivery failed')
        self.auth.deliver=failed
        with self.assertRaises(DeliveryError):self.auth.signup('Organization','a@example.org',SECRET)
        self.auth.deliver=lambda *args:self.messages.append(args)
        self.auth.resend_verification('a@example.org')
        self.auth.verify(self.messages[-1][2])
        self.assertEqual(self.auth.authenticate(self.auth.login('a@example.org',SECRET)).tenant_id,1)


class AuthHTTPTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.messages=[]
        self.app=create_app(self.database,b'x'*32,directory=self.root,origin='https://app.test',
                            deliver=lambda *args:self.messages.append(args))
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False)
        self.addCleanup(self.client.close)

    def csrf(self):return self.client.get('/auth/csrf').json()['csrf']

    def post(self,path,values):return self.client.post(path,json=dict(values,csrf=self.csrf()))

    def account(self,email='a@example.org'):
        response=self.post('/signup',dict(name='Organization',email=email,password=SECRET,role='platform_admin',tenant_id=999))
        self.assertEqual(response.status_code,202)
        self.assertEqual(self.post('/verify-email',{'token':self.messages[-1][2]}).status_code,303)
        response=self.post('/login',dict(email=email,password=SECRET))
        self.assertEqual(response.status_code,200)
        return response

    def test_full_signup_verify_login_cookie_bearer_logout_flow(self):
        response=self.account();values=response.json();cookie=response.headers['set-cookie']
        for flag in ('HttpOnly','Secure','SameSite=lax','Path=/'):self.assertIn(flag,cookie)
        self.assertEqual(self.client.get('/app').status_code,200)
        self.assertEqual(self.client.get('/api/me').status_code,401)
        headers={'Authorization':'Bearer '+values['access_token']}
        me=self.client.get('/api/me',headers=headers)
        self.assertEqual(me.status_code,200)
        self.assertEqual(me.json()['role'],'tenant_admin')
        self.assertEqual(me.json()['tenant_id'],1)
        self.assertEqual(self.client.post('/logout',json={'csrf':values['csrf']}).status_code,303)
        self.assertEqual(self.client.get('/api/me',headers=headers).status_code,401)

    def test_every_registered_private_route_rejects_unauthenticated_requests(self):
        checked=0
        for route in self.app.routes:
            if route.path in PUBLIC:continue
            path=route.path.replace('{run_id}','missing')
            for method in route.methods:
                response=self.client.request(method,path)
                self.assertIn(response.status_code,(401,303),(method,path,response.status_code))
                checked+=1
        self.assertGreaterEqual(checked,6)

    def test_csrf_and_cross_origin_requests_are_rejected_before_action(self):
        self.assertEqual(self.client.post('/signup',json=dict(name='X',email='a@example.org',password=SECRET)).status_code,403)
        token=self.csrf()
        response=self.client.post('/signup',json=dict(csrf=token,name='X',email='a@example.org',password=SECRET),headers={'Origin':'https://evil.test'})
        self.assertEqual(response.status_code,403)
        values=self.account().json()
        self.assertEqual(self.client.post('/logout',json={'csrf':'wrong'}).status_code,403)
        self.assertEqual(self.client.get('/app').status_code,200)

    def test_tenant_header_and_path_cannot_expose_another_tenant_investigation(self):
        a=self.account().json()
        b=self.account('b@example.org').json()
        store=Store(self.root/'tenants'/'2',tenant_id=2,database=self.database)
        store.confirm('s','Synthetic Adult',{},True,True)
        store.save_run('b-private','s',{'state':'partial','mode':'offline','graph':{'nodes':[],'edges':[]},'evidence':[]})
        a_headers={'Authorization':'Bearer '+a['access_token'],'X-Tenant-ID':'2'}
        for suffix in ('','/export'):
            self.assertEqual(self.client.get('/api/investigations/b-private'+suffix,headers=a_headers).status_code,404)
        self.assertEqual(self.client.get('/api/investigations',headers=a_headers).json()['investigations'],[])
        self.assertEqual(self.client.get('/api/investigations/b-private',headers={'Authorization':'Bearer '+b['access_token']}).status_code,200)

    def test_password_reset_http_flow_revokes_old_bearer(self):
        old=self.account().json()['access_token']
        self.assertEqual(self.post('/forgot-password',{'email':'a@example.org'}).status_code,202)
        token=self.messages[-1][2]
        self.assertEqual(self.post('/reset-password',{'token':token,'password':NEW_SECRET}).status_code,303)
        self.assertEqual(self.client.get('/api/me',headers={'Authorization':'Bearer '+old}).status_code,401)
        self.assertEqual(self.post('/login',dict(email='a@example.org',password=NEW_SECRET)).status_code,200)

    def test_auth_input_errors_do_not_echo_password_or_tokens(self):
        response=self.client.post('/signup',content='x'*17000,headers={'Content-Type':'application/json'})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('x'*100,response.text)
        response=self.post('/login',dict(email='a@example.org',password=SECRET))
        self.assertEqual(response.status_code,401)
        self.assertNotIn(SECRET,response.text)

    def test_auth_forms_include_csrf_and_escape_email_action_tokens(self):
        for path in ('/signup','/login','/forgot-password','/verify-email','/reset-password'):
            response=self.client.get(path)
            self.assertEqual(response.status_code,200)
            self.assertIn('name="csrf"',response.text)
        response=self.client.get('/verify-email',params={'token':'"><script>alert(1)</script>'})
        self.assertNotIn('<script>',response.text)

    def test_browser_form_login_redirects_to_authenticated_dashboard(self):
        self.account()
        self.client.cookies.clear()
        response=self.client.get('/login')
        csrf=re.search('name="csrf" value="([^"]+)"',response.text)[1]
        response=self.client.post('/login',data=dict(email='a@example.org',password=SECRET,csrf=csrf))
        self.assertEqual(response.status_code,303)
        self.assertEqual(response.headers['location'],'/app')
        self.assertEqual(self.client.get('/app').status_code,200)

    def test_legacy_workspace_cannot_bind_a_public_interface(self):
        from unincognito.server import serve
        store=Store(self.root/'local')
        self.addCleanup(store.database.engine.dispose)
        with self.assertRaisesRegex(ValueError,'loopback-only'):serve(store,self.root/'cache',listen='0.0.0.0')


if __name__=='__main__':unittest.main()

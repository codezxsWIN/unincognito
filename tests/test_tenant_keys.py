import asyncio
import base64
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from unincognito.auth import AuthService
from unincognito.credentials import SecretValues
from unincognito.net import Transport,Response
from unincognito.public_pipeline import _hibp
from unincognito.saas import create_app
from unincognito.store import Store
from unincognito.tenant_db import Database
from unincognito.tenant_keys import KeyVault,KeyUnavailable,TenantEngines,master_key

PASSWORD='Synthetic test password 123!'


class TenantKeyTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        messages=[]
        auth=AuthService(self.database,b's'*32,deliver=lambda *args:messages.append(args))
        self.actors=[]
        for email in ('a@example.org','b@example.org'):
            auth.signup('Example organization',email,PASSWORD);auth.verify(messages[-1][2])
            self.actors.append(auth.authenticate(auth.login(email,PASSWORD)))
        self.a,self.b=self.actors
        self.vault=KeyVault(self.database,b'm'*32)

    def put(self,actor,provider,value):return self.vault.put(actor.tenant_id,actor.operator_id,provider,value)
    def get(self,actor):return self.vault.credentials(actor.tenant_id,actor.operator_id)
    def rows(self,actor,table):
        with self.database.scoped(actor.tenant_id) as tx:return [dict(r) for r in tx.select(table).mappings()]

    def test_ciphertext_at_rest_and_masked_status_have_no_plaintext(self):
        secret='tvly-synthetic-A-private-1234';self.put(self.a,'tavily',secret)
        rows=self.rows(self.a,'api_keys');status=self.vault.status(self.a.tenant_id,self.a.operator_id)
        self.assertNotIn(secret,json.dumps(rows+status))
        self.assertNotIn(secret.encode(),(self.root/'tenant-store.sqlite3').read_bytes())
        self.assertEqual(status[0]['masked'],'••••1234')
        self.assertEqual(self.get(self.a)['TAVILY_API_KEY'],secret)
        self.assertNotIn(secret,repr(self.get(self.a)))
        with self.assertRaises(TypeError):json.dumps(self.get(self.a))

    def test_each_tenant_uses_a_different_dek_and_no_foreign_actor_can_read(self):
        self.put(self.a,'tavily','tvly-synthetic-A-1234');self.put(self.b,'tavily','tvly-synthetic-B-5678')
        self.assertNotEqual(self.rows(self.a,'api_keys')[0]['wrapped_dek'],self.rows(self.b,'api_keys')[0]['wrapped_dek'])
        with self.assertRaises(PermissionError):self.vault.credentials(self.b.tenant_id,self.a.operator_id)
        self.assertEqual(self.get(self.a)['TAVILY_API_KEY'],'tvly-synthetic-A-1234')

    def test_provider_keys_share_one_tenant_dek_and_rotate_without_revealing_old_key(self):
        self.put(self.a,'tavily','tvly-synthetic-original-1234');self.put(self.a,'hibp','a'*32)
        original=self.rows(self.a,'api_keys')
        self.assertEqual(len({r['wrapped_dek'] for r in original}),1)
        first=next(r for r in original if r['provider']=='tavily')
        self.put(self.a,'tavily','tvly-synthetic-rotated-5678')
        rotated=next(r for r in self.rows(self.a,'api_keys') if r['provider']=='tavily')
        self.assertEqual(rotated['wrapped_dek'],first['wrapped_dek'])
        self.assertEqual(rotated['created_at'],first['created_at'])
        self.assertNotEqual(rotated['ciphertext'],first['ciphertext'])
        self.assertEqual(self.get(self.a)['HIBP_API_KEY'],'a'*32)

    def test_aad_rejects_swapped_tenant_and_provider_ciphertexts(self):
        self.put(self.a,'tavily','tvly-synthetic-A-1234');self.put(self.b,'tavily','tvly-synthetic-B-5678')
        arow=self.rows(self.a,'api_keys')[0];brow=self.rows(self.b,'api_keys')[0]
        with self.database.scoped(self.b.tenant_id) as tx:
            tx.update('api_keys',{'wrapped_dek':arow['wrapped_dek'],'ciphertext':arow['ciphertext']},{'provider':'tavily'})
        with self.assertRaises(KeyUnavailable):self.get(self.b)
        with self.database.scoped(self.b.tenant_id) as tx:
            tx.update('api_keys',{'wrapped_dek':brow['wrapped_dek'],'ciphertext':brow['ciphertext']},{'provider':'tavily'})
        self.put(self.a,'hibp','a'*32)
        with self.database.scoped(self.a.tenant_id) as tx:
            tx.update('api_keys',{'ciphertext':arow['ciphertext']},{'provider':'hibp'})
        with self.assertRaises(KeyUnavailable):self.get(self.a)

    def test_reads_rotations_and_removal_emit_exact_transactional_audit_rows(self):
        original_ids={row['id'] for row in self.rows(self.a,'audit_events')}
        other_before=self.rows(self.b,'audit_events')
        def new_events():return [row for row in self.rows(self.a,'audit_events') if row['id'] not in original_ids]
        secret='tvly-synthetic-A-1234';self.put(self.a,'tavily',secret)
        self.assertEqual([r['action'] for r in new_events()],['key_rotated'])
        self.get(self.a)
        self.assertEqual(sorted(r['action'] for r in new_events()),['key_read','key_rotated'])
        self.vault.delete(self.a.tenant_id,self.a.operator_id,'tavily')
        self.assertEqual(len(new_events()),3)
        self.assertNotIn(secret,json.dumps(self.rows(self.a,'audit_events')))
        self.assertEqual(self.rows(self.b,'audit_events'),other_before)
        self.assertEqual(dict(self.get(self.a)),{})
        self.assertEqual(len(new_events()),3)

    def test_audit_failure_rolls_back_key_rotation(self):
        self.put(self.a,'tavily','tvly-synthetic-old-1234');before=self.rows(self.a,'api_keys')
        audit_before=self.rows(self.a,'audit_events')
        with patch('unincognito.tenant_keys.audit.record',side_effect=RuntimeError('Synthetic audit failure')):
            with self.assertRaises(RuntimeError):self.put(self.a,'tavily','tvly-synthetic-new-5678')
        self.assertEqual(self.rows(self.a,'api_keys'),before)
        self.assertEqual(self.rows(self.a,'audit_events'),audit_before)

    def test_master_rewrap_preserves_ciphertext_and_old_master_stops_working(self):
        self.put(self.a,'tavily','tvly-synthetic-A-1234');self.put(self.b,'hibp','b'*32)
        before=self.rows(self.a,'api_keys')[0]
        self.assertEqual(self.vault.rewrap_all(b'n'*32),2)
        after=self.rows(self.a,'api_keys')[0]
        self.assertEqual(before['ciphertext'],after['ciphertext'])
        self.assertNotEqual(before['wrapped_dek'],after['wrapped_dek'])
        self.assertEqual(self.get(self.a)['TAVILY_API_KEY'],'tvly-synthetic-A-1234')
        with self.assertRaises(KeyUnavailable):KeyVault(self.database,b'm'*32).credentials(self.a.tenant_id,self.a.operator_id)

    def test_failed_master_rewrap_rolls_back_all_tenants(self):
        self.put(self.a,'tavily','tvly-synthetic-A-1234');self.put(self.b,'tavily','tvly-synthetic-B-5678')
        before=self.rows(self.a,'api_keys')
        with self.database.scoped(self.b.tenant_id) as tx:tx.update('api_keys',{'wrapped_dek':'broken'},{'provider':'tavily'})
        with self.assertRaises(KeyUnavailable):self.vault.rewrap_all(b'n'*32)
        self.assertEqual(self.rows(self.a,'api_keys'),before)
        self.assertEqual(self.get(self.a)['TAVILY_API_KEY'],'tvly-synthetic-A-1234')

    def test_master_rotation_cli_reads_keys_from_environment_and_prints_counts_only(self):
        from unincognito.key_admin import main
        self.put(self.a,'tavily','tvly-synthetic-A-1234')
        output=io.StringIO()
        old=base64.b64encode(b'm'*32).decode();new=base64.b64encode(b'n'*32).decode()
        with patch.dict(os.environ,{'MASTER_ENCRYPTION_KEY':old,'NEW_MASTER_ENCRYPTION_KEY':new,'DATABASE_URL':''}),redirect_stdout(output):
            main(['rotate-master','--data',str(self.root)])
        self.assertEqual(json.loads(output.getvalue())['rewrapped_provider_records'],1)
        for value in (old,new,'tvly-synthetic-A-1234'):self.assertNotIn(value,output.getvalue())
        self.assertEqual(KeyVault(self.database,b'n'*32).credentials(self.a.tenant_id,self.a.operator_id)['TAVILY_API_KEY'],'tvly-synthetic-A-1234')

    def test_invalid_master_and_key_values_never_appear_in_errors(self):
        for value in (None,'not-a-key',base64.b64encode(b'x'*31).decode()):
            with self.assertRaises(ValueError) as error:master_key(value)
            if value:self.assertNotIn(value,str(error.exception))
        with self.assertRaises(ValueError):self.put(self.a,'tavily','bad\nheader')
        with self.assertRaises(ValueError):self.put(self.a,'hibp','not-a-hibp-key')

    def test_two_real_engines_send_only_their_own_credentials_and_use_private_caches(self):
        for actor,secret,hibp in ((self.a,'tvly-synthetic-A-1234','a'*32),(self.b,'tvly-synthetic-B-5678','b'*32)):
            self.put(actor,'tavily',secret);self.put(actor,'hibp',hibp)
            store=Store(self.root/str(actor.tenant_id),tenant_id=actor.tenant_id,database=self.database)
            store.confirm('same-subject','Example Adult',{'seed_email':'subject@example.org','city':'Example City'},True,True,self_owned=True)
        factory=TenantEngines(self.database,self.vault,self.root)
        observed={}
        async def search(actor):
            factory.quotas.enqueue(actor.tenant_id,actor.operator_id,'same-subject',{'budget':4,'anonymize':True})
            job=factory.quotas.claim(actor.tenant_id)
            engine=factory.create(actor.tenant_id,actor.operator_id,'same-subject',mode='live',budget=4,anonymize=True,
                job_id=job['id'],job_token=job['token'])
            def wire(request):
                observed.setdefault(actor.tenant_id,[]).append((request.url.host,dict(request.headers)))
                return httpx.Response(404 if request.url.host=='haveibeenpwned.com' else 200,
                    json={} if request.url.host=='haveibeenpwned.com' else {'results':[]})
            with patch('unincognito.net.check_public'):
                async with httpx.AsyncClient(transport=httpx.MockTransport(wire)) as client:
                    engine.net.client=client
                    await engine.providers.async_search('"synthetic phrase"')
                    await _hibp(engine,'subject@example.org')
                    engine.net.client=None
            return engine
        async def run():return await asyncio.gather(*(search(actor) for actor in self.actors))
        with patch.dict(os.environ,{'TAVILY_API_KEY':'global-must-not-be-used','HIBP_API_KEY':'f'*32,'UNINCOGNITO_SEARCH_PROVIDER':'groq'}):
            engines=asyncio.run(run())
        self.assertNotEqual(engines[0].net.cache,engines[1].net.cache)
        for actor,secret,hibp in ((self.a,'tvly-synthetic-A-1234','a'*32),(self.b,'tvly-synthetic-B-5678','b'*32)):
            self.assertEqual(observed[actor.tenant_id][0][1]['authorization'],'Bearer '+secret)
            self.assertEqual(observed[actor.tenant_id][1][1]['hibp-api-key'],hibp)
        for engine in engines:
            engine.notes.append('tvly-synthetic-A-1234' if engine.store.tenant_id==self.a.tenant_id else 'tvly-synthetic-B-5678')
            exported=json.dumps(engine.result())
            self.assertNotIn('tvly-synthetic',exported)
            self.assertNotIn('global-must-not-be-used',exported)


class CredentialTransportTests(unittest.TestCase):
    def test_explicit_empty_credentials_do_not_inherit_process_keys(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'TAVILY_API_KEY':'global-private-key'}):
            net=Transport(folder,credentials={})
            with patch('unincognito.net.check_public'):
                response=net.post_json('https://api.tavily.com/search',{'query':'test'})
            self.assertEqual(net.used,0)
            self.assertEqual(response.note,'TAVILY_API_KEY is not set')

    def test_provider_echo_is_redacted_before_logs_and_receipts(self):
        secret='tvly-synthetic-private-1234'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,credentials={'TAVILY_API_KEY':secret})
            response=Response('https://api.tavily.com/search',401,json.dumps({'error':secret}),{},'2026-01-01T00:00:00+00:00','blocked')
            net.put(response);net.log(response)
            self.assertNotIn(secret,json.dumps(net.events))
            for path in Path(folder).rglob('*'):
                if path.is_file():self.assertNotIn(secret.encode(),path.read_bytes())
            self.assertIn('[redacted-api-key]',response.body)

    def test_keys_in_urls_are_not_dispatched(self):
        secret='tvly-synthetic-private-1234'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,credentials={'TAVILY_API_KEY':secret})
            response=net.get('https://example.org/?key='+secret,api=True)
            self.assertEqual(net.used,0)
            self.assertEqual(response.state,'blocked')
            self.assertNotIn(secret,json.dumps(net.events))

    def test_percent_and_json_escaped_credentials_are_removed(self):
        secret='tvly/synthetic/private'
        escaped=''.join('\\u'+format(ord(character),'04x') for character in secret)
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,credentials={'TAVILY_API_KEY':secret})
            response=Response('https://api.tavily.com/search',401,'{"error":"'+escaped+'"}',
                {'content-type':'application/json'},'2026-01-01T00:00:00+00:00','blocked')
            net.put(response)
            self.assertEqual(json.loads(response.body)['error'],'[redacted-api-key]')
            response=net.get('https://example.org/?key=tvly%2fsynthetic%2fprivate',api=True)
            self.assertEqual(response.state,'blocked');self.assertEqual(net.used,0)


class KeySettingsHTTPTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)
        self.messages=[]
        self.app=create_app(self.database,b's'*32,master_key=b'm'*32,directory=self.root,origin='https://app.test',
            deliver=lambda *args:self.messages.append(args))
        self.client=TestClient(self.app,base_url='https://app.test',follow_redirects=False);self.addCleanup(self.client.close)
        self.headers=[]
        for email in ('a@example.org','b@example.org'):
            def post(path,values):
                csrf=self.client.get('/auth/csrf').json()['csrf']
                return self.client.post(path,json=dict(values,csrf=csrf))
            post('/signup',dict(name='Organization',email=email,password=PASSWORD))
            post('/verify-email',dict(token=self.messages[-1][2]))
            login=post('/login',dict(email=email,password=PASSWORD));self.assertEqual(login.status_code,200)
            self.headers.append({'Authorization':'Bearer '+login.json()['access_token']})

    def test_api_masks_keys_and_ignores_foreign_tenant_header(self):
        secret='tvly-synthetic-private-1234'
        response=self.client.put('/api/settings/keys/tavily',json={'api_key':secret},headers=self.headers[0])
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['masked'],'••••1234');self.assertNotIn(secret,response.text)
        status=self.client.get('/api/settings/keys',headers=dict(self.headers[1],**{'X-Tenant-ID':'1'}))
        self.assertFalse(status.json()['keys'][0]['configured'])
        self.assertEqual(self.client.put('/api/settings/keys/hibp',json={'api_key':'invalid'},headers=self.headers[0]).status_code,400)
        self.assertEqual(self.client.delete('/api/settings/keys/tavily',headers=self.headers[1]).status_code,200)
        self.assertTrue(self.client.get('/api/settings/keys',headers=self.headers[0]).json()['keys'][0]['configured'])

    def test_web_form_has_csrf_password_field_and_never_reflects_full_key(self):
        response=self.client.get('/settings/keys');self.assertEqual(response.status_code,200)
        self.assertIn('type="password"',response.text)
        import re
        csrf=re.search('name="csrf" value="([^"]+)"',response.text)[1]
        secret='tvly-synthetic-private-5678'
        response=self.client.post('/settings/keys',data={'csrf':csrf,'provider':'tavily','api_key':secret,'action':'save'})
        self.assertEqual(response.status_code,303)
        response=self.client.get('/settings/keys')
        self.assertIn('••••5678',response.text);self.assertNotIn(secret,response.text)


if __name__=='__main__':unittest.main()

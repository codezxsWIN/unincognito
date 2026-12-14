"""Real localhost API with explicitly synthetic offline receipts and captured OTP.

These prove job/storage/UI API contracts, not live delivery or discovery.
"""
import asyncio
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from unincognito.email_audits import EmailAudits,audit_csv
from unincognito.email_public import rdap_projection,RdapEmailTransport
from unincognito.email_verification import EmailVerifier
from unincognito.net import Response
from unincognito.store import Store
from test_email_http import SERVER

OFFLINE_SETUP=r'''
import json
from urllib.parse import urlencode
import unincognito.email_audits as audits
from unincognito.email_sources import EmailSources
from unincognito.net import Transport,Response
net=Transport(root/'cache','offline')
endpoint='https://api.github.com/search/commits?'+urlencode({'q':'author-email:"owner@example.org"','per_page':20})
item={'commit':{'author':{'email':'owner@example.org','name':'Synthetic Example'}},'html_url':'https://github.com/example/repo/commit/'+'a'*40,'repository':{'full_name':'example/repo','html_url':'https://github.com/example/repo'},'author':{'login':'example','html_url':'https://github.com/example'}}
net.put(Response(endpoint,200,json.dumps({'items':[item],'total_count':1,'incomplete_results':False}),{'content-type':'application/json'},'2026-01-01T00:00:00+00:00','ok'))
from unincognito.email_oracle import OracleTransport,MOZILLA_ENDPOINT
from unincognito.model import digest
body=json.dumps({'email':'owner@example.org'},sort_keys=True,separators=(',',':')).encode()
OracleTransport(root/'cache/oracle','offline').put(Response(MOZILLA_ENDPOINT+'#request-sha256='+digest(body),200,'{"exists":true}',{'content-type':'application/json'},'2026-01-01T00:00:00+00:00','ok'))
def offline_sources(store,subject,address,cache,**kwargs):return EmailSources(store,subject,address,cache,mode='offline',**kwargs)
audits.EmailSources=offline_sources
'''


class EmailAuditTests(unittest.TestCase):
    def test_recorded_rdap_projection_replays_without_retaining_raw_contacts(self):
        path=Path(__file__).resolve().parents[1]/'fixtures/recorded-email/rdap-example-org.projection.json'
        record=json.loads(path.read_text())
        self.assertEqual(len(record['raw_response_sha256']),64)
        self.assertIn('privacy-filtered',record['scope'])
        with tempfile.TemporaryDirectory() as folder:
            net=RdapEmailTransport(folder,'offline',address=record['query_mailbox'],domain='example.org')
            net.put(Response(record['source_url'],200,json.dumps(record['projection']),{'content-type':'application/rdap+json'},record['fetched_at'],'ok'))
            response=asyncio.run(net.async_get(record['source_url'],api=True))
            self.assertEqual(response.state,'ok')
            self.assertEqual(rdap_projection(response.json(),record['query_mailbox'],'example.org')['matches'],[])
            self.assertEqual(response.body_hash,hashlib.sha256(response.body.encode()).hexdigest())
            self.assertEqual(net.http_attempts,[])

    def test_csv_filter_merged_channels_quotes_and_formula_cells(self):
        record={'rows':[dict(site='=DANGER()',channel='public_mentions',channels=['public_mentions','mailing_archives'],quote='a,"b"\nline',source_url='https://example.org'),dict(site='other',channel='gravatar',quote='other')]}
        text=audit_csv(record,'mailing_archives')
        self.assertIn("'=DANGER()",text);self.assertIn('"a,""b""\nline"',text)
        self.assertNotIn('other',text)

    def test_saved_results_recheck_mailbox_subject_consent_and_interruption(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory);store.confirm('self','Synthetic test',{},True,True,self_owned=True)
            with patch.dict('os.environ',{'UNINCOGNITO_SMTP_HOST':'smtp.example.org','UNINCOGNITO_SMTP_FROM':'sender@example.org'}),patch('unincognito.email_verification.deliver_code') as delivery:
                issued=EmailVerifier(store).issue('self','owner@example.org',True)
            EmailVerifier(store).verify('self',issued['challenge_id'],delivery.call_args.args[2])
            grant=EmailVerifier(store).authorize('self','owner@example.org');audits=EmailAudits(store,Path(directory)/'cache')
            record=dict(audit_id='test',subject_id='self',email='owner@example.org',consent_sha256=grant['consent_sha256'],state='loading',rows=[])
            audits.save(record);self.assertTrue(audits.active());audits.interrupt_pending()
            self.assertEqual(audits.get('test','self')['state'],'interrupted');self.assertFalse(audits.active())
            with self.assertRaises(FileNotFoundError):audits.get('test','other')
            store.revoke('self')
            with self.assertRaises(PermissionError):audits.get('test','self')

    def test_actual_http_job_persists_offline_evidence_and_exports_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            script=SERVER.replace("serve(store,root/'cache',int(sys.argv[2]))",OFFLINE_SETUP+"\nserve(store,root/'cache',int(sys.argv[2]))")
            process=subprocess.Popen([sys.executable,'-c',script,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base=f'http://127.0.0.1:{port}';token=''
            try:
                for _ in range(150):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('Offline HTTP server exited')
                        time.sleep(.03)
                self.assertTrue(token)
                def request(path,data=None,auth=True,origin=None):
                    headers={'Content-Type':'application/json'}
                    if auth:headers['X-Session-Token']=token
                    if origin:headers['Origin']=origin
                    req=urllib.request.Request(base+path,headers=headers,data=None if data is None else json.dumps(data).encode())
                    try:
                        with urllib.request.urlopen(req,timeout=5) as response:
                            body=response.read().decode();return response.status,body if 'text/csv' in response.headers.get('Content-Type','') else json.loads(body)
                    except urllib.error.HTTPError as error:return error.code,json.load(error)
                payload=dict(subject_id='self',email='owner@example.org')
                self.assertEqual(request('/api/email/audits',payload)[0],400)
                self.assertEqual(request('/api/email/audits',payload,False)[0],403)
                self.assertEqual(request('/api/email/audits',payload,True,'https://foreign.example')[0],403)
                status,challenge=request('/api/email/request-code',dict(payload,confirm_own_email=True));self.assertEqual(status,202)
                code=(Path(directory)/'TEST-ONLY-captured-mail.txt').read_text()
                self.assertEqual(request('/api/email/verify-code',dict(subject_id='self',challenge_id=challenge['challenge_id'],code=code))[0],200)
                self.assertEqual(request('/api/email/audits',dict(payload,oracle_enabled=True,oracle_sites=['mozilla']))[0],400)
                status,started=request('/api/email/audits',payload);self.assertEqual(status,202)
                route='/api/email/audits/'+started['audit_id']
                for _ in range(150):
                    status,record=request(route+'?subject_id=self')
                    if record['state']!='loading':break
                    time.sleep(.02)
                self.assertEqual(status,200);self.assertEqual(record['state'],'partial')
                self.assertEqual(record['mode'],'offline');self.assertEqual(record['requests'],0)
                self.assertEqual(record['http_attempts'],[]);self.assertEqual(len(record['channels']),8)
                self.assertEqual(record['rows'][0]['site'],'GitHub');self.assertIn('owner@example.org',record['rows'][0]['quote'])
                self.assertEqual(request('/api/email/audits?subject_id=self')[1][0]['audit_id'],started['audit_id'])
                self.assertEqual(request(route+'?subject_id=other')[0],404)
                status,csv=request(route+'/csv?subject_id=self&channel=public_commits')
                self.assertEqual(status,200);self.assertIn('owner@example.org',csv)
                self.assertEqual(request('/api/runs')[1],[])
                status,opted=request('/api/email/audits',dict(payload,oracle_enabled=True,oracle_sites=['mozilla'],acknowledge_oracle_warning=True))
                self.assertEqual(status,202)
                oracle_route='/api/email/audits/'+opted['audit_id']
                for _ in range(150):
                    _,with_oracle=request(oracle_route+'?subject_id=self')
                    if with_oracle['state']!='loading':break
                    time.sleep(.02)
                oracle_channel=next(channel for channel in with_oracle['channels'] if channel['channel']=='oracle')
                self.assertEqual(oracle_channel['state'],'ok');self.assertIs(oracle_channel['rows'][0]['exists'],True)
                self.assertEqual(with_oracle['http_attempts'],[])
                self.assertIn('Mozilla account',request(oracle_route+'/csv?subject_id=self&channel=oracle')[1])
                Store(Path(directory)/'db').revoke('self')
                self.assertEqual(request(route+'?subject_id=self')[0],403)
                self.assertEqual(request(route+'/csv?subject_id=self')[0],403)
            finally:process.terminate();process.wait(timeout=10)

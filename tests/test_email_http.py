"""Real local HTTP server, test-only captured mail; no live delivery claim."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from process_helpers import server_directory

SERVER=r'''
import os,sys
from pathlib import Path
from unincognito.store import Store
import unincognito.email_verification as verification
from unincognito.server import serve
root=Path(sys.argv[1]);store=Store(root/'db')
store.confirm('self','Synthetic HTTP mailbox test',{},True,True,self_owned=True)
store.confirm('other','Another test subject',{},True,True,self_owned=True)
store.confirm('third-party','Not the operator',{},True,True)
os.environ['UNINCOGNITO_SMTP_HOST']='smtp.example.org'
os.environ['UNINCOGNITO_SMTP_FROM']='sender@example.org'
def test_only_delivery(settings,address,code):
 (root/'TEST-ONLY-captured-mail.txt').write_text(code)
verification.deliver_code=test_only_delivery
serve(store,root/'cache',int(sys.argv[2]))
'''


class EmailHttpTests(unittest.TestCase):
    def test_http_verification_subject_binding_session_and_input_refusals(self):
        with server_directory() as directory:
            root=Path(directory)
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            process=subprocess.Popen([sys.executable,'-c',SERVER,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base=f'http://127.0.0.1:{port}';token=''
            try:
                for _ in range(150):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('HTTP test server exited')
                        time.sleep(.03)
                self.assertTrue(token)
                def request(path,data=None,authenticated=True,origin=None):
                    headers={'Content-Type':'application/json'}
                    if authenticated:headers['X-Session-Token']=token
                    if origin:headers['Origin']=origin
                    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
                    try:
                        with urllib.request.urlopen(req,timeout=5) as response:return response.status,json.load(response)
                    except urllib.error.HTTPError as response:return response.code,json.load(response)
                payload=dict(subject_id='self',email='owner@example.org',confirm_own_email=True)
                for data,auth,origin,expected in ((payload,False,None,403),(payload,True,'https://foreign.example',403),([],True,None,400),
                    (dict(payload,subject_id='third-party'),True,None,400),(dict(payload,confirm_own_email=False),True,None,400)):
                    self.assertEqual(request('/api/email/request-code',data,auth,origin)[0],expected)
                self.assertFalse((root/'TEST-ONLY-captured-mail.txt').exists())
                status,issued=request('/api/email/request-code',payload);self.assertEqual(status,202)
                code=(root/'TEST-ONLY-captured-mail.txt').read_text()
                self.assertNotIn(code,json.dumps(issued))
                self.assertEqual(request('/api/email/verified?subject_id=self')[1],[])
                verify=dict(subject_id='other',challenge_id=issued['challenge_id'],code=code)
                self.assertEqual(request('/api/email/verify-code',verify)[0],400)
                self.assertEqual(request('/api/email/verify-code',dict(verify,subject_id='self',code='invalid'))[0],400)
                status,result=request('/api/email/verify-code',dict(verify,subject_id='self'))
                self.assertEqual(status,200);self.assertEqual(result['state'],'verified')
                self.assertEqual(request('/api/email/verified?subject_id=self')[1][0]['email'],'owner@example.org')
                self.assertEqual(request('/api/email/verified?subject_id=other')[1],[])
                self.assertEqual(request('/api/email/verify-code',dict(verify,subject_id='self'))[0],400)
                # OTP completion itself must not launch a footprint or email lookup.
                self.assertEqual(request('/api/runs')[1],[])
                self.assertFalse((root/'cache').exists())
            finally:
                process.terminate();process.wait(timeout=10)

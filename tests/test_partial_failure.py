import json
import hashlib
import urllib.error
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
from process_helpers import server_directory


class PartialFailureTests(unittest.TestCase):
    def test_worker_error_retains_collected_graph_via_real_http(self):
        self.run_failure_case(False)

    def test_storage_failure_is_visible_and_preserves_last_committed_snapshot(self):
        self.run_failure_case(True)

    def run_failure_case(self,persistence_failure):
        with server_directory() as directory:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            script = """
import sys,time
from unincognito.store import Store
from unincognito.net import Transport,Response
import unincognito.server as server
store=Store(sys.argv[1]);store.confirm('self','Consenting Adult',{},True,True)
class FailingEngine:
 def __init__(self,*args,progress,**kwargs):self.progress=progress
 def run(self):
  receipt=Response('https://example.org',200,'saved evidence',{},'2026-01-01','ok');Transport(sys.argv[1],'offline').put(receipt)
  self.progress(dict(state='loading',subject_id='self',graph=dict(nodes=[dict(url='https://example.org/profile')],edges=[]),events=[dict(state='ok',url='https://example.org',body_hash=receipt.body_hash)]))
  time.sleep(.5)
  raise RuntimeError('deliberate worker failure')
server.Engine=FailingEngine
if len(sys.argv)>3:
 original_save=store.save_run
 calls=[0]
 def failing_save(*args):
  calls[0]+=1
  if calls[0]>=3:raise OSError('simulated unavailable storage')
  return original_save(*args)
 store.save_run=failing_save
server.serve(store,sys.argv[1],int(sys.argv[2]))
"""
            process=subprocess.Popen([sys.executable,'-c',script,directory,str(port)]+(['storage-failure'] if persistence_failure else []),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base='http://127.0.0.1:'+str(port)
            try:
                for attempt in range(100):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('test server exited')
                        time.sleep(.05)
                else:self.fail('test server did not start')
                headers={'X-Session-Token':token,'Content-Type':'application/json'}
                request=urllib.request.Request(base+'/api/scans',data=json.dumps(dict(subject_id='self',mode='offline')).encode(),headers=headers)
                with urllib.request.urlopen(request) as response:run_id=json.load(response)['run_id']
                with urllib.request.urlopen(urllib.request.Request(base+'/api/active-scan',headers=headers)) as response:active=json.load(response)
                self.assertEqual(active['run_id'],run_id)
                self.assertEqual(active['result']['subject_id'],'self')
                for attempt in range(100):
                    with urllib.request.urlopen(urllib.request.Request(base+'/api/runs/'+run_id,headers=headers)) as response:result=json.load(response)
                    if result['state']=='error':break
                    time.sleep(.02)
                self.assertEqual(result['state'],'error')
                self.assertEqual(result['graph']['nodes'][0]['url'],'https://example.org/profile')
                self.assertEqual(len(result['events']),1)
                if persistence_failure:
                    self.assertTrue(result['persistence_failed'])
                    self.assertIn('simulated unavailable storage',result['error'])
                else:
                    self.assertIn('deliberate worker failure',result['error'])
                self.assertEqual(result['run_id'],run_id)
                body_hash=hashlib.sha256(b'saved evidence').hexdigest()
                receipt_url=base+'/api/runs/'+run_id+'/receipts/'+body_hash
                with urllib.request.urlopen(urllib.request.Request(receipt_url,headers=headers)) as response:receipt=json.load(response)
                self.assertEqual(receipt['body'],'saved evidence')
                self.assertEqual(receipt['integrity'],'verified')
                with self.assertRaises(urllib.error.HTTPError) as denied:urllib.request.urlopen(receipt_url)
                self.assertEqual(denied.exception.code,403)
            finally:
                process.terminate();process.wait(timeout=10)

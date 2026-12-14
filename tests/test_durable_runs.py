import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unincognito.store import Store

FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)

class DurableRunTests(unittest.TestCase):
    def port(self):
        with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

    def wait_server(self,process,base):
        for _ in range(100):
            try:
                with urllib.request.urlopen(base+'/api/session',timeout=1) as r:return json.load(r)['token']
            except OSError:
                if process.poll() is not None:self.fail('server exited before readiness')
                time.sleep(.03)
        self.fail('server startup timed out')

    def test_process_kill_preserves_progress_and_allows_explicit_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            seed='https://example.org'
            script="""
import sys,time
from unincognito.store import Store
from unincognito.net import Transport,Response
import unincognito.server as server
store=Store(sys.argv[1]);store.confirm('self','https://example.org',{},True,True,seed_profiles=['https://example.org'])
class WaitingEngine:
 def __init__(self,*args,progress,**kwargs):self.progress=progress
 def run(self):
  receipt=Response('https://example.org',200,'<title>Owned offline test profile</title>',{'content-type':'text/html'},'2026-01-01','ok')
  Transport(sys.argv[1],'offline').put(receipt)
  self.progress(dict(state='loading',subject_id='self',subject_name='https://example.org',mode='offline',graph=dict(nodes=[dict(url='https://example.org')],edges=[]),events=[dict(state='ok',url=receipt.url,body_hash=receipt.body_hash)]))
  time.sleep(60)
server.Engine=WaitingEngine
server.serve(store,sys.argv[1],int(sys.argv[2]))
"""
            port=self.port();base='http://127.0.0.1:'+str(port)
            process=subprocess.Popen([sys.executable,'-c',script,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS)
            def get(path,token):
                with urllib.request.urlopen(urllib.request.Request(base+path,headers={'X-Session-Token':token})) as r:return json.load(r)
            def scan(data,token):
                with urllib.request.urlopen(urllib.request.Request(base+'/api/scans',data=json.dumps(data).encode(),headers={'X-Session-Token':token,'Content-Type':'application/json'})) as r:return json.load(r)
            try:
                token=self.wait_server(process,base)
                run_id=scan(dict(subject_id='self',mode='offline'),token)['run_id']
                for _ in range(100):
                    saved=Store(directory).run(run_id)
                    if saved['graph']['nodes']:break
                    time.sleep(.02)
                self.assertTrue(saved['graph']['nodes'])
                created=next(r['created_at'] for r in Store(directory).runs() if r['id']==run_id)
                contender=subprocess.run([sys.executable,'-m','unincognito','--data',directory,'serve','--cache',directory,'--port',str(self.port())],capture_output=True,text=True,timeout=10,creationflags=FLAGS)
                self.assertNotEqual(contender.returncode,0)
                self.assertIn('Another server owns',contender.stderr)
                self.assertEqual(Store(directory).run(run_id)['state'],'loading')
                process.kill();process.wait(timeout=10)
                process=subprocess.Popen([sys.executable,'-m','unincognito','--data',directory,'serve','--cache',directory,'--port',str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS)
                token=self.wait_server(process,base)
                recovered=get('/api/runs/'+run_id,token)
                self.assertEqual(recovered['state'],'interrupted')
                self.assertEqual(recovered['graph'],saved['graph'])
                self.assertEqual(recovered['events'],saved['events'])
                self.assertEqual(get('/api/active-scan',token),{})
                self.assertEqual(get('/api/interrupted-scans',token)[0]['run_id'],run_id)
                self.assertEqual(next(r['created_at'] for r in Store(directory).runs() if r['id']==run_id),created)
                with self.assertRaises(urllib.error.HTTPError) as denied:scan(dict(subject_id='self',mode='live',restart_of=run_id),token)
                self.assertEqual(denied.exception.code,400)
                new_id=scan(dict(subject_id='self',mode='offline',restart_of=run_id),token)['run_id']
                self.assertNotEqual(new_id,run_id)
                for _ in range(100):
                    result=get('/api/runs/'+new_id,token)
                    if result['state']!='loading':break
                    time.sleep(.03)
                self.assertNotEqual(result['state'],'loading')
                self.assertEqual(result['restart_of'],run_id)
                self.assertEqual(result['requests'],0)
                self.assertEqual(get('/api/runs/'+run_id,token)['state'],'interrupted')
                self.assertEqual(get('/api/interrupted-scans',token),[])
            finally:
                if process.poll() is None:process.terminate()
                process.wait(timeout=10)

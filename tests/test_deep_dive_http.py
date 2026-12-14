import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SERVER_SCRIPT=r'''
import asyncio,json,sys
from pathlib import Path
from unincognito.store import Store
from unincognito.engine import Engine
from unincognito.net import Transport,Response
from unincognito.providers import Providers
import unincognito.server as server
root=Path(sys.argv[1]);store=Store(root/'db')
context={'occupation':'Student','college':'Example College'}
store.enroll_digest('self','SYNTHETIC QA Student',context,'0'*64,'synthetic fixture',True,'2026-01-01T00:00:00+00:00',synthetic=True)
store.confirm('owned','Owned test identity',context,True,True,self_owned=True,seed_profiles=['https://example.org'])
store.confirm('third-party','Historical third party',context,True,True)
parent=Engine(store,'self',root/'cache','offline')
seed='https://github.com/distinctalias'
response=Response('https://example.org/fixture',200,'Synthetic indexed profile',{},'2026-01-01T00:00:00+00:00','ok')
parent.net.put(response);parent.net.log(response,cached=True)
parent.add(seed,parent.root,'seed',response,'Synthetic indexed profile',4)
previous=parent.result(final=True);previous.update(run_id='original',requests=150,elapsed_seconds=240)
if store.run('original') is None:store.save_run('original','self',previous)
else:previous=store.run('original')
def put(url,data):parent.net.put(Response(url,200,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00+00:00','ok','SYNTHETIC offline fixture'))
put('https://api.github.com/users/distinctalias',{'login':'distinctalias','type':'User','name':'SYNTHETIC QA Student','bio':'Example College','blog':'https://dev.to/distinctalias'})
put('https://api.github.com/users/distinctalias/social_accounts',[])
put('https://dev.to/api/users/by_username?url=distinctalias',{'username':'distinctalias','name':'SYNTHETIC QA Student','summary':'Example College'})
class SlowFixtureProviders(Providers):
 async def async_discover(self,name):
  with (root/'name-search-calls.log').open('a') as stream:stream.write(name+'\n')
  return await super().async_discover(name)
 async def async_profile(self,url):
  with (root/'profile-calls.log').open('a') as stream:stream.write(url+'\n')
  if url=='https://gitlab.com/distinctalias':
   for _ in range(1000):
    if (root/'release-slow-probe').exists():break
    await asyncio.sleep(.02)
   else:raise RuntimeError('Synthetic probe gate was not released')
  return await super().async_profile(url)
class FixtureEngine(Engine):
 def __init__(self,*args,**kwargs):
  if kwargs.get('expansion_from'):
   (root/'dive-loading.json').write_text(json.dumps(store.run(kwargs['expansion_id'])['limits']))
  super().__init__(*args,**kwargs)
  carried_events=self.net.events
  self.net=Transport(root/'cache','offline',budget=self.request_limit,authorize=lambda:store.authorize(self.subject_id,'offline'))
  # Preserve the earlier events; the transport itself can only replay fixtures.
  if self.expansion:
   self.net.events=carried_events
   self._expansion_event_offset=len(self.net.events)
  self.providers=SlowFixtureProviders(self.net,'brave')
server.Engine=FixtureEngine
server.serve(store,root/'cache',int(sys.argv[2]))
'''


class DeepDiveHttpTests(unittest.TestCase):
    def test_killed_expansion_restarts_from_its_profile_without_repeating_name_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            def launch():
                return subprocess.Popen([sys.executable,'-c',SERVER_SCRIPT,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            process=launch();base=f'http://127.0.0.1:{port}'
            def session():
                for _ in range(150):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:return json.load(response)['token']
                    except OSError:
                        if process.poll() is not None:self.fail('fixture process exited')
                        time.sleep(.03)
                self.fail('fixture startup timed out')
            token=session()
            def get(path):
                with urllib.request.urlopen(urllib.request.Request(base+path,headers={'X-Session-Token':token})) as response:return json.load(response)
            def post(data):
                with urllib.request.urlopen(urllib.request.Request(base+'/api/scans',headers={'X-Session-Token':token,'Content-Type':'application/json'},data=json.dumps(data).encode())) as response:return json.load(response)
            try:
                first=post(dict(subject_id='self',mode='offline',occupation='Student',deep_dive_of='original',node_url='https://github.com/distinctalias',confirm_own_profile=True))['run_id']
                for _ in range(200):
                    partial=get('/api/runs/'+first)
                    if any(n['url']=='https://dev.to/distinctalias' and n['state']=='ok' for n in partial['graph']['nodes']):break
                    time.sleep(.02)
                self.assertEqual(partial['state'],'loading')
                self.assertEqual(json.loads((root/'dive-loading.json').read_text())['requests'],150)
                self.assertTrue(partial['expansion_ledger']['findings'])
                process.kill();process.wait(timeout=10)
                from unincognito.store import Store
                committed=Store(root/'db').run(first)
                self.assertTrue({edge['id'] for edge in partial['expansion_ledger']['findings']}<=
                    {edge['id'] for edge in committed['expansion_ledger']['findings']})
                process=launch();token=session()
                interrupted=get('/api/runs/'+first)
                self.assertEqual(interrupted['state'],'interrupted')
                self.assertEqual(interrupted['expansion']['state'],'interrupted')
                self.assertEqual(interrupted['expansion_ledger'],committed['expansion_ledger'])
                (root/'release-slow-probe').touch()
                second=post(dict(subject_id='self',mode='offline',restart_of=first,occupation='Student'))['run_id']
                for _ in range(200):
                    completed=get('/api/runs/'+second)
                    if completed['state']!='loading':break
                    time.sleep(.02)
                self.assertNotEqual(completed['state'],'loading')
                self.assertNotEqual(completed['state'],'error',completed.get('error'))
                self.assertEqual(completed['expansion']['seed_url'],'https://github.com/distinctalias')
                self.assertEqual(completed['expansion']['parent_run_id'],first)
                self.assertEqual(completed['expansion']['request_budget'],150)
                self.assertTrue(any(n['url']=='https://dev.to/distinctalias' for n in completed['graph']['nodes']))
                self.assertFalse((root/'name-search-calls.log').exists())
                self.assertEqual(len(get('/api/expansions?'+urllib.parse.urlencode({'subject_id':'self','node_url':'https://github.com/distinctalias'}))),2)
            finally:
                (root/'release-slow-probe').touch()
                if process.poll() is None:process.terminate()
                process.wait(timeout=10)

    def test_async_accepted_then_committed_graph_streams_history_and_replay_with_no_external_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            process=subprocess.Popen([sys.executable,'-c',SERVER_SCRIPT,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base=f'http://127.0.0.1:{port}'
            try:
                for _ in range(100):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('fixture server exited')
                        time.sleep(.03)
                else:self.fail('fixture server did not start')
                headers={'X-Session-Token':token,'Content-Type':'application/json'}
                def get(path):
                    with urllib.request.urlopen(urllib.request.Request(base+path,headers=headers)) as response:return json.load(response)
                def post(data):
                    with urllib.request.urlopen(urllib.request.Request(base+'/api/scans',headers=headers,data=json.dumps(data).encode())) as response:return response.status,json.load(response)
                subjects={subject['id']:subject for subject in get('/api/subjects')}
                self.assertTrue(subjects['owned']['operator_is_subject'])
                self.assertEqual(subjects['owned']['seed_profiles'],['https://example.org'])
                self.assertFalse(subjects['third-party']['operator_is_subject'])
                payload=dict(subject_id='self',mode='offline',occupation='Student',deep_dive_of='original',node_url='https://github.com/distinctalias',confirm_own_profile=True)
                for change in ({'confirm_own_profile':False},{'node_url':'https://github.com/foreign'},{'occupation':'Physician'},{'mode':'live'}):
                    with self.subTest(change=change),self.assertRaises(urllib.error.HTTPError) as denied:post(dict(payload,**change))
                    self.assertEqual(denied.exception.code,400)
                self.assertFalse((root/'profile-calls.log').exists())
                status,job=post(payload);self.assertEqual(status,202);run_id=job['run_id']
                for _ in range(200):
                    snapshot=get('/api/runs/'+run_id)
                    if any(node['url']=='https://dev.to/distinctalias' and node['state']=='ok' for node in snapshot['graph']['nodes']):break
                    time.sleep(.02)
                else:self.fail('fast platform did not stream before slow probe finished')
                self.assertEqual(snapshot['state'],'loading')
                self.assertEqual(snapshot['expansion']['request_budget'],150)
                self.assertTrue(snapshot['expansion_ledger']['findings'])
                self.assertEqual(get('/api/active-scan')['run_id'],run_id)
                self.assertEqual(get('/api/runs/original')['requests'],150)
                with self.assertRaises(urllib.error.HTTPError) as conflict:post(payload)
                self.assertEqual(conflict.exception.code,409)
                (root/'release-slow-probe').touch()
                for _ in range(200):
                    result=get('/api/runs/'+run_id)
                    if result['state']!='loading':break
                    time.sleep(.02)
                self.assertNotEqual(result['state'],'loading')
                self.assertNotEqual(result['state'],'error',result.get('error'))
                history=get('/api/expansions?'+urllib.parse.urlencode({'subject_id':'self','node_url':payload['node_url']}))
                self.assertEqual(history[0]['run_id'],run_id)
                self.assertEqual(history[0]['state'],result['state'])
                self.assertEqual(result['requests'],0)
                before=(root/'profile-calls.log').read_text()
                self.assertEqual(get('/api/runs/'+run_id)['expansion_ledger'],result['expansion_ledger'])
                self.assertEqual((root/'profile-calls.log').read_text(),before)
                self.assertEqual(get('/api/runs/original')['expansion_history'],[])
            finally:
                (root/'release-slow-probe').touch()
                if process.poll() is None:process.terminate()
                process.wait(timeout=10)

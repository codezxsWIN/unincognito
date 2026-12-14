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


class ReviewHttpTests(unittest.TestCase):
    def test_live_api_enforces_brief_approval_and_saved_review_without_external_network(self):
        with tempfile.TemporaryDirectory() as directory:
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            script=r'''
import json,sys
from pathlib import Path
from urllib.parse import urlencode
from unincognito.store import Store
from unincognito.net import Transport,Response,search_url
from unincognito.providers import Providers
from unincognito.engine import Engine
import unincognito.server as server
root=Path(sys.argv[1]);store=Store(root/'db')
store.confirm('self','Alex Common',{'college':'Example College','occupation':'Student'},True,True,self_owned=True)
store.confirm('incomplete','Alex Common',{},True,True,self_owned=True)
store.confirm('legacy','Alex Common',{'college':'Example College','occupation':'Student'},True,True)
net=Transport(root/'cache','offline')
def save(url,data,status=200):net.put(Response(url,status,json.dumps(data),{'content-type':'application/json'},'2026-11-15','ok' if status==200 else 'absent'))
save('https://api.github.com/search/users?'+urlencode({'q':'"Alex Common" in:fullname','per_page':10}),{'items':[]})
save('https://gitlab.com/api/v4/users?'+urlencode({'search':'Alex Common','per_page':10}),[])
hits=[{'url':'https://github.com/studentalias','title':'Alex Common - Student at Example College'},
      {'url':'https://clinic.example.org/doctor/alex-common','title':'Dr Alex Common, consultant physician'}]
for query in ['"Alex Common" "Example College" "Student"','"Alex Common" "Example College"']:save(search_url(query),{'web':{'results':hits}})
save('https://api.github.com/users/studentalias',{'login':'studentalias','type':'User','name':'Alex Common','bio':'Student Example College'})
save('https://api.github.com/users/studentalias/social_accounts',[])
save('https://api.github.com/repos/studentalias/studentalias/readme',{},404)
class TrackingProviders(Providers):
 async def async_profile(self,url):
  with (root/'profile-calls.log').open('a') as stream:stream.write(url+'\n')
  return await super().async_profile(url)
class OfflineReviewEngine(Engine):
 def __init__(self,*args,**kwargs):
  if kwargs.get('review_from'):
   (root/'review-loading.json').write_text(json.dumps(store.run(kwargs['expansion_id'])['limits']))
  # Exercise the explicitly requested shortlist path, independently of the
  # live engine's default branching mode.
  kwargs['review_only']=kwargs.get('review_from') is None
  super().__init__(*args,**kwargs)
  self.net.mode='offline'
  self.providers=TrackingProviders(self.net,'brave')
server.Engine=OfflineReviewEngine
server.serve(store,root/'cache',int(sys.argv[2]))
'''
            process=subprocess.Popen([sys.executable,'-c',script,directory,str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base=f'http://127.0.0.1:{port}'
            try:
                for _ in range(100):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('review test server exited')
                        time.sleep(.03)
                else:self.fail('review test server did not start')
                headers={'X-Session-Token':token,'Content-Type':'application/json'}
                def action(path,data):
                    with urllib.request.urlopen(urllib.request.Request(base+path,headers=headers,data=json.dumps(data).encode())) as response:return json.load(response)
                def get(path):
                    with urllib.request.urlopen(urllib.request.Request(base+path,headers=headers)) as response:return json.load(response)
                def post(data):
                    with urllib.request.urlopen(urllib.request.Request(base+'/api/scans',headers=headers,data=json.dumps(data).encode())) as response:return json.load(response)
                def completed(run_id):
                    for _ in range(100):
                        result=get('/api/runs/'+run_id)
                        if result['state']!='loading':return result
                        time.sleep(.02)
                    self.fail('review phase did not complete')
                with self.assertRaises(urllib.error.HTTPError) as denied:action('/api/ownership',{'subject_id':'legacy','self_owned':False})
                self.assertEqual(denied.exception.code,400)
                self.assertTrue(action('/api/ownership',{'subject_id':'legacy','self_owned':True})['operator_is_subject'])
                with self.assertRaises(urllib.error.HTTPError) as denied:action('/api/enroll',{'name':'Example Adult','context':{},'adult':True,'consent_confirmed':False})
                self.assertEqual(denied.exception.code,400)
                consenting=action('/api/enroll',{'name':'Consenting Adult','context':{},'adult':True,'consent_confirmed':True,'self_owned':False})
                self.assertFalse(next(s for s in get('/api/subjects') if s['id']==consenting['id'])['operator_is_subject'])
                self.assertTrue(action('/api/enroll',{'name':'Example Adult','context':{},'adult':True,'consent_confirmed':True,'self_owned':True})['id'].startswith('self-'))
                with self.assertRaises(urllib.error.HTTPError) as denied:post({'subject_id':'incomplete','mode':'live'})
                self.assertEqual(denied.exception.code,400)
                self.assertFalse((Path(directory)/'profile-calls.log').exists())
                first=completed(post({'subject_id':'self','mode':'live','occupation':'Student'})['run_id'])
                self.assertEqual(first['state'],'awaiting-review')
                self.assertFalse((Path(directory)/'profile-calls.log').exists())
                self.assertEqual(get('/api/pending-review')['run_id'],first['run_id'])
                # Persist a non-default allowance to expose a loading snapshot
                # that silently advertises the current default instead.
                from unincognito.store import Store
                first['limits'].update(requests=37,seconds=300,nodes=19,hops=2,searches=12)
                Store(Path(directory)/'db').save_run(first['run_id'],'self',first)
                with self.assertRaises(urllib.error.HTTPError) as denied:post({'subject_id':'self','mode':'live','occupation':'Student','review_of':first['run_id'],'approved_urls':['https://github.com/outsider']})
                self.assertEqual(denied.exception.code,400)
                second=completed(post({'subject_id':'self','mode':'live','occupation':'Student','review_of':first['run_id'],'approved_urls':['https://github.com/studentalias']})['run_id'])
                self.assertEqual(json.loads((Path(directory)/'review-loading.json').read_text()),first['limits'])
                self.assertEqual(second['limits'],first['limits'])
                calls=(Path(directory)/'profile-calls.log').read_text().splitlines()
                self.assertIn('https://github.com/studentalias',calls)
                self.assertNotIn('https://clinic.example.org/doctor/alex-common',calls)
                doctor=next(n for n in second['graph']['nodes'] if 'clinic.example.org' in n['url'])
                self.assertEqual(doctor['operator_decision'],'excluded');self.assertNotEqual(doctor['state'],'absent')
                self.assertEqual(get('/api/runs/'+first['run_id'])['state'],'reviewed')
                self.assertIn('choices recorded',get('/api/runs/'+first['run_id'])['stage'])
                self.assertNotEqual(second['state'],'error',second.get('error'))
                new_shortlist=completed(post({'subject_id':'self','mode':'live','occupation':'Student'})['run_id'])
                self.assertEqual(new_shortlist['state'],'awaiting-review')
                self.assertEqual(get('/api/pending-review')['run_id'],new_shortlist['run_id'])
                third=completed(post({'subject_id':'self','mode':'live','occupation':'Student','review_of':new_shortlist['run_id'],'approved_urls':[]})['run_id'])
                self.assertNotEqual(third['state'],'awaiting-review')
                self.assertEqual(get('/api/pending-review'),{})
                self.assertEqual((Path(directory)/'profile-calls.log').read_text().splitlines(),calls)
            finally:
                if process.poll() is None:process.terminate()
                process.wait(timeout=10)

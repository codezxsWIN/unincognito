"""Ownership statements persist independently from machine-scored observations."""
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

from unincognito.engine import Engine
from unincognito.model import Candidate
from unincognito.store import Store
from process_helpers import server_directory


def prepare(directory):
    root=Path(directory);store=Store(root/'db')
    store.confirm('adult','Example Adult',{'occupation':'Student'},True,True)
    engine=Engine(store,'adult',root/'cache','offline')
    node=Candidate('https://github.com/example-alias',state='ok',operator_decision='needs_review')
    engine.nodes[node.url]=node
    result=engine.result(final=True)
    store.save_run('saved','adult',result)
    return store,result,node.url


class AccountConfirmationTests(unittest.TestCase):
    def test_confirm_and_withdraw_preserve_every_machine_field_and_history(self):
        with tempfile.TemporaryDirectory() as directory:
            store,original,url=prepare(directory)
            confirmed=store.confirm_account('saved',url,True)
            self.assertEqual(confirmed['graph'],original['graph'])
            self.assertEqual(confirmed['requests'],original['requests'])
            event=confirmed['operator_confirmations'][-1]
            self.assertEqual(event['consent_sha256'],original['consent_sha256'])
            self.assertEqual(event['decision'],'confirmed');self.assertFalse(event['adds_machine_evidence'])
            self.assertTrue(event['confirmed_at'])
            withdrawn=store.confirm_account('saved',url,False)
            self.assertEqual(withdrawn['graph'],original['graph'])
            self.assertEqual([e['decision'] for e in withdrawn['operator_confirmations']],['confirmed','withdrawn'])
            self.assertEqual(store.run('saved')['operator_confirmations'],withdrawn['operator_confirmations'])

    def test_missing_account_loading_and_nonboolean_actions_do_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            store,original,url=prepare(directory)
            for target,value in [('https://github.com/another-account',True),(url,'true'),(url,None)]:
                with self.assertRaises(ValueError):store.confirm_account('saved',target,value)
                self.assertEqual(store.run('saved'),original)
            store.save_run('active','adult',dict(original,state='loading'))
            with self.assertRaises(ValueError):store.confirm_account('active',url,True)

    def test_consent_changes_and_revocation_do_not_accept_a_statement(self):
        with tempfile.TemporaryDirectory() as directory:
            store,original,url=prepare(directory)
            changed=dict(original,consent_sha256='0'*64);store.save_run('old','adult',changed)
            with self.assertRaises(PermissionError):store.confirm_account('old',url,True)
            store.revoke('adult')
            with self.assertRaises(PermissionError):store.confirm_account('saved',url,True)
            self.assertEqual(store.run('saved'),original)

    def test_review_and_deep_dive_carry_statements_without_turning_them_into_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            store,original,url=prepare(directory)
            saved=store.confirm_account('saved',url,True)
            for kwargs in [dict(review_from=saved,approved_urls=[url]),
                           dict(expansion_from=saved,expansion_seed=url,expansion_confirmed=True)]:
                engine=Engine(store,'adult',Path(directory)/'cache','offline',**kwargs)
                actual=engine.result()
                self.assertEqual(actual['operator_confirmations'],saved['operator_confirmations'])
                self.assertEqual(actual['graph']['edges'],original['graph']['edges'])
                self.assertEqual(actual['graph']['nodes'][0]['score'],original['graph']['nodes'][0]['score'])
                actual['operator_confirmations'][0]['statement']='local copy only'
                self.assertNotEqual(saved['operator_confirmations'][0]['statement'],'local copy only')

    def test_real_local_http_action_and_reload_require_the_local_session(self):
        with server_directory() as directory:
            store,original,url=prepare(directory)
            with socket.socket() as pick:pick.bind(('127.0.0.1',0));port=pick.getsockname()[1]
            script="from pathlib import Path;import sys;from unincognito.store import Store;from unincognito.server import serve;p=Path(sys.argv[1]);serve(Store(p/'db'),p/'cache',int(sys.argv[2]))"
            process=subprocess.Popen([sys.executable,'-c',script,directory,str(port)],stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            base=f'http://127.0.0.1:{port}'
            try:
                token=''
                for _ in range(150):
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=1) as response:token=json.load(response)['token']
                        break
                    except OSError:
                        if process.poll() is not None:self.fail('Local HTTP server exited')
                        time.sleep(.03)
                self.assertTrue(token)
                payload=json.dumps(dict(run_id='saved',account_url=url,confirmed=True)).encode()
                def request(auth=True):
                    headers={'Content-Type':'application/json'}
                    if auth:headers['X-Session-Token']=token
                    return urllib.request.urlopen(urllib.request.Request(base+'/api/account-confirmation',data=payload,headers=headers),timeout=5)
                with self.assertRaises(urllib.error.HTTPError) as failure:request(False)
                self.assertEqual(failure.exception.code,403)
                with request() as response:result=json.load(response)
                self.assertEqual(result['graph'],original['graph'])
                with urllib.request.urlopen(urllib.request.Request(base+'/api/runs/saved',headers={'X-Session-Token':token}),timeout=5) as response:reloaded=json.load(response)
                self.assertEqual(reloaded['operator_confirmations'],result['operator_confirmations'])
                self.assertEqual(Store(Path(directory)/'db').run('saved')['graph'],original['graph'])
            finally:
                process.terminate();process.wait(timeout=10)

    def test_legacy_confirmation_only_carries_from_its_original_run_and_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            store,original,url=prepare(directory)
            saved=store.confirm_account('saved',url,True)
            legacy=dict(saved['operator_confirmations'][0]);legacy.pop('consent_sha256')
            saved['operator_confirmations']=[legacy]
            engine=Engine(store,'adult',Path(directory)/'cache','offline',use_prior_hints=False)
            engine.restore_operator_confirmations(saved)
            self.assertEqual(engine.operator_confirmations[0]['consent_sha256'],original['consent_sha256'])
            self.assertNotIn('consent_sha256',legacy)
            for alteration in [dict(run_id='different-run'),dict(consent_sha256='0'*64),dict(subject_id='another-subject')]:
                engine=Engine(store,'adult',Path(directory)/'cache','offline',use_prior_hints=False)
                engine.restore_operator_confirmations(dict(saved,**alteration))
                self.assertEqual(engine.operator_confirmations,[])

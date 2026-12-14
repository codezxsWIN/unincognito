import tempfile
import unittest
from pathlib import Path

from unincognito.store import Store


class PriorWebLeadsTests(unittest.TestCase):
    def test_only_sourced_matching_consent_web_urls_become_hints(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db')
            url='https://in.bold.pro/my/synthetic-person'
            row=dict(target=url,source_url='https://search.example/query',quote='Synthetic person',
                     source_hash='a'*64,fetched_at='2026-01-01T00:00:00Z')
            node=dict(url=url,platform='web',observed_urls=[url],operator_decision='',evidence=[row])
            result=dict(subject_id='one',consent_sha256='consent',mode='live',state='partial',graph=dict(nodes=[node]))
            store.save_run('run1','one',result)
            hints=store.prior_observed_web_urls('one','consent','live','in.bold.pro')
            self.assertEqual([x['url'] for x in hints],[url])
            self.assertEqual(hints[0]['prior_run_id'],'run1')
            self.assertEqual(store.prior_observed_web_urls('two','consent','live','in.bold.pro'),[])
            self.assertEqual(store.prior_observed_web_urls('one','other','live','in.bold.pro'),[])
            self.assertEqual(store.prior_observed_web_urls('one','consent','offline','in.bold.pro'),[])
            self.assertEqual(store.prior_observed_web_urls('one','consent','live','evil.example'),[])
            node['evidence'][0]['source_hash']='not-a-hash'
            store.save_run('run2','two',dict(result,subject_id='two'))
            self.assertEqual(store.prior_observed_web_urls('two','consent','live','in.bold.pro'),[])

if __name__=='__main__':unittest.main()

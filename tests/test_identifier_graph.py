import json
import tempfile
import unittest
from pathlib import Path
from unincognito.engine import Engine
from unincognito.store import Store
from unincognito.net import Response
from unincognito.evaluation import metrics

OWNER='123456789012345678'
SOURCE='https://discord.com/users/'+OWNER


class IdentifierGraphTests(unittest.TestCase):
    def engine(self,directory,max_nodes=45):
        store=Store(directory/'db');store.confirm('self',SOURCE,{},True,True,seed_profiles=[SOURCE])
        engine=Engine(store,'self',directory/'cache','offline',disabled=('handle','email','proof'),max_nodes=max_nodes)
        for endpoint,payload in [('/users/@me',{'id':OWNER,'username':'Source'}),
            ('/users/@me/connections',[{'type':'xbox','id':ident,'name':'SameLabel','verified':True,'visibility':1} for ident in ('111','222')])]:
            engine.net.put(Response('https://discord.com/api/v10'+endpoint+'#account='+OWNER,200,json.dumps(payload),{},'2026-01-01T00:00:00Z','ok'))
        return engine

    def test_two_ids_with_one_display_name_are_distinct_unscored_graph_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));run=engine.run()
            nodes=[n for n in run['graph']['nodes'] if n.get('kind')=='linked_identifier']
            self.assertEqual(len(nodes),2)
            self.assertEqual({n['account_id'] for n in nodes},{'111','222'})
            self.assertTrue(all(n['calculation']['identity_probability'] is None for n in nodes))
            self.assertTrue(all(n['url'].startswith('urn:') for n in nodes))
            self.assertTrue(all(e['confidence'] is None for e in run['graph']['edges'] if e['target'].startswith('urn:')))
            self.assertEqual(len(engine.nodes),1) # IDs never become fetchable Candidate URLs.
            self.assertEqual(run['requests'],0)

    def test_graph_budget_preserves_full_connection_records(self):
        with tempfile.TemporaryDirectory() as directory:
            run=self.engine(Path(directory),max_nodes=2).run()
            self.assertEqual(len(run['graph']['nodes']),2)
            self.assertEqual(run['graph']['identifier_nodes_omitted'],1)
            self.assertEqual(len(run['connections']),2)

    def test_identifier_nodes_do_not_pollute_url_account_evaluation(self):
        with tempfile.TemporaryDirectory() as directory:
            run=self.engine(Path(directory)).run()
            result=metrics([run],{'subjects':{'self':{'accounts':[]}}})
            self.assertEqual(result['cases'][0]['wrong_candidates'],[])
            self.assertEqual(len(result['cases'][0]['linked_identifiers']),2)
            self.assertIsNone(result['candidate_precision'])


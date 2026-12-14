import json
import tempfile
import unittest
from pathlib import Path
from unincognito.model import Candidate, identity
from unincognito.net import Response, Transport, run_sync
from unincognito.providers import Providers
from unincognito.engine import Engine
from unincognito.store import Store
from unincognito.connections import audit_connections

SOURCE='https://fedi.example.org/@PublicAlias'
ENDPOINT='https://fedi.example.org/api/v1/accounts/lookup?acct=PublicAlias'


def account(fields, **changes):
    return dict(id='local-account-123', username='PublicAlias', url=SOURCE,
                display_name='Public Example', fields=fields, note='', **changes)


class FederatedProfilesTests(unittest.TestCase):
    def test_reciprocal_link_audit_preserves_both_sources_without_identity_probability(self):
        a=dict(source_account=SOURCE,target_url='https://person.example.org',source_url=ENDPOINT,
               source_hash='api-hash',fetched_at='2026-01-01T00:00:00Z',quote='field quote',provider_verified=True,identity_probability=None)
        b=dict(source_account='https://person.example.org',target_url=SOURCE,source_url='https://person.example.org',
               source_hash='html-hash',fetched_at='2026-01-01T00:00:00Z',quote='rel=me anchor',identity_probability=None)
        result=audit_connections([a,b])
        self.assertTrue(all(c['connection_status']=='reciprocal_links_observed' for c in result))
        self.assertEqual(result[0]['reciprocal_evidence']['source_hash'],'html-hash')
        self.assertIsNone(result[0]['identity_probability'])
        self.assertNotIn('reciprocal_evidence',a)

    def test_one_way_verified_connection_does_not_imply_observed_reciprocity(self):
        result=audit_connections([dict(source_account=SOURCE,target_url='https://person.example.org',provider_verified=True)])
        self.assertEqual(result[0]['connection_status'],'provider_reports_verified')
        self.assertIsNone(result[0]['reciprocal_evidence'])

    def profile(self, data):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        net=Transport(directory.name,'offline')
        net.put(Response(ENDPOINT,200,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00Z','ok'))
        return run_sync(Providers(net).async_federated_profile(SOURCE,'PublicAlias')),net

    def test_live_shape_profile_recognition_does_not_call_a_status_an_account(self):
        self.assertEqual(identity(SOURCE),('federated','PublicAlias'))
        self.assertEqual(identity(SOURCE+'/12345')[0],'web')
        self.assertEqual(identity('https://youtube.com/@PublicAlias')[0],'youtube')
        self.assertEqual(identity('https://medium.com/@PublicAlias')[0],'medium')

    def test_verified_field_retains_timestamp_source_id_and_exact_field_data(self):
        field={'name':'Homepage','value':'<a href="https://person.example.org">Website</a>',
               'verified_at':'2025-01-01T00:00:00Z'}
        page,net=self.profile(account([field]))
        record=page.connections[0]
        self.assertTrue(record['provider_verified'])
        self.assertEqual(record['source_account_id'],'local-account-123')
        self.assertEqual(json.loads(record['quote']),field)
        self.assertIsNone(record['identity_probability'])
        self.assertTrue(page.links[0][2])
        self.assertEqual(net.used,0)

    def test_unverified_field_is_retained_without_ownership_promotion(self):
        page,_=self.profile(account([{'name':'Interesting channel','value':'<a href="https://twitch.tv/otheralias">Channel</a>','verified_at':None}]))
        self.assertFalse(page.connections[0]['provider_verified'])
        self.assertFalse(page.links[0][2])

    def test_missing_verification_metadata_remains_unknown(self):
        page,_=self.profile(account([{'name':'Code','value':'<a href="https://github.com/otheralias">Code</a>'}]))
        self.assertIsNone(page.connections[0]['provider_verified'])

    def test_ambiguous_or_future_timestamps_do_not_verify_all_links(self):
        for stamp,value in [('2025-01-01T00:00:00Z','<a href="https://one.example.org">One</a><a href="https://two.example.org">Two</a>'),
                            ('2999-01-01T00:00:00Z','<a href="https://one.example.org">One</a>'),
                            ('not a date','<a href="https://one.example.org">One</a>')]:
            page,_=self.profile(account([{'name':'Links','value':value,'verified_at':stamp}]))
            self.assertTrue(all(c['provider_verified'] is None for c in page.connections))
            self.assertFalse(any(link[2] for link in page.links))

    def test_foreign_account_and_bad_urls_are_not_accepted(self):
        for key,value in [('username','SomeoneElse'),('url','https://other.example.org/@PublicAlias'),('url',None)]:
            data=account([]);data[key]=value
            page,net=self.profile(data)
            self.assertEqual(page.response.state,'unknown')
            self.assertFalse(page.name)
            self.assertEqual(net.events[0]['state'],'unknown')

    def test_restricted_api_is_retained_without_html_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            net.put(Response(ENDPOINT,403,'Forbidden',{},'2026-01-01T00:00:00Z','blocked'))
            net.put(Response(SOURCE,200,'<title>Public fallback</title>',{'content-type':'text/html'},'2026-01-01T00:00:00Z','ok'))
            page=Providers(net).profile(SOURCE)
            self.assertEqual(page.response.state,'blocked')
            self.assertFalse(page.name)
            self.assertEqual(len(net.events),1)
            self.assertEqual(net.events[0]['state'],'blocked')

    def test_unknown_server_can_use_public_html_when_the_lookup_route_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            net.put(Response(ENDPOINT,404,'API route unavailable',{},'2026-01-01T00:00:00Z','absent'))
            net.put(Response(SOURCE,200,'<title>Public HTML profile</title>',{'content-type':'text/html'},'2026-01-01T00:00:00Z','ok'))
            page=Providers(net).profile(SOURCE)
            self.assertEqual(page.name,'Public HTML profile')
            self.assertEqual([event['status'] for event in net.events],[404,200])

    def test_graph_connection_is_not_a_100_percent_identity_score(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory);store=Store(directory/'db')
            store.confirm('self',SOURCE,{},True,True,seed_profiles=[SOURCE])
            engine=Engine(store,'self',directory/'cache','offline',disabled=('handle','email','proof'))
            data=account([{'name':'Code','value':'<a href="https://github.com/otheralias">Code</a>','verified_at':'2025-01-01T00:00:00Z'}])
            engine.net.put(Response(ENDPOINT,200,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00Z','ok'))
            engine.net.put(Response('https://api.github.com/users/otheralias',200,'{"login":"otheralias","type":"User"}',{'content-type':'application/json'},'2026-01-01T00:00:00Z','ok'))
            run=engine.run()
            node=next(n for n in run['graph']['nodes'] if n['platform']=='github')
            self.assertTrue(node['evidence'][0]['connection']['provider_verified'])
            self.assertLessEqual(node['score'],.84)
            self.assertEqual(run['connections'][0]['verification_timestamp'],'2025-01-01T00:00:00Z')


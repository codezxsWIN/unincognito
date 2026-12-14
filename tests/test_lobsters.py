"""Synthetic contracts from Lobsters' published user schema, not live acceptance."""
import json,tempfile,unittest
from unincognito.model import canonical,source_family
from unincognito.net import Transport,Response
from unincognito.platform_registry import platforms,identify_profile
from unincognito.providers import Providers

PROFILE='https://lobste.rs/~synthetic-user'


class LobstersTests(unittest.TestCase):
    def record(self,**changes):
        data=dict(username='synthetic-user',created_at='2020-01-02T00:00:00.000Z',
                  is_admin=False,is_moderator=False,karma=23,homepage='https://example.org',
                  about='<p>Synthetic biography. Credit: <a href="https://github.com/mentor">mentor</a></p>')
        data.update(changes);return data

    def profile(self,data,status=200):
        platform=next(p for p in platforms() if p.id=='lobsters')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state='ok' if status==200 else 'absent' if status in (404,410) else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'unavailable'
            net.put(Response(platform.endpoint('synthetic-user'),status,data if isinstance(data,str) else json.dumps(data),
                {'content-type':'application/json'},'2026-11-17T00:00:00+00:00',state))
            page=Providers(net).profile(PROFILE)
            self.assertEqual(net.http_attempts,[])
            return page

    def test_registry_uses_published_tilde_json_route_and_valid_username_syntax(self):
        platform=next(p for p in platforms() if p.id=='lobsters')
        self.assertEqual(platform.target('synthetic-user'),PROFILE)
        self.assertEqual(platform.endpoint('synthetic-user'),PROFILE+'.json')
        self.assertEqual(identify_profile(PROFILE)[1],'synthetic-user')
        self.assertIsNone(identify_profile('https://lobste.rs/u/synthetic-user'))
        for name in ('has.dot','_starts_wrong','a'*26):self.assertIsNone(platform.target(name))

    def test_bound_json_fields_and_published_connections_have_sourced_quotes(self):
        page=self.profile(self.record(github_username='CodeAlias',mastodon_username='localname',invited_by_user='not-a-linked-account'))
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'synthetic-user')
        links={url:hard for url,_,hard in page.links}
        self.assertTrue(links['https://github.com/CodeAlias']);self.assertTrue(links['https://example.org'])
        self.assertFalse(links['https://github.com/mentor'])
        self.assertFalse(any('mastodon' in url for url in links))
        self.assertEqual(page.raw['unresolved_connections'][0]['published_username'],'localname')
        self.assertTrue(any(f['field']=='mastodon_username' and f['value']=='localname' for f in page.facts))
        observation=page.raw['registry_observation'];quote=json.loads(observation['quote'])
        self.assertEqual(quote['github_username'],'CodeAlias');self.assertNotIn('invited_by_user',quote)
        self.assertEqual(observation['source_url'],PROFILE+'.json');self.assertFalse(observation['identity_claim'])
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_explicit_fully_qualified_federated_account_needs_no_guessed_instance(self):
        page=self.profile(self.record(mastodon_username='@localname@social.example.org'))
        self.assertIn(('https://social.example.org/@localname',json.dumps({'mastodon_username':'@localname@social.example.org'}),True),page.links)
        self.assertEqual(page.raw['unresolved_connections'],[])
        ambiguous=self.profile(self.record(mastodon_username='name@127.0.0.1'))
        self.assertTrue(ambiguous.raw['unresolved_connections'])
        self.assertFalse(any('127.0.0.1' in url for url,_,_ in ambiguous.links))

    def test_mismatched_names_and_malformed_records_never_become_absence(self):
        for payload in (self.record(username='someone-else'),{},[],self.record(username=True)):
            with self.subTest(payload=payload):self.assertNotIn(self.profile(payload).response.state,('ok','absent'))
        for payload in (self.record(created_at='2020-02-31T00:00:00Z'),self.record(is_admin=1),self.record(karma=True),
                        self.record(about=[]),self.record(github_username='not/a/username'),'not JSON'):
            with self.subTest(payload=payload):self.assertEqual(self.profile(payload).response.state,'malformed')

    def test_http_access_and_unvalidated_not_found_keep_ambiguity(self):
        for status,state in ((401,'blocked'),(403,'blocked'),(429,'rate_limited'),(503,'unavailable'),(404,'unknown'),(410,'unknown')):
            with self.subTest(status=status):
                page=self.profile({},status)
                self.assertEqual(page.response.state,state);self.assertEqual(page.response.status,status)

    def test_profile_case_and_tracking_deduplicate_without_rewriting_other_resources(self):
        self.assertEqual(canonical('http://www.lobste.rs/~Synthetic-User/?source=search'),PROFILE)
        self.assertEqual(source_family(PROFILE+'.json'),source_family(PROFILE))
        self.assertNotEqual(canonical('https://lobste.rs/~foo-bar'),canonical('https://lobste.rs/~foo_bar'))
        resource='https://lobste.rs/~Synthetic-User/stories?filter=new'
        self.assertEqual(canonical(resource),resource)
        self.assertIsNone(identify_profile(PROFILE+'.json'))

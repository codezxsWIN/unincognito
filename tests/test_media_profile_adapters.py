"""Synthetic profile shapes; real acceptance is recorded by the live checker."""
import json,tempfile,unittest
from unincognito.net import Response,Transport
from unincognito.providers import Providers
from unincognito.model import source_family,now

SC='https://soundcloud.com/syntheticuser'
WP='https://wattpad.com/user/syntheticuser'
MA='https://mastodon.online/@syntheticuser'
MA_API='https://mastodon.online/api/v1/accounts/lookup?acct=syntheticuser'
USER={'id':123456,'kind':'user','permalink':'syntheticuser','permalink_url':SC,'username':'Synthetic Artist','full_name':'Synthetic Adult','description':'Public https://example.org/about','url':'https://example.org'}

def soundcloud(items):return '<script>window.__sc_hydration = '+json.dumps(items)+';</script>'
def wattpad():return '<link rel="canonical" href="'+WP+'"><div class="profile-layout"><h3 class="profile-name h3">Synthetic Adult</h3><div class="about-info">Public https://example.org/about</div></div><footer><a href="https://example.org/navigation">Site link</a></footer>'


class MediaProfileAdapterTests(unittest.TestCase):
    def profile(self,url,body,endpoint=None,status=200,resolved=None):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response(endpoint or url,status,body,{'content-type':'application/json' if endpoint else 'text/html'},'2026-01-01T00:00:00Z',{200:'ok',403:'blocked',429:'rate_limited'}[status],resolved_url=resolved or endpoint or url))
            page=Providers(net).profile(url);self.assertEqual(net.http_attempts,[])
            return page

    def test_soundcloud_extracts_only_the_focal_user_and_excludes_visitor_settings(self):
        body=soundcloud([{'hydratable':'apiClient','data':{'id':'SYNTHETIC-NOT-A-REAL-KEY'}},{'hydratable':'geoip','data':{'latitude':1.2345}},{'hydratable':'user','data':dict(USER,date_of_birth='1900-01-01')}])
        page=self.profile(SC,body)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertNotIn('date_of_birth',page.raw['account_quote']);self.assertNotIn('geoip',page.raw['account_quote']);self.assertNotIn('NOT-A-REAL-KEY',page.raw['account_quote'])
        self.assertEqual(page.links[0][0],'https://example.org');self.assertTrue(page.facts)

    def test_soundcloud_wrong_user_track_and_duplicate_focal_records_are_unresolved(self):
        item={'hydratable':'user','data':USER}
        for items in ([{'hydratable':'user','data':dict(USER,permalink='otheruser')}],[{'hydratable':'track','data':USER}],[item,item],[{'hydratable':'user','data':dict(USER,kind='track')}]):
            with self.subTest(items=items):self.assertEqual(self.profile(SC,soundcloud(items)).response.state,'unknown')

    def test_soundcloud_requires_matching_permalink_url_and_valid_user_id(self):
        for changes in ({'permalink_url':'https://soundcloud.com/otheruser'},{'id':True},{'id':'123'},{'id':0},{'username':''}):
            with self.subTest(changes=changes):self.assertNotEqual(self.profile(SC,soundcloud([{'hydratable':'user','data':dict(USER,**changes)}])).response.state,'ok')

    def test_soundcloud_does_not_execute_javascript_or_accept_metadata_only(self):
        for body in ('<script>window.__sc_hydration = (function(){throw new Error("never execute");})();</script>', '<title>syntheticuser</title><link rel="canonical" href="'+SC+'">','<script>var value = "window.__sc_hydration = []";</script>'):
            with self.subTest(body=body):self.assertEqual(self.profile(SC,body).response.state,'unknown')

    def test_wattpad_requires_rendered_focal_profile_and_returns_actual_fields(self):
        page=self.profile(WP,wattpad())
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertIn('Synthetic Adult',page.raw['account_quote'])
        self.assertEqual(page.links,[('https://example.org/about','https://example.org/about',False)])

    def test_wattpad_title_and_logged_in_viewer_are_not_focal_profile_evidence(self):
        body='<title>syntheticuser - Wattpad</title><link rel="canonical" href="'+WP+'"><script>wattpad.user={"username":"syntheticuser"};</script>'
        self.assertEqual(self.profile(WP,body).response.state,'unknown')

    def test_wattpad_duplicate_panels_and_names_outside_the_panel_are_rejected(self):
        for body in (wattpad()+wattpad(),'<link rel="canonical" href="'+WP+'"><h3 class="profile-name">Synthetic Adult</h3><div class="profile-layout"></div>',wattpad().replace(WP,'https://wattpad.com/user/otheruser')):
            with self.subTest(body=body):self.assertEqual(self.profile(WP,body).response.state,'unknown')

    def test_both_public_page_adapters_reject_redirects_to_other_accounts(self):
        for url,body in ((SC,soundcloud([{'hydratable':'user','data':USER}])),(WP,wattpad())):
            with self.subTest(url=url):self.assertEqual(self.profile(url,body,resolved=url.replace('syntheticuser','otheruser')).response.state,'unknown')

    def test_registered_mastodon_parser_has_bound_evidence_and_verification_records(self):
        field={'name':'Website','value':'<a href="https://example.org">My website</a>','verified_at':'2025-01-01T00:00:00Z'}
        body=json.dumps({'id':'1234','username':'syntheticuser','url':MA,'display_name':'Synthetic Adult','fields':[field],'note':''})
        page=self.profile(MA,body,MA_API)
        self.assertEqual(page.response.state,'ok');self.assertIn('"id": "1234"',page.raw['account_quote'])
        self.assertTrue(page.connections[0]['provider_verified']);self.assertIsNone(page.connections[0]['identity_probability'])
        self.assertEqual(json.loads(page.connections[0]['quote']),field)

    def test_registered_mastodon_access_denial_has_no_html_fallback(self):
        page=self.profile(MA,'Forbidden',MA_API,403)
        self.assertEqual(page.response.status,403);self.assertEqual(page.response.state,'blocked');self.assertFalse(page.name)

    def test_all_three_preserve_access_and_rate_limit_outcomes(self):
        for url,endpoint in ((SC,None),(WP,None),(MA,MA_API)):
            for status,state in ((403,'blocked'),(429,'rate_limited')):
                with self.subTest(url=url,status=status):self.assertEqual(self.profile(url,'Synthetic failure',endpoint,status).response.state,state)

    def test_mastodon_instances_remain_distinct_scoring_sources(self):
        self.assertNotEqual(source_family('https://mastodon.social/@syntheticuser'),source_family(MA))

    def test_each_mastodon_api_projection_groups_with_its_own_instance_profile(self):
        for host in ('mastodon.social','mastodon.online'):
            with self.subTest(host=host):self.assertEqual(source_family('https://'+host+'/api/v1/accounts/lookup?acct=SyntheticUser'),source_family('https://'+host+'/@syntheticuser'))

    def test_generic_federated_entrypoint_preserves_live_parser_error_classification(self):
        endpoint='https://fedi.example.org/api/v1/accounts/lookup?acct=syntheticuser'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live')
            net.put(Response(endpoint,200,json.dumps({'id':'123','username':'otheruser','url':'https://fedi.example.org/@otheruser','fields':[]}),{'content-type':'application/json'},now(),'ok'))
            page=Providers(net).profile('https://fedi.example.org/@syntheticuser')
            self.assertEqual(page.response.state,'unknown');self.assertEqual(net.cached(endpoint).state,'unknown')
            self.assertEqual(net.http_attempts,[])

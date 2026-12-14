"""Synthetic parser cases; separate live acceptance records establish real calls."""
import hashlib,json,tempfile,unittest
from unincognito.net import Response,Transport
from unincognito.providers import Providers
from unincognito.registry_adapters import HASHNODE_PROFILE_QUERY

URLS={'substack':'https://substack.com/@examplealias','aboutme':'https://about.me/examplealias','behance':'https://behance.net/examplealias'}
USER={'id':'public-user-id','username':'examplealias','name':'Synthetic Adult','tagline':'Public bio','deactivated':False,'socialMediaLinks':{'github':'https://github.com/anotheralias','website':'https://example.org'}}


class DedicatedStructuredTests(unittest.TestCase):
    def jsonld(self,platform,docs,resolved=None,status=200):
        url=URLS[platform]
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            body='<a href="https://example.org/footer">Navigation</a>'+''.join('<script type="application/ld+json">'+json.dumps(doc)+'</script>' for doc in docs)
            net.put(Response(url,status,body,{'content-type':'text/html'},'2026-01-01T00:00:00Z',{200:'ok',403:'blocked',429:'rate_limited'}[status],resolved_url=resolved or url))
            page=Providers(net).profile(url);self.assertEqual(net.http_attempts,[])
            return page

    def person(self,platform):
        return {'@type':'Person','url':URLS[platform],'name':'Synthetic Adult','description':'Synthetic bio','sameAs':['https://github.com/anotheralias','https://github.com/anotheralias/','javascript:alert(1)']}

    def hashnode(self,payload,status=200,handle='examplealias'):
        body=json.dumps(dict(query=HASHNODE_PROFILE_QUERY,variables={'username':handle}),sort_keys=True,separators=(',',':')).encode()
        endpoint='https://gql-beta.hashnode.com/#request-sha256='+hashlib.sha256(body).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response(endpoint,status,json.dumps(payload),{'content-type':'application/json'},'2026-01-01T00:00:00Z',{200:'ok',403:'blocked',429:'rate_limited',404:'absent'}[status],request_body=body.decode()))
            page=Providers(net).profile('https://hashnode.com/@'+handle)
            self.assertEqual(net.http_attempts,[]);self.assertEqual(page.response.request_body,body.decode())
            return page

    def test_substack_and_behance_parse_bound_person_and_ignore_navigation(self):
        for platform in ('substack','behance'):
            with self.subTest(platform=platform):
                page=self.jsonld(platform,[self.person(platform)])
                self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
                self.assertEqual({link[0] for link in page.links},{'https://github.com/anotheralias'})
                self.assertIn('Synthetic bio',page.raw['account_quote'])
                self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_aboutme_extracts_only_the_bound_profile_main_entity(self):
        page=self.jsonld('aboutme',[{'@type':'ProfilePage','url':URLS['aboutme'],'mainEntity':self.person('aboutme')}])
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertEqual(len(page.links),1);self.assertIn('profile_url',page.raw['account_quote'])

    def test_aboutme_rejects_main_entity_from_a_different_local_account(self):
        person=dict(self.person('aboutme'),url='https://about.me/anotheralias')
        page=self.jsonld('aboutme',[{'@type':'ProfilePage','url':URLS['aboutme'],'mainEntity':person}])
        self.assertEqual(page.response.state,'unknown');self.assertFalse(page.links)

    def test_each_platform_rejects_wrong_binding_duplicate_people_and_article_author(self):
        for platform in URLS:
            person=self.person(platform)
            doc={'@type':'ProfilePage','url':URLS[platform],'mainEntity':person} if platform=='aboutme' else person
            for docs in ([dict(doc,url='https://example.org/publisher')],[doc,doc],[{'@type':'Article','url':URLS[platform],'author':person}]):
                with self.subTest(platform=platform,docs=docs):
                    page=self.jsonld(platform,docs);self.assertEqual(page.response.state,'unknown');self.assertFalse(page.name)

    def test_each_platform_rejects_redirect_to_another_profile(self):
        for platform in URLS:
            person=self.person(platform)
            doc={'@type':'ProfilePage','url':URLS[platform],'mainEntity':person} if platform=='aboutme' else person
            with self.subTest(platform=platform):self.assertEqual(self.jsonld(platform,[doc],resolved=URLS[platform].replace('examplealias','otheralias')).response.state,'unknown')

    def test_hashnode_public_read_query_extracts_actual_fields_and_deduplicates_links(self):
        page=self.hashnode({'data':{'user':dict(USER,email='private@example.org',socialMediaLinks=dict(USER['socialMediaLinks'],twitter='https://github.com/anotheralias/'))}})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertEqual({link[0] for link in page.links},{'https://github.com/anotheralias','https://example.org'})
        self.assertNotIn('private@example.org',page.raw['account_quote'])
        self.assertNotIn('mutation',page.response.request_body);self.assertNotIn('email',HASHNODE_PROFILE_QUERY)

    def test_hashnode_rejects_null_wrong_user_deactivation_and_invalid_field_types(self):
        for user in (None,dict(USER,username='otheralias'),dict(USER,deactivated=True),dict(USER,deactivated=1),dict(USER,tagline=[]),dict(USER,socialMediaLinks=[]),dict(USER,id='')):
            with self.subTest(user=user):
                page=self.hashnode({'data':{'user':user}});self.assertNotEqual(page.response.state,'ok');self.assertFalse(page.name)

    def test_hashnode_graphql_errors_keep_real_http_200_and_refuse_partial_data(self):
        for code,state in (('UNAUTHENTICATED','blocked'),('FORBIDDEN','blocked'),('RATE_LIMITED','rate_limited'),('TOO_MANY_REQUESTS','rate_limited'),('GRAPHQL_VALIDATION_FAILED','unknown')):
            with self.subTest(code=code):
                page=self.hashnode({'data':{'user':USER},'errors':[{'extensions':{'code':code}}]})
                self.assertEqual(page.response.status,200);self.assertEqual(page.response.state,state);self.assertFalse(page.name);self.assertFalse(page.links)

    def test_hashnode_malformed_shapes_and_route_404_do_not_prove_absence(self):
        for payload in ([],{'errors':{}},{'data':[]},{'data':{'user':[]}}):
            with self.subTest(payload=payload):self.assertNotEqual(self.hashnode(payload).response.state,'ok')
        self.assertEqual(self.hashnode({'error':'API route unavailable'},404).response.state,'unknown')

    def test_all_four_adapters_preserve_access_and_rate_errors(self):
        for status,state in ((403,'blocked'),(429,'rate_limited')):
            with self.subTest(status=status):
                self.assertEqual(self.hashnode({'error':'Synthetic failure'},status).response.state,state)
                for platform in URLS:self.assertEqual(self.jsonld(platform,[],status=status).response.state,state)

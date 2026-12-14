import json
from pathlib import Path
import tempfile
import unittest
from unincognito.net import Transport,Response
from unincognito.providers import Providers


class StructuredRegistryTests(unittest.TestCase):
    def test_dribbble_collections_route_needs_profile_type_and_matching_canonical(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://dribbble.com/examplealias'
            for alias,kind,expected in [('examplealias','profile','ok'),('otheralias','profile','unknown'),('examplealias','website','unknown')]:
                with self.subTest(alias=alias,kind=kind):
                    body='<meta property="og:type" content="'+kind+'"><meta property="og:title" content="Example Adult"><link rel="canonical" href="https://dribbble.com/'+alias+'">'
                    net.put(Response(url,200,body,{},'2026-01-01','ok',resolved_url=url+'/collections'))
                    self.assertEqual(Providers(net).profile(url).response.state,expected)

    def test_kaggle_profile_competitions_tab_is_bound_but_other_user_is_not(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://kaggle.com/examplealias'
            def put(alias):
                body='<meta property="og:username" content="examplealias"><meta property="og:type" content="profile"><meta property="og:title" content="Example Adult"><meta property="og:url" content="https://www.kaggle.com/'+alias+'/competitions">'
                net.put(Response(url,200,body,{},'2026-01-01','ok'))
            put('examplealias');self.assertEqual(Providers(net).profile(url).response.state,'ok')
            put('otheralias');self.assertEqual(Providers(net).profile(url).response.state,'unknown')

    def test_bound_person_profile_extracts_person_fields_not_site_navigation(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://substack.com/@examplealias'
            doc={'@type':'Person','url':url,'name':'Example Adult','description':'Example bio','sameAs':['https://github.com/examplealias']}
            body='<a href="https://x.com/substack">Site footer</a><script type="application/ld+json">'+json.dumps(doc)+'</script>'
            net.put(Response(url,200,body,{'content-type':'text/html'},'2026-01-01','ok'))
            page=Providers(net).profile(url)
            self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Example Adult')
            self.assertEqual([link[0] for link in page.links],['https://github.com/examplealias'])
            self.assertIn('Example bio',page.raw['registry_observation']['quote'])

    def test_unbound_publisher_ambiguous_people_and_article_author_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://substack.com/@examplealias'
            for documents in ([{'@type':'Person','name':'Unbound'}],
                [{'@type':'Person','url':'https://substack.com','name':'Publisher'}],
                [{'@type':'Article','url':url,'author':{'@type':'Person','name':'Author'}}],
                [{'@type':'Person','url':url,'name':'One'},{'@type':'Person','url':url,'name':'Two'}]):
                with self.subTest(documents=documents):
                    body=''.join('<script type="application/ld+json">'+json.dumps(d)+'</script>' for d in documents)
                    net.put(Response(url,200,body,{'content-type':'text/html'},'2026-01-01','ok'))
                    self.assertEqual(Providers(net).profile(url).response.state,'unknown')

    def test_profile_page_main_entity_is_extracted_only_from_matching_page(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://about.me/examplealias'
            doc={'@type':'ProfilePage','url':url,'mainEntity':{'@type':'Person','name':'Example Adult'}}
            net.put(Response(url,200,'<script type="application/ld+json">'+json.dumps(doc)+'</script>',{},'2026-01-01','ok'))
            self.assertEqual(Providers(net).profile(url).name,'Example Adult')

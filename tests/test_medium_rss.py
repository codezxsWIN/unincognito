"""Synthetic RSS contracts. Live canary acceptance is reported separately."""
import asyncio,json,tempfile,unittest
from pathlib import Path
import xml.etree.ElementTree as ET
from unincognito.engine import Engine
from unincognito.model import source_family
from unincognito.net import Response,Transport
from unincognito.platform_registry import platforms
from unincognito.providers import Providers
from unincognito.store import Store

STAMP='2026-11-17T00:00:00+00:00'
PROFILE='https://medium.com/@ownedalias'
FEED='https://medium.com/feed/@ownedalias'
ARTICLE='https://medium.com/@ownedalias/example-college-abc123abc123'


def feed(title='Stories by Synthetic Adult on Medium',profile=PROFILE,self_link=FEED,items=None):
    root=ET.Element('rss',version='2.0');channel=ET.SubElement(root,'channel')
    for key,value in dict(title=title,link=profile,description='Stories by Synthetic Adult on Medium',
                          lastBuildDate='Tue, 17 Nov 2026 00:00:00 GMT',webMaster='platform@example.org').items():
        ET.SubElement(channel,key).text=value
    ET.SubElement(channel,'{http://www.w3.org/2005/Atom}link',rel='self',href=self_link)
    ET.SubElement(channel,'{http://www.w3.org/2005/Atom}link',rel='hub',href='https://hub.example.org')
    for entry in items if items is not None else [dict(title='Example College project',link=ARTICLE,
            pubDate='Mon, 16 Nov 2026 00:00:00 GMT',creator='Synthetic Adult')]:
        item=ET.SubElement(channel,'item')
        for key,value in entry.items():
            tag=('{http://purl.org/dc/elements/1.1/}creator' if key=='creator' else
                 '{http://purl.org/rss/1.0/modules/content/}encoded' if key=='content' else key)
            ET.SubElement(item,tag).text=value
    return ET.tostring(root,encoding='unicode')


class MediumRssTests(unittest.TestCase):
    def profile(self,body=None,status=200,resolved_url=''):
        platform=next(p for p in platforms() if p.id=='medium')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state='ok' if status==200 else 'absent' if status in (404,410) else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'unavailable'
            net.put(Response(platform.endpoint('ownedalias'),status,feed() if body is None else body,
                {'content-type':'text/xml'},STAMP,state,resolved_url=resolved_url))
            page=Providers(net).profile(PROFILE)
            self.assertEqual(net.http_attempts,[])
            return page

    def test_bound_channel_extracts_actual_fields_and_articles_without_account_links(self):
        page=self.profile()
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        quote=json.loads(page.raw['registry_observation']['quote'])
        self.assertEqual(quote['title'],'Stories by Synthetic Adult on Medium');self.assertEqual(quote['link'],PROFILE)
        self.assertEqual(quote['self_link'],FEED)
        self.assertEqual(page.raw['published_resources'][0]['url'],ARTICLE)
        self.assertIn('Example College project',page.raw['published_resources'][0]['quote'])
        self.assertEqual(page.links,[]);self.assertEqual(page.emails,[])
        self.assertFalse(page.raw['registry_observation']['identity_claim'])
        self.assertEqual(page.facts[0]['source_url'],FEED);self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)
        self.assertNotIn('Example College',page.text)

    def test_actual_self_link_suffix_route_and_documented_subdomain_form_bind(self):
        page=self.profile(feed(self_link=PROFILE+'/feed'))
        self.assertEqual(page.response.state,'ok')
        self.assertEqual(json.loads(page.raw['account_quote'])['self_link'],PROFILE+'/feed')
        page=self.profile(feed(profile='https://ownedalias.medium.com',self_link='https://ownedalias.medium.com/feed'),
                          resolved_url='https://ownedalias.medium.com/feed')
        self.assertEqual(page.response.state,'ok')

    def test_wrong_author_profile_self_link_or_redirect_is_not_a_match(self):
        for body,resolved in ((feed(title='Medium - Read stories'),''),
                (feed(profile='https://medium.com/@someoneelse'),''),
                (feed(self_link='https://medium.com/feed/@someoneelse'),''),
                (feed(profile='https://medium.com.evil.example/@ownedalias'),''),
                (feed(), 'https://medium.com/feed/@someoneelse')):
            with self.subTest(body=body,resolved=resolved):self.assertEqual(self.profile(body,resolved_url=resolved).response.state,'unknown')

    def test_invalid_xml_generic_pages_and_entity_declarations_are_not_profiles(self):
        for body,state in (('not XML','malformed'),('<html><title>Welcome</title></html>','unknown'),
                ('<!DOCTYPE rss [<!ENTITY x "expanded">]>'+feed(),'malformed'),
                ('<rss><channel/><channel/></rss>','unknown')):
            with self.subTest(body=body):self.assertEqual(self.profile(body).response.state,state)

    def test_feed_missing_is_unknown_and_access_or_throttling_keeps_status(self):
        for status,state in ((404,'unknown'),(410,'unknown'),(401,'blocked'),(403,'blocked'),(429,'rate_limited'),(503,'unavailable')):
            with self.subTest(status=status):
                page=self.profile('Unavailable',status)
                self.assertEqual(page.response.state,state);self.assertEqual(page.response.status,status)
        empty=self.profile(feed(items=[]))
        self.assertEqual(empty.response.state,'ok');self.assertEqual(empty.raw['published_resources'],[])

    def test_article_metadata_is_deduplicated_bounded_and_not_parsed_as_biography(self):
        entry=dict(title='Example College project',link=ARTICLE,content='<p>My GitHub <a href="https://github.com/not-owner">code</a></p> someone@example.org')
        malformed=[dict(title='Other site',link='https://evil.example/story-abc123abc123'),dict(title='Profile',link=PROFILE),
                   dict(title='Invalid article',link='https://medium.com/@ownedalias/no-article-id')]
        page=self.profile(feed(items=[entry,dict(entry),*malformed]))
        self.assertEqual(len(page.raw['published_resources']),1)
        self.assertEqual(page.raw['rss_items_skipped'],3)
        self.assertEqual(page.links,[]);self.assertEqual(page.emails,[])
        self.assertNotIn('not-owner',page.raw['published_resources'][0]['quote'])
        page=self.profile(feed(items=[dict(title='Article',link=f'https://medium.com/publication/story-{i:012x}') for i in range(25)]))
        self.assertEqual(len(page.raw['published_resources']),20);self.assertTrue(page.raw['rss_items_truncated'])

    def test_feed_and_profile_receipts_share_a_scoring_source(self):
        self.assertEqual(source_family(FEED),source_family(PROFILE))
        self.assertNotEqual(source_family(FEED),source_family('https://medium.com/@someoneelse'))

    def test_embedded_article_links_preserve_handles_without_becoming_biography(self):
        body='<p>Example College. <a rel="me" href="https://github.com/other-person">My GitHub</a> https://medium.com/@na\u00efve.handle</p>'
        page=self.profile(feed(items=[dict(title='Article',link=ARTICLE,creator='Synthetic Adult',content=body)]))
        resource=page.raw['published_resources'][0]
        self.assertEqual({link['url'] for link in resource['published_links']},{'https://github.com/other-person','https://medium.com/@na\u00efve.handle'})
        self.assertTrue(all(link['ownership_claim'] is False for link in resource['published_links']))
        self.assertTrue(resource['creator_matches_channel']);self.assertFalse(resource['embedded_content_truncated'])
        self.assertNotIn('Example College',page.text);self.assertEqual(page.links,[])

    def test_engine_queues_article_profile_reference_without_identity_or_context_support(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,node=self.engine(folder)
            page=self.profile(feed(items=[dict(title='Article',link=ARTICLE,creator='Different Author',
                content='<p>Example College <a rel="me" href="https://github.com/other-person">My GitHub</a></p>')]))
            engine.pages[PROFILE]=page
            asyncio.run(engine.async_inspect(node))
            child=engine.nodes['https://github.com/other-person']
            self.assertFalse(child.evidence[0].hard);self.assertEqual(child.evidence[0].type,'external_document_reference')
            self.assertEqual(child.evidence[0].source_hash,page.response.body_hash)
            self.assertFalse(any(e.mechanism=='context' for e in node.evidence))
            embedded=engine.evidence_pages[ARTICLE]['embedded_contents'][0]
            self.assertFalse(embedded['creator_matches_channel']);self.assertEqual(embedded['source_url'],FEED)
            self.assertEqual(engine.net.http_attempts,[])

    def test_article_quote_keeps_original_provider_url_while_resource_is_deduplicated(self):
        original=ARTICLE+'?source=rss-article'
        page=self.profile(feed(items=[dict(title='Article',link=original),dict(title='Article',link=ARTICLE)]))
        resources=page.raw['published_resources']
        self.assertEqual(len(resources),1);self.assertEqual(resources[0]['url'],ARTICLE)
        self.assertEqual(json.loads(resources[0]['quote'])['link'],original)

    def engine(self,folder):
        root=Path(folder);store=Store(root/'db')
        store.confirm('self','Synthetic Adult',{'college':'Example College'},True,True,self_owned=True,seed_profiles=[PROFILE])
        engine=Engine(store,'self',root/'cache','offline');page=self.profile()
        node=engine.add(PROFILE,engine.root,'seed',page.response,page.raw['account_quote'],0);node.provided_seed=True
        engine.pages[PROFILE]=page
        return engine,node

    def test_engine_records_article_source_receipt_without_new_account_or_context_score(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,node=self.engine(folder);asyncio.run(engine.async_inspect(node))
            self.assertEqual(set(engine.nodes),{PROFILE})
            document=engine.evidence_pages[ARTICLE]
            self.assertEqual(document['kind'],'published_article_metadata');self.assertFalse(document['destination_fetched'])
            self.assertEqual(document['observation_source_url'],FEED)
            self.assertEqual(document['source_hash'],engine.pages[PROFILE].response.body_hash)
            self.assertEqual(document['fetched_at'],STAMP)
            self.assertFalse(any(e.mechanism=='context' for e in node.evidence))
            self.assertEqual(engine.net.events,[])

    def test_engine_keeps_existing_article_receipt_and_adds_feed_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,node=self.engine(folder)
            engine.evidence_pages[ARTICLE]=dict(url=ARTICLE,kind='provider_page_record',quote='Previously fetched article',source_hash='a'*64)
            asyncio.run(engine.async_inspect(node));document=engine.evidence_pages[ARTICLE]
            self.assertEqual(document['quote'],'Previously fetched article');self.assertEqual(document['source_hash'],'a'*64)
            self.assertEqual(document['published_references'][0]['source_url'],FEED)
            self.assertIn('Example College project',document['published_references'][0]['quote'])

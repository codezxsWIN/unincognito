"""Synthetic namespace/binding contracts; live acceptance is reported separately."""
from html import escape
import json,tempfile,unittest
from unincognito.model import canonical,identity,source_family
from unincognito.net import Response,Transport
from unincognito.platform_registry import platforms,identify_profile
from unincognito.providers import Providers

FAN='https://bandcamp.com/syntheticfan'
ARTIST='https://syntheticfan.bandcamp.com/'


def fan_html(**changes):
    record=dict(fan_id=321,username='syntheticfan',name='Synthetic Fan',bio='Public bio https://github.com/mentioned',
                location='Example City',website_url='https://example.org/favourite',trackpipe_url=FAN,
                fav_genre='Not identity evidence')
    record.update(changes)
    blob=escape(json.dumps(dict(fan_data=record,collection_data={'items':[{'url':'https://other.bandcamp.com'}]})),quote=True)
    return '<link rel="canonical" href="'+FAN+'"><meta property="og:url" content="'+FAN+'"><div id="pagedata" data-blob="'+blob+'"></div>'


class BandcampFanTests(unittest.TestCase):
    def page(self,body=None,url=FAN,status=200,resolved=None):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state='ok' if status==200 else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'absent'
            response=Response(url,status,body if body is not None else fan_html(),{'content-type':'text/html'},
                              '2026-11-17T00:00:00+00:00',state,resolved_url=resolved or url)
            net.put(response);page=Providers(net).profile(url)
            self.assertEqual(net.http_attempts,[])
            return page

    def test_fan_and_artist_routes_are_two_namespaces_on_one_platform(self):
        platform=next(p for p in platforms() if p.id=='bandcamp')
        self.assertEqual(platform.targets('syntheticfan'),(FAN,ARTIST))
        self.assertEqual(identity(FAN),('bandcamp','syntheticfan'))
        self.assertEqual(identity(ARTIST),('bandcamp','syntheticfan'))
        self.assertEqual(sum(p.id=='bandcamp' for p in platforms()),1)
        self.assertIsNone(identify_profile('https://a.b.bandcamp.com/'))
        self.assertIsNone(identify_profile('https://bandcamp.com/discover'))
        self.assertIsNone(identify_profile(FAN+'/followers'))
        self.assertIsNone(identify_profile('https://artist.bandcamp.com/album/a-record'))
        self.assertEqual(platform.targets('has.dot'),('https://bandcamp.com/has.dot',))

    def test_actual_fan_fields_are_sourced_without_collection_or_ownership_inference(self):
        page=self.page()
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Fan')
        self.assertEqual(page.raw['profile_type'],'fan_profile');self.assertEqual(page.raw['account_id'],'321')
        fields=json.loads(page.raw['account_quote'])['fan_data']
        self.assertEqual(fields['username'],'syntheticfan');self.assertNotIn('fav_genre',fields)
        self.assertNotIn('collection_data',fields)
        links={url:hard for url,_,hard in page.links}
        self.assertEqual(links,{'https://example.org/favourite':False,'https://github.com/mentioned':False})
        self.assertNotIn('https://other.bandcamp.com',links)
        observation=page.raw['registry_observation']
        self.assertFalse(observation['identity_claim']);self.assertEqual(observation['profile_namespace'],'fan_profile')
        self.assertEqual(observation['source_url'],FAN)
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_username_id_self_url_and_canonical_metadata_must_bind(self):
        for changes in (dict(username='other'),dict(fan_id=True),dict(fan_id=0),dict(trackpipe_url='https://bandcamp.com/other'),dict(trackpipe_url=123)):
            with self.subTest(changes=changes):self.assertEqual(self.page(fan_html(**changes)).response.state,'unknown')
        self.assertEqual(self.page(fan_html().replace('href="'+FAN+'"','href="https://bandcamp.com/other"')).response.state,'unknown')
        self.assertEqual(self.page(resolved='https://bandcamp.com/other').response.state,'unknown')

    def test_malformed_duplicate_and_missing_fan_containers_stay_unresolved(self):
        for body in ('<title>Bandcamp</title>',fan_html()+fan_html(),'<div id="pagedata" data-blob="not JSON"></div>'):
            with self.subTest(body=body):self.assertEqual(self.page(body).response.state,'unknown')
        self.assertEqual(self.page(fan_html(bio=[])).response.state,'malformed')
        self.assertEqual(self.page(fan_html(name='   ')).name,'syntheticfan')

    def test_same_slug_never_binds_across_artist_and_fan_namespaces(self):
        self.assertEqual(self.page(fan_html(),resolved=ARTIST).response.state,'unknown')
        self.assertEqual(self.page(fan_html(),url=ARTIST).response.state,'unknown')
        self.assertNotEqual(source_family(FAN),source_family(ARTIST))
        self.assertEqual(canonical('https://www.bandcamp.com/SyntheticFan/?source=search'),FAN)
        self.assertEqual(source_family('https://bandcamp.com/SyntheticFan?source=search'),source_family(FAN))

    def test_fan_access_and_rate_limits_preserve_real_status_and_namespace(self):
        for status,state in ((403,'blocked'),(429,'rate_limited'),(404,'absent')):
            with self.subTest(status=status):
                page=self.page('HTTP error',status=status)
                self.assertEqual(page.response.state,state);self.assertEqual(page.response.status,status)
                self.assertEqual(page.raw['registry_observation']['profile_namespace'],'fan_profile')
                self.assertFalse(page.name);self.assertEqual(page.links,[])

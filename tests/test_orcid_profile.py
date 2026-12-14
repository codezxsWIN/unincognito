"""Synthetic ORCID v3 person contracts, based on ORCID's published schema sample."""
import json
import tempfile
import unittest
from unincognito.net import Response, Transport
from unincognito.providers import Providers

ID='0000-0002-7319-2192'
URL='https://orcid.org/'+ID
API='https://pub.orcid.org/v3.0/'+ID+'/person'


class OrcidProfileTests(unittest.TestCase):
    def record(self):
        return {'path':'/'+ID+'/person','name':{'visibility':'public',
                'given-names':{'value':'Synthetic'},'family-name':{'value':'Adult'},'credit-name':None},
                'biography':{'visibility':'public','content':'Synthetic profile biography'},
                'researcher-urls':{'researcher-url':[
                    {'visibility':'public','url':{'value':'https://example.org/about'},'url-name':'Website'},
                    {'visibility':'private','url':{'value':'https://example.org/private'}},
                    {'visibility':'public','url':{'value':'javascript:alert(1)'}}]}}

    def parse(self,data,status=200,resolved=None,identifier=ID):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            response=Response(API,status,json.dumps(data),{'content-type':'application/json'},
                '2026-01-01T00:00:00Z',{200:'ok',404:'absent',403:'blocked',429:'rate_limited'}[status],resolved_url=resolved or API)
            net.put(response)
            page=Providers(net).profile('https://orcid.org/'+identifier)
            self.assertEqual(net.http_attempts,[])
            return page

    def test_public_fields_quotes_and_unverified_links(self):
        page=self.parse(self.record())
        self.assertEqual(page.response.state,'ok')
        self.assertEqual(page.name,'Synthetic Adult')
        self.assertEqual(page.text,'Synthetic profile biography')
        self.assertEqual(len(page.links),1)
        self.assertEqual(page.links[0][0],'https://example.org/about')
        self.assertFalse(page.links[0][2])
        self.assertEqual(page.facts[0]['source_url'],API)
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)
        self.assertEqual(json.loads(page.raw['account_quote'])['orcid'],ID)

    def test_wrong_path_and_redirect_are_not_matches(self):
        data=self.record();data['path']='/0000-0000-0000-0001/person'
        self.assertEqual(self.parse(data).response.state,'unknown')
        self.assertEqual(self.parse(self.record(),resolved='https://orcid.org/signin').response.state,'unknown')

    def test_private_fields_and_empty_record_are_not_invented(self):
        data=self.record();data['name']['visibility']='private';data['biography']['visibility']='limited'
        page=self.parse(data)
        self.assertEqual(page.name,'');self.assertEqual(page.text,'')
        self.assertNotIn('Synthetic',page.raw['account_quote'])
        page=self.parse({'path':'/'+ID+'/person'})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.links,[])

    def test_malformed_fields_and_http_errors(self):
        for field,value in [('name',[]),('biography',{'visibility':'public','content':123}),('researcher-urls',{'researcher-url':'bad'})]:
            with self.subTest(field=field):
                data=self.record();data[field]=value
                self.assertEqual(self.parse(data).response.state,'malformed')
        for status,state in [(404,'unknown'),(403,'blocked'),(429,'rate_limited')]:
            self.assertEqual(self.parse({},status).response.state,state)

    def test_invalid_checksum_does_not_request_a_profile(self):
        page=self.parse({},identifier='0000-0002-7319-2193')
        self.assertEqual(page.response.status,0)
        self.assertIn('checksum',page.response.note)

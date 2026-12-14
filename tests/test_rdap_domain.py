"""Synthetic RDAP parser contracts; recorded wire replay is a separate test."""
import asyncio
import json
import tempfile
import unittest
from unincognito.net import Transport,Response
from unincognito.providers import Providers
from unincognito.platform_registry import platforms
from unincognito.registry_adapters import rdap_domain


class RdapDomainTests(unittest.TestCase):
    def profile(self,payload,status=200,domain='example.org'):
        platform=next(p for p in platforms() if p.id=='whois')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state='ok' if status==200 else 'absent' if status in (404,410) else 'rate_limited' if status==429 else 'blocked' if status in (401,403) else 'unavailable'
            body=payload if isinstance(payload,str) else json.dumps(payload)
            net.put(Response(platform.endpoint(domain),status,body,{'content-type':'application/rdap+json'},'2026-11-17T00:00:00+00:00',state))
            page=Providers(net).profile(platform.profile_url.format(handle=domain))
            self.assertEqual(net.http_attempts,[])
            return page

    def record(self,**changes):
        data=dict(objectClassName='domain',ldhName='EXAMPLE.ORG',handle='SYNTHETIC-EXAMPLE',
                  status=['client transfer prohibited'],
                  events=[dict(eventAction='registration',eventDate='1992-01-01T00:00:00Z')])
        data.update(changes);return data

    def test_bound_domain_fields_and_events_are_sourced_without_owner_links(self):
        data=self.record(links=[dict(value='https://rdap.example.org',rel='self',href='https://github.com/not-owner')],
                         entities=[dict(roles=['registrar'],vcardArray=['vcard',[['email',{},'text','other@example.org']]])])
        page=self.profile(data)
        self.assertEqual(page.response.state,'ok')
        self.assertEqual(page.name,'EXAMPLE.ORG')
        parsed=json.loads(page.raw['registry_observation']['quote'])
        self.assertEqual(parsed['events'],data['events']);self.assertEqual(parsed['status'],data['status'])
        self.assertEqual(page.links,[]);self.assertEqual(page.emails,[])
        self.assertNotIn('entities',parsed);self.assertNotIn('links',parsed)
        self.assertFalse(page.raw['context_is_biographical']);self.assertFalse(page.raw['identity_claim'])
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)
        self.assertFalse(page.raw['registry_observation']['identity_claim'])
        self.assertEqual(self.profile(self.record(ldhName='EXAMPLE.ORG.')).response.state,'ok')

    def test_wrong_domain_wrong_object_and_empty_shapes_do_not_match(self):
        for payload in (self.record(ldhName='other.example.org'),self.record(objectClassName='entity'),{},[]):
            with self.subTest(payload=payload):self.assertNotIn(self.profile(payload).response.state,('ok','absent'))

    def test_malformed_optional_fields_are_explicit_errors(self):
        for payload in (self.record(handle=123),self.record(status='active'),self.record(status=[True]),
                        self.record(status=['x']*201),self.record(events={}),self.record(events=[{}]),
                        self.record(events=[dict(eventAction='registration',eventDate='1992-02-31T00:00:00Z')]),
                        self.record(events=[dict(eventAction='registration',eventDate='1992-01-01')]),
                        self.record(errorCode=404),'not JSON'):
            with self.subTest(payload=payload):self.assertEqual(self.profile(payload).response.state,'malformed')

    def test_only_typed_http_404_is_source_specific_no_record(self):
        page=self.profile(dict(errorCode=404,title='Not Found'),404)
        self.assertEqual(page.response.state,'absent');self.assertIn('does not establish domain availability',page.response.note)
        for payload,status in (('<html>Not Found</html>',404),(dict(errorCode='404'),404),
                               (dict(errorCode=400),404),(dict(errorCode=410),410)):
            with self.subTest(payload=payload,status=status):self.assertEqual(self.profile(payload,status).response.state,'unknown')

    def test_access_throttle_and_server_errors_keep_http_status(self):
        for status,state in ((401,'blocked'),(403,'blocked'),(429,'rate_limited'),(503,'unavailable')):
            with self.subTest(status=status):
                page=self.profile(dict(errorCode=status),status)
                self.assertEqual(page.response.state,state);self.assertEqual(page.response.status,status)

    def test_invalid_identifier_refuses_without_network_or_false_absence(self):
        platform=next(p for p in platforms() if p.id=='whois')
        for domain in ('username','127.0.0.1','https://example.org','a..org','-a.org',None):
            with self.subTest(domain=domain),tempfile.TemporaryDirectory() as folder:
                net=Transport(folder,'offline')
                page=asyncio.run(rdap_domain(Providers(net),platform,'https://rdap.org/',domain))
                self.assertEqual(page.response.status,0);self.assertEqual(page.response.state,'unknown')
                self.assertEqual(net.events,[]);self.assertEqual(net.http_attempts,[])

    def test_punycode_domain_is_bound_as_ascii_without_human_identity_claim(self):
        page=self.profile(self.record(ldhName='XN--BCHER-KVA.XN--P1AI'),domain='xn--bcher-kva.xn--p1ai')
        self.assertEqual(page.response.state,'ok');self.assertFalse(page.raw['identity_claim'])

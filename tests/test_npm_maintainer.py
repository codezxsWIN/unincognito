import json
import tempfile
import unittest

from unincognito.net import Response, Transport
from unincognito.providers import Providers


class NpmMaintainerTests(unittest.TestCase):
    def probe(self, payload, status=200, state='ok'):
        endpoint='https://registry.npmjs.org/-/v1/search?text=maintainer%3Aexamplealias&size=20'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response(endpoint,status,json.dumps(payload),{'content-type':'application/json'},
                             '2026-01-01T00:00:00Z',state))
            return Providers(net).profile('https://npmjs.com/~examplealias')

    def test_exact_maintainer_is_a_registry_observation_without_profile_fetch(self):
        page=self.probe({'objects':[{'package':{'name':'example-pkg','maintainers':[
            {'username':'other','email':'private@example.org'},
            {'username':'examplealias','email':'secret@example.org'}]}}]})
        self.assertEqual(page.response.state,'ok')
        self.assertFalse(page.raw['profile_fetch_confirmed'])
        self.assertEqual(page.raw['registry_observation']['quote_format'],'parsed provider fields')
        self.assertNotIn('@example.org',page.raw['registry_observation']['quote'])
        self.assertEqual(json.loads(page.raw['account_quote'])['maintainer_username'],'examplealias')

    def test_no_match_is_unknown_and_does_not_expose_other_maintainers(self):
        page=self.probe({'objects':[{'package':{'name':'x','maintainers':[{'username':'someoneelse','email':'secret@example.org'}]}}]})
        self.assertEqual(page.response.state,'unknown')
        self.assertEqual(page.raw['registry_observation']['quote'],'')

    def test_access_errors_and_invalid_payload_are_not_absence(self):
        for status,state,expected in ((403,'blocked','blocked'),(429,'rate_limited','rate_limited'),(404,'absent','unknown')):
            with self.subTest(status=status):self.assertEqual(self.probe({},status,state).response.state,expected)
        self.assertEqual(self.probe({'objects':'wrong'}).response.state,'malformed')


if __name__=='__main__':unittest.main()

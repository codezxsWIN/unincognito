import json
import unittest
from unittest.mock import patch
from unincognito.model import source_family


class PublicSuffixFamilyTests(unittest.TestCase):
    def test_required_public_suffix_and_subdomain_cases(self):
        pairs=[('foo.co.uk','bar.co.uk',False),('www.example.com','api.example.com',True),
            ('github.com','gist.github.com',True),('example.co.jp','example.jp',False)]
        actual=[]
        with patch('socket.getaddrinfo',side_effect=AssertionError('Scoring attempted DNS')):
            for left,right,same in pairs:
                with self.subTest(left=left,right=right):
                    a,b=source_family('https://'+left),source_family('https://'+right)
                    self.assertEqual(a==b,same);actual.append(dict(left=left,right=right,left_family=a,right_family=b,same=same))
        print('PSL_CASES='+json.dumps(actual))

    def test_private_tenants_and_registered_profile_accounts_remain_separate(self):
        self.assertNotEqual(source_family('https://alice.github.io'),source_family('https://bob.github.io'))
        self.assertNotEqual(source_family('https://github.com/alice'),source_family('https://github.com/bob'))
        self.assertEqual(source_family('https://api.github.com/users/alice'),source_family('https://github.com/alice'))

    def test_unknown_suffix_preserves_host_and_snapshot_does_not_fetch(self):
        import tldextract
        with patch('requests.sessions.Session.request',side_effect=AssertionError('PSL attempted HTTP')):
            extractor=tldextract.TLDExtract(cache_dir=None,suffix_list_urls=(),include_psl_private_domains=True)
            self.assertEqual(extractor('foo.co.uk').top_domain_under_public_suffix,'foo.co.uk')
        self.assertEqual(source_family('https://one.unknownsuffix'),'https://one.unknownsuffix')

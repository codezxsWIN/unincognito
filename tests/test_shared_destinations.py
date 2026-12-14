import unittest
from copy import deepcopy
from unincognito.connections import audit_connections


class SharedDestinationTests(unittest.TestCase):
    def record(self, source, target, quotation):
        return dict(source_account=source,target_url=target,source_url=source,
                    source_hash='a'*64,fetched_at='2026-11-15T00:00:00Z',quote=quotation,
                    relation='published_ownership_claim',provider_verified=None)

    def test_common_exact_profile_retains_both_receipts_without_identity_claim(self):
        records=[self.record('https://github.com/realname','https://www.linkedin.com/in/public-person/','Published social field A'),
                 self.record('https://github.com/unrelatedAlias','https://linkedin.com/in/public-person','Published social field B'),
                 self.record('https://github.com/namesake','https://linkedin.com/in/different-person','Different target')]
        original=deepcopy(records)
        output=audit_connections(records)
        self.assertEqual(output[0]['shared_destination_references'][0]['quote'],'Published social field B')
        self.assertEqual(output[1]['shared_destination_references'][0]['source_account'],'https://github.com/realname')
        self.assertEqual(output[2]['shared_destination_references'],[])
        self.assertEqual(output[0]['connection_status'],'published_ownership_claim')
        self.assertNotIn('score',output[0])
        self.assertEqual(records,original)

    def test_identical_display_name_without_destination_does_not_join_accounts(self):
        records=[self.record('https://github.com/one','https://example.org/?user=one','Same display name'),
                 self.record('https://github.com/two','https://example.org/?user=two','Same display name')]
        self.assertTrue(all(not r['shared_destination_references'] for r in audit_connections(records)))

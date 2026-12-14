"""Live integration checks against HIBP's public, synthetic test accounts."""
from __future__ import annotations

from .email_sources import EmailSources, hibp_account_projector, merge_email_site_evidence
from .net import HIBP_TEST_CASES, HIBP_TEST_DOMAIN, Transport


async def run_hibp_test(cache, cases=None):
    selected = tuple(dict.fromkeys(cases if cases is not None else HIBP_TEST_CASES))
    if not selected or any(case not in HIBP_TEST_CASES for case in selected):
        raise ValueError('Choose documented HIBP integration-test cases')
    net = Transport(cache, mode='live', budget=4*len(selected), ttl=0, time_limit=120)
    results = []
    async with net:
        for case in selected:
            response = await net.async_hibp_test_account(case, hibp_account_projector)
            channel = EmailSources.hibp_account_result(response)
            channel['note'] = 'Live vendor-owned synthetic integration data; no real mailbox was verified or searched.'
            for row in channel['rows']:
                row.setdefault('timestamp', response.fetched_at)
                row.setdefault('body_hash', response.body_hash)
                row['test_data'] = True
            # Expected counts are the vendor's published test contract, not results.
            expected_breaches = {'account-exists': 1, 'multiple-breaches': 3, 'opt-out': 0}[case]
            count = sum(row.get('evidence_class') == 'breach' for row in channel['rows'])
            expected_status = 404 if case == 'opt-out' else 200
            results.append(dict(case=case, email=case+'@'+HIBP_TEST_DOMAIN,
                http_status=response.status, expected_http_status=expected_status,
                expected_breach_count=expected_breaches, breach_count=count,
                passed=response.status == expected_status and count == expected_breaches
                       and channel['state'] in ('ok', 'no_match'),
                channel=channel, site_table=merge_email_site_evidence([channel])))
    return dict(kind='hibp_vendor_integration_test', test_data=True, mailbox_control_verified=False,
                results=results, requests=net.used, request_limit=net.budget,
                http_attempts=net.http_attempts, events=net.events,
                scope='Only the three documented HIBP synthetic test accounts; real-address lookups require a production key and verified mailbox.')

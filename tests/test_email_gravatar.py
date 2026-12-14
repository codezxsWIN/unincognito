"""Public-profile HTTP contract and recursive published-link extraction."""
import hashlib
import unittest

import httpx

from unincognito.email_gravatar import check_gravatar


ADDRESS = 'Public.Subject@example.org'
DIGEST = hashlib.sha256(ADDRESS.lower().encode()).hexdigest()


class GravatarChannelTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, response):
        requests = []

        def respond(request):
            requests.append(request)
            return response

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
            rows = await check_gravatar(' ' + ADDRESS + ' ', session)
        self.assertEqual(len(requests), 1)
        self.assertEqual(str(requests[0].url), f'https://en.gravatar.com/{DIGEST}.json')
        return rows

    async def test_profile_extracts_three_urls_from_nested_fields_and_bio(self):
        about = 'Published writing at https://medium.com/@sample.writer.'
        rows = await self.request(httpx.Response(200, json={'entry': [{
            'requestHash': DIGEST,
            'displayName': 'Public Subject',
            'aboutMe': about,
            'urls': [{'value': 'https://github.com/sample-user'}],
            'other': {'links': ['https://personal.example/about']},
            'duplicate': 'https://github.com/sample-user',
        }]}))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['type'], 'gravatar_profile')
        self.assertEqual(row['display_name'], 'Public Subject')
        self.assertEqual(row['about_me'], about)
        self.assertEqual(row['quote'], about)
        self.assertEqual(row['email_sha256'], DIGEST)
        self.assertEqual(row['source_url'], f'https://en.gravatar.com/{DIGEST}')
        self.assertEqual(row['confidence'], 'medium')
        self.assertEqual(set(row['profile_urls']), {
            'https://medium.com/@sample.writer',
            'https://github.com/sample-user',
            'https://personal.example/about',
        })
        self.assertEqual(len(row['candidates']), 3)
        by_url = {candidate['profile_url']: candidate for candidate in row['candidates']}
        self.assertEqual(by_url['https://github.com/sample-user']['handle'], 'sample-user')
        self.assertEqual(by_url['https://github.com/sample-user']['platform'], 'GitHub')
        self.assertEqual(by_url['https://medium.com/@sample.writer']['handle'], 'sample.writer')
        self.assertIsNone(by_url['https://personal.example/about']['handle'])
        for candidate in row['candidates']:
            self.assertEqual(candidate['evidence_type'], 'gravatar_published_link')
            self.assertEqual(candidate['source_url'], row['source_url'])

    async def test_404_is_visible_profile_not_found_result(self):
        rows = await self.request(httpx.Response(404))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['type'], 'gravatar_not_found')
        self.assertEqual(rows[0]['http_status'], 404)
        self.assertEqual(rows[0]['email_sha256'], DIGEST)
        self.assertNotIn('registered', rows[0])

    async def test_hash_mismatch_is_parse_failure(self):
        rows = await self.request(httpx.Response(200, json={'entry': [{
            'requestHash': '0' * 64, 'displayName': 'Other person',
        }]}))
        self.assertEqual(rows[0]['type'], 'gravatar_parse_failure')

    async def test_block_and_rate_limit_are_visible_outcomes(self):
        for status, expected in [(403, 'gravatar_blocked'), (429, 'gravatar_rate_limited')]:
            with self.subTest(status=status):
                rows = await self.request(httpx.Response(status))
                self.assertEqual(rows[0]['type'], expected)
                self.assertEqual(rows[0]['http_status'], status)

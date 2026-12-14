import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from unincognito.native_search import scoped_profile_search
from unincognito.platform_registry import platforms


class ScopedFallbackTests(unittest.TestCase):
    def test_results_are_actual_profiles_from_requested_site(self):
        platform = next(p for p in platforms() if p.id == 'linkedin')
        subject = {'name': 'Synthetic Adult', 'context': {'city': 'Example City', 'occupation': 'Student'}}
        response = SimpleNamespace(state='ok')
        results = [
            {'url': 'https://www.linkedin.com/in/synthetic-adult', 'title': 'Synthetic Adult'},
            {'url': 'https://www.linkedin.com/posts/synthetic-adult_1', 'title': 'Post'},
            {'url': 'https://linkedin.com.evil.example/in/synthetic-adult', 'title': 'Impostor'},
            {'url': 'https://www.linkedin.com:444/in/synthetic-adult', 'title': 'Wrong port'},
            {'url': 'https://www.linkedin.com/in/synthetic-adult', 'title': 'Duplicate'},
        ]
        providers = SimpleNamespace(async_search=AsyncMock(return_value=(response, results)))
        query, actual, hits = asyncio.run(scoped_profile_search(providers, platform, subject))
        self.assertEqual(query, '"Synthetic Adult" "Example City" "Student" site:linkedin.com')
        providers.async_search.assert_awaited_once_with(query)
        self.assertIs(actual, response)
        self.assertEqual(hits, results[:1])

    def test_provider_error_never_yields_results(self):
        platform = next(p for p in platforms() if p.id == 'x')
        response = SimpleNamespace(state='rate_limited')
        providers = SimpleNamespace(async_search=AsyncMock(return_value=(response, [{'url': 'https://x.com/example'}])))
        _, actual, hits = asyncio.run(scoped_profile_search(providers, platform, {'name': 'Synthetic Adult'}))
        self.assertIs(actual, response)
        self.assertEqual(hits, [])


if __name__ == '__main__':
    unittest.main()

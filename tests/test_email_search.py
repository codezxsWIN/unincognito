"""Public email search contracts using recorded-shaped search and page responses."""
import hashlib
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from unincognito.email_search import email_queries, search_email, search_queries, extract_page_evidence
from unincognito.net import Response


ADDRESS = 'subject@example.org'
STAMP = '2026-12-08T09:00:00+00:00'


def response(url, body='', status=200, resolved_url=''):
    state = {403: 'blocked', 404: 'absent', 429: 'rate_limited'}.get(status, 'ok')
    return Response(url, status, body, {'content-type': 'text/html'}, STAMP, state,
                    resolved_url=resolved_url)


def provider(search_results=None, pages=None):
    search_results = search_results or {}
    pages = pages or {}

    async def search(query):
        status, urls = search_results.get(query, (200, []))
        return response('https://search.example/results', status=status), [{'url': url} for url in urls]

    async def fetch(url, **kwargs):
        return pages[url]

    net = SimpleNamespace(async_get=AsyncMock(side_effect=fetch), exhaustion_reason=Mock(return_value=''))
    return SimpleNamespace(async_search=AsyncMock(side_effect=search), net=net)


class EmailSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_mention_on_other_accounts_repository_does_not_expand_its_members(self):
        url='https://github.com/another-owner/project/forks'
        source=provider({'"seed"':(200,[url])},{url:response(url,
            '<p>seed</p><a href="https://github.com/member-one">Member</a>')})
        rows=await search_queries(['"seed"'],source,subject=dict(name='Example Adult',context={}),
                                  required_text='seed',intent='handle')
        page=next(row for row in rows if row.get('page_url')==url)
        self.assertEqual(page['admission']['basis'],'content_owner_mismatch')
        self.assertEqual(page['extracted_handles'],[])
        from unincognito.model import graph_dict
        graph=graph_dict({},public_seed=dict(url='https://github.com/seed',kind='public_profile'),public_evidence=rows)
        self.assertEqual(len(graph['nodes']),1)

    async def test_article_author_is_expandable_but_recommended_accounts_remain_observations(self):
        url='https://medium.com/@writer.name/a-public-post'
        body='''<p>Example Adult writer.name</p><a href="https://medium.com/@writer.name">Author</a>
        <a href="https://medium.com/@random-person">Recommended</a><p>@another_commenter</p>'''
        source=provider({'"writer.name"':(200,[url])},{url:response(url,body)})
        rows=await search_queries(['"writer.name"'],source,subject=dict(name='Example Adult',context={}),
                                  required_text='writer.name',intent='handle')
        page=next(row for row in rows if row.get('page_url')==url)
        self.assertEqual(page['extracted_handles'],['writer.name'])
        self.assertEqual(page['platform_links'],['https://medium.com/@writer.name'])
        self.assertIn('random-person',page['observed_handles'])
        self.assertIn('another_commenter',page['observed_handles'])

    def test_archive_links_resolve_to_published_profiles_without_toolbar_or_login_handles(self):
        body='''<div id="wm-ipp-base"><a href="https://github.com/archive-toolbar">Archive</a></div>
        <main><p>Author</p><a href="/web/20251222183128/https://medium.com/@writer.name">Writer</a>
        <a href="https://web.archive.org/web/20251222183128/https://github.com/real-author">Code</a>
        <a href="/web/20251222183128/https://medium.com/m/signin?user=Unrelated">Sign in</a></main>'''
        profiles,links,_=extract_page_evidence(body,'https://medium.com/@writer.name/article')
        self.assertEqual({item['handle'] for item in profiles},{'writer.name','real-author'})
        self.assertEqual(set(links),{'https://medium.com/@writer.name','https://github.com/real-author'})

    async def test_name_only_external_page_is_observation_not_an_account_or_expansion_source(self):
        url='https://hospital.example/doctor/example-adult'
        source=provider({'"Example Adult"':(200,[url])},{url:response(url,
            '<p>Dr. Example Adult, Test Town</p><a href="https://github.com/unrelated-author">Related author</a>')})
        subject=dict(name='Example Adult',context=dict(city='Test Town',college='Example College',occupation='student'))
        rows=await search_queries(['"Example Adult"'],source,subject=subject,required_text='Example Adult',intent='name')
        page=next(row for row in rows if row.get('page_url')==url)
        self.assertEqual(page['type'],'public_page_unattributed')
        self.assertEqual(page['admission']['status'],'needs_context')
        self.assertEqual(page['extracted_profiles'],[])
        from unincognito.model import graph_dict
        graph=graph_dict({},public_seed=dict(url='https://github.com/seed',kind='public_profile'),public_evidence=rows)
        self.assertNotIn(url,[node['url'] for node in graph['nodes']])
        self.assertNotIn('unrelated-author',[node.get('handle') for node in graph['nodes']])

    async def test_irrelevant_search_result_does_not_expand_other_commenters(self):
        url = 'https://news.ycombinator.com/item?id=123'
        source = provider({'"searched_alias"': (200, [url])}, {
            url: response(url, '<p>Unrelated discussion</p><a href="https://github.com/other_person">Code</a><p>u/commenter_one @commenter_two</p>')})
        rows = await search_queries(['"searched_alias"'], source, required_text='searched_alias')
        page = next(row for row in rows if row.get('page_url') == url)
        self.assertEqual(page['type'], 'public_page_no_handle_match')
        self.assertEqual(page['state'], 'no_match')
        self.assertEqual(page['http_status'], 200)
        self.assertEqual(page['extracted_profiles'], [])
        self.assertEqual(page['platform_links'], [])
        self.assertTrue(page['page_hash'])

    def test_navigation_is_not_identity_evidence_and_profile_tabs_are_deduplicated(self):
        body = '''<header role="banner"><div><a href="https://github.com/marketplace">Marketplace</a></div></header>
        <main><p>My accounts</p><a href="https://github.com/ExampleAlias#content">Code</a>
        <a href="https://github.com/examplealias?tab=stars">Stars</a>
        <a href="https://medium.com/@writer.name">Writing</a></main>
        <footer><a href="https://github.com/security">Security</a>u/not_an_author</footer>'''
        profiles, links, _ = extract_page_evidence(body, 'https://github.com/examplealias')
        self.assertEqual([profile['handle'] for profile in profiles], ['ExampleAlias', 'writer.name'])
        self.assertFalse(any('marketplace' in url or 'security' in url for url in links))
        self.assertFalse(any('#' in url for url in links))

    async def test_three_pages_emit_quotes_handles_links_and_every_query_outcome(self):
        fixtures = [
            ('https://example.org/one', f'<p>{ADDRESS} @alpha.one <a href="https://github.com/beta-two">code</a></p>', {'alpha.one', 'beta-two'}),
            ('https://example.org/two', f'<p>{ADDRESS} u/naïve.name-3 <a href="https://keybase.io/second">key</a></p>', {'naïve.name-3', 'second'}),
            ('https://example.org/three', f'<p>{ADDRESS} /~delta_code <a href="https://medium.com/@epsilon">writing</a></p>', {'delta_code', 'epsilon'}),
        ]
        pages = {url: response(url, body) for url, body, _ in fixtures}
        source = provider({f'"{ADDRESS}"': (200, list(pages))}, pages)
        rows = await search_email(ADDRESS, source)
        observed = [row for row in rows if row['type'] == 'email_in_public_page']
        self.assertEqual(len(observed), 3)
        by_url = {row['page_url']: row for row in observed}
        for url, body, handles in fixtures:
            row = by_url[url]
            self.assertIn(ADDRESS, row['quote'])
            self.assertEqual(set(row['extracted_handles']), handles)
            self.assertEqual(len(row['platform_links']), 1)
            linked = [item for item in row['extracted_profiles'] if item.get('profile_url')]
            self.assertTrue(all(item.get('platform') for item in linked))
            self.assertEqual(row['page_hash'], hashlib.sha256(body.encode()).hexdigest())
            self.assertEqual(row['fetched_at'], STAMP)
            self.assertFalse(row['archived'])
            self.assertIsNone(row['archive_date'])
        queries = [f'"{ADDRESS}"'] + [f'"{ADDRESS}" site:{host}' for host in (
            'github.com', 'pastebin.com', 'keybase.io', 'trello.com', 'disqus.com', 'medium.com', 'gitlab.com')]
        self.assertEqual(email_queries(ADDRESS), queries)
        self.assertEqual([call.args[0] for call in source.async_search.await_args_list], queries)
        query_rows = [row for row in rows if row['type'].startswith('email_search_')]
        self.assertEqual(len(query_rows), 8)
        self.assertEqual({row['query'] for row in query_rows}, set(queries))

    async def test_no_results_and_rate_limit_each_emit_query_result(self):
        limited = f'"{ADDRESS}" site:github.com'
        source = provider({limited: (429, [])})
        rows = await search_email(ADDRESS, source)
        by_query = {row['query']: row for row in rows}
        self.assertEqual(by_query[limited]['type'], 'email_search_rate_limited')
        self.assertEqual(by_query[f'"{ADDRESS}"']['type'], 'email_search_no_results')
        self.assertEqual(len(rows), 8)
        source.net.async_get.assert_not_awaited()

    async def test_all_handle_forms_in_text_and_url_query_are_extracted(self):
        url = 'https://example.org/contact'
        body = (f'<p>{ADDRESS} @mention u/redditor /user/member /u/short '
                '/@writer /profile/person /in/student /~home</p>'
                '<a href="https://example.net/?user=query_name">profile</a>')
        source = provider({f'"{ADDRESS}"': (200, [url])}, {url: response(url, body)})
        rows = await search_email(ADDRESS, source)
        page = next(row for row in rows if row['type'] == 'email_in_public_page')
        self.assertEqual(set(page['extracted_handles']), {
            'mention', 'redditor', 'member', 'short', 'writer', 'person', 'student', 'home', 'query_name'})

    async def test_403_fetches_one_archive_and_records_capture_time(self):
        url = 'https://example.org/contact'
        archive = 'https://web.archive.org/web/2024/' + url
        capture = 'https://web.archive.org/web/20240102030405/' + url
        body = f'<p>{ADDRESS} @archived_handle</p>'
        source = provider({f'"{ADDRESS}"': (200, [url])}, {
            url: response(url, status=403),
            archive: response(archive, body, resolved_url=capture),
        })
        rows = await search_email(ADDRESS, source)
        page = next(row for row in rows if row['type'] == 'email_in_public_page')
        self.assertEqual([call.args[0] for call in source.net.async_get.await_args_list], [url, archive])
        self.assertEqual(page['page_url'], url)
        self.assertTrue(page['archived'])
        self.assertEqual(datetime.fromisoformat(page['archive_date']),
                         datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
        self.assertEqual(page['extracted_handles'], ['archived_handle'])

    async def test_duplicate_urls_fetch_once_and_404_does_not_use_archive(self):
        url = 'https://example.org/missing'
        source = provider({query: (200, [url, url]) for query in email_queries(ADDRESS)},
                          {url: response(url, status=404)})
        rows = await search_email(ADDRESS, source)
        self.assertEqual(source.net.async_get.await_count, 1)
        self.assertFalse(any(row['type'] == 'email_in_public_page' for row in rows))
        self.assertEqual(len([row for row in rows if row['type'].startswith('email_search_')]), 8)

    async def test_exhausted_budget_keeps_all_query_outcomes(self):
        source = provider()
        source.net.exhaustion_reason.return_value = 'Request budget exhausted'
        rows = await search_email(ADDRESS, source)
        self.assertEqual(len(rows), 8)
        self.assertEqual({row['type'] for row in rows}, {'email_search_budget_exhausted'})
        self.assertEqual({row['query'] for row in rows}, set(email_queries(ADDRESS)))
        source.async_search.assert_not_awaited()
        source.net.async_get.assert_not_awaited()

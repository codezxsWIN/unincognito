import json
import tempfile
import unittest
from pathlib import Path
from unincognito.engine import Engine
from unincognito.model import canonical, digest, identity, source_family
from unincognito.net import Response
from unincognito.providers import ProfileHTML
from unincognito.public_reader import reader_payload
from unincognito.store import Store


class ConnectedProfilesTests(unittest.TestCase):
    def test_profile_aliases_and_tabs_share_source_family(self):
        for url in ('https://old.reddit.com/u/OtherAlias', 'https://reddit.com/user/otheralias/about'):
            self.assertEqual(canonical(url), 'https://reddit.com/user/otheralias')
            self.assertEqual(identity(url), ('reddit', 'otheralias'))
            self.assertEqual(source_family(url), 'https://reddit.com/user/otheralias')
        self.assertEqual(identity('https://youtube.com/@DifferentAlias/about'), ('youtube', 'DifferentAlias'))
        self.assertEqual(canonical('https://youtube.com/channel/UCabcdef/about'), 'https://youtube.com/channel/UCabcdef')

    def test_posts_videos_and_communities_are_not_profiles(self):
        for url in ('https://reddit.com/r/python', 'https://reddit.com/user/alias/comments/abc/title',
                    'https://youtube.com/watch?v=123', 'https://youtu.be/123',
                    'https://youtube.com/shorts/123'):
            self.assertEqual(identity(url)[0], 'web')

    def test_public_redirect_preserves_original_quote(self):
        parser = ProfileHTML('https://youtube.com/@DifferentAlias')
        parser.feed('<a rel="me" href="https://www.youtube.com/redirect?q=https%3A%2F%2Freddit.com%2Fu%2FThirdAlias">My Reddit</a>')
        target, quote, ownership = parser.links[0]
        self.assertEqual(target, 'https://reddit.com/u/ThirdAlias')
        self.assertIn('youtube.com/redirect', quote)
        self.assertTrue(ownership)

    def test_redirect_does_not_turn_ordinary_link_into_ownership(self):
        parser = ProfileHTML('https://reddit.com/user/alias')
        parser.feed('<a href="https://outbound.reddit.com/?url=https%3A%2F%2Fyoutube.com%2F%40OtherAlias">A channel</a>')
        self.assertEqual(parser.links[0][0], 'https://youtube.com/@OtherAlias')
        self.assertFalse(parser.links[0][2])

    def test_changed_handle_chain_reaches_reddit_without_matching_seed_name(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            seed = 'https://person.example.org'
            store = Store(directory / 'db')
            store.confirm('self', seed, {'occupation':'Student'}, True, True, seed_profiles=[seed])
            engine = Engine(store, 'self', directory / 'cache', 'offline', disabled=('handle', 'email', 'proof'))
            youtube = 'https://youtube.com/@TotallyDifferent'
            reddit = 'https://reddit.com/user/thirdalias'
            bodies = {
                seed: '<a rel="me" href="https://github.com/developerAlias">My code</a>',
                'https://api.github.com/users/developeralias': '{"login":"developeralias","type":"User","bio":"Student","blog":"https://youtube.com/@TotallyDifferent"}',
                youtube: '<title>TotallyDifferent</title><link rel="canonical" href="https://youtube.com/@TotallyDifferent"><meta name="description" content="Student"><a rel="me" href="https://www.youtube.com/redirect?q=https%3A%2F%2Freddit.com%2Fu%2FThirdAlias">My Reddit</a>',
                'https://reddit.com/u/ThirdAlias': '<title>ThirdAlias - Reddit</title><meta property="profile:username" content="ThirdAlias"><p>ThirdAlias</p>'}
            for url, body in bodies.items():
                mime = 'application/json' if 'api.github.com' in url else 'text/html'
                engine.net.put(Response(url, 200, body, {'content-type': mime}, '2026-01-01T00:00:00Z', 'ok'))
            # Generic YouTube HTML is deliberately not treated as a trusted
            # biography. Supply a URL-bound synthetic reader receipt instead.
            engine.providers.search_provider='groq'
            payload=json.dumps(reader_payload(youtube),sort_keys=True,separators=(',',':'))
            endpoint='https://api.groq.com/openai/v1/chat/completions#request-sha256='+digest(payload.encode())
            tool=dict(type='browser.open',name='browser.open',arguments=json.dumps({'id':youtube}),
                      search_results={'results':[dict(url=youtube,content='Student')]})
            engine.net.put(Response(endpoint,200,json.dumps({'choices':[{'message':{'executed_tools':[tool]}}]}),
                                    {'content-type':'application/json'},'2026-01-01T00:00:00Z','ok',request_body=payload))
            run = engine.run()
            nodes = {n['url']: n for n in run['graph']['nodes']}
            self.assertEqual(nodes[reddit]['hop'], 3)
            self.assertEqual(nodes[reddit]['state'], 'ok')
            self.assertEqual(nodes[reddit]['fetch_url'],'https://reddit.com/u/ThirdAlias')
            evidence = nodes[reddit]['evidence'][0]
            self.assertEqual(evidence['parent'], youtube)
            self.assertIn('redirect?q=', evidence['quote'])
            self.assertTrue(evidence['hard'])
            self.assertEqual(run['requests'], 0)  # Explicit offline regression proof.


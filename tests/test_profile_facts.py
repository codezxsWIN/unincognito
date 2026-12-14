import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from unincognito.net import Response, Transport, run_sync
from unincognito.providers import Providers
from unincognito.model import Candidate, Evidence, score
from unincognito.engine import Engine
from unincognito.store import Store

ID='76561198000000000'
SOURCE='https://steamcommunity.com/profiles/'+ID


def xml(privacy='public', account_id=ID, member=True):
    return ('<profile><steamID64>'+account_id+'</steamID64><steamID>Display Alias</steamID><customURL>vanity_alias</customURL>'+
            '<privacyState>'+privacy+'</privacyState>'+('<memberSince>August 21, 2019</memberSince>' if member else '')+
            '<summary><![CDATA[<a href="https://twitch.tv/different_alias">My channel</a>]]></summary>'+
            '<friends><friend><a href="https://github.com/unrelated">A friend</a></friend></friends></profile>')


class ProfileFactTests(unittest.TestCase):
    def profile(self, body, url=SOURCE):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        net=Transport(directory.name,'offline')
        net.put(Response(url+'?xml=1',200,body,{'content-type':'text/xml'},'2026-01-01T00:00:00Z','ok'))
        return run_sync(Providers(net).async_steam_profile(url,url.rsplit('/',1)[-1]))

    def test_public_profile_has_sourced_id_name_member_date_and_summary_links(self):
        page=self.profile(xml())
        values={f['field']:f['value'] for f in page.facts}
        self.assertEqual(values['steamID64'],ID)
        self.assertEqual(values['memberSince'],'August 21, 2019')
        self.assertEqual(page.name,'Display Alias')
        self.assertEqual([l[0] for l in page.links],['https://twitch.tv/different_alias'])
        self.assertTrue(all(f['source_hash']==page.response.body_hash and f['source_url']==SOURCE+'?xml=1' for f in page.facts))

    def test_private_profile_omits_member_date_and_connections(self):
        page=self.profile(xml(privacy='private'))
        self.assertEqual(page.response.state,'unknown')
        self.assertEqual(page.links,[])
        self.assertNotIn('memberSince',{f['field'] for f in page.facts})

    def test_missing_member_date_is_not_invented(self):
        page=self.profile(xml(member=False))
        self.assertNotIn('memberSince',{f['field'] for f in page.facts})

    def test_foreign_numeric_id_and_unbound_vanity_are_unknown(self):
        page=self.profile(xml(account_id='76561198000000001'))
        self.assertEqual(page.response.state,'unknown')
        self.assertEqual(page.facts,[])
        body=xml(privacy='private').replace('<customURL>vanity_alias</customURL>','')
        page=self.profile(body,'https://steamcommunity.com/id/vanity_alias')
        self.assertEqual(page.response.state,'unknown')
        self.assertIn('vanity binding',page.response.note)

    def test_entity_declarations_are_refused_without_parsing(self):
        with patch('unincognito.providers.ET.fromstring') as parse:
            self.assertEqual(self.profile('<!DOCTYPE profile [<!ENTITY x "data">]><profile/>').response.state,'unknown')
            parse.assert_not_called()

    def test_semantic_not_found_is_distinct_from_other_errors(self):
        page=self.profile('<response><error>The specified profile could not be found.</error></response>')
        self.assertEqual(page.response.state,'absent')
        self.assertEqual(self.profile('<response><error>Try later</error></response>').response.state,'unknown')

    def test_profile_facts_reach_graph_and_do_not_become_identity_votes(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory);store=Store(directory/'db')
            store.confirm('self',SOURCE,{},True,True,seed_profiles=[SOURCE])
            engine=Engine(store,'self',directory/'cache','offline',disabled=('handle','email','proof'))
            engine.net.put(Response(SOURCE+'?xml=1',200,xml(),{'content-type':'text/xml'},'2026-01-01T00:00:00Z','ok'))
            run=engine.run()
            node=next(n for n in run['graph']['nodes'] if n['platform']=='steam')
            self.assertIn('memberSince',{f['field'] for f in node['facts']})
            candidate=Candidate(SOURCE,state='ok')
            candidate.evidence=[Evidence('subject:self',SOURCE,'seed','https://search.example.org','search result','hash',0)]
            score(candidate,{'subject:self':1});before=candidate.score
            candidate.facts=node['facts']*20
            score(candidate,{'subject:self':1})
            self.assertEqual(candidate.score,before)


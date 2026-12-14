import json
import tempfile
import unittest
from pathlib import Path
from unincognito.providers import ProfileHTML
from unincognito.structured import profile_claims
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.store import Store


class StructuredProfileTests(unittest.TestCase):
    def test_hosted_profile_does_not_adopt_site_footer_accounts(self):
        parser=ProfileHTML('https://directory.example.org/profile/person')
        parser.feed('<main><a rel="me" href="https://github.com/actualAlias">My GitHub</a></main>'
                    '<footer><a rel="me" href="https://mastodon.social/@DirectoryBrand">Our company</a></footer>'
                    '<nav><a href="https://youtube.com/@DirectoryBrand">Videos</a></nav>')
        self.assertEqual([link[0] for link in parser.links],['https://github.com/actualAlias'])
        personal=ProfileHTML('https://person.example.org/')
        personal.feed('<footer><a rel="me" href="https://github.com/actualAlias">GitHub</a></footer>')
        self.assertEqual(len(personal.links),1)

    def test_sitewide_head_verification_is_not_profile_person_ownership(self):
        parser=ProfileHTML('https://directory.example.org/profile/person')
        parser.feed('<link rel="me" href="https://twitch.tv/SiteOperator"><script type="application/ld+json">'+
                    json.dumps({'@type':'ProfilePage','mainEntity':{'@type':'Person','sameAs':'https://github.com/personAlias'}})+'</script>')
        claims={url:ownership for url,_,ownership in parser.links}
        self.assertFalse(claims['https://twitch.tv/SiteOperator'])
        self.assertTrue(claims['https://github.com/personalias'])

    def test_nested_profile_main_entity_recovers_alias_and_links(self):
        value={'@type':'ProfilePage','mainEntity':{'@type':['Thing','Person'],'name':'Public Name',
               'alternateName':'DifferentAlias','description':'Public bio','sameAs':['https://twitch.tv/otheralias']}}
        names,text,links=profile_claims(value,'https://person.example.org')
        self.assertEqual(names,['Public Name','DifferentAlias'])
        self.assertEqual(text,['Public bio'])
        self.assertEqual(links[0][0],'https://twitch.tv/otheralias')
        self.assertIn('DifferentAlias',json.dumps(value))
        self.assertTrue(links[0][2])

    def test_graph_reference_follows_only_main_person(self):
        value={'@graph':[{'@type':'ProfilePage','@id':'https://person.example.org','mainEntity':{'@id':'#owner'}},
                         {'@type':'Person','@id':'#owner','name':'Owner','sameAs':{'@id':'https://reddit.com/user/otheralias'}},
                         {'@type':'Person','@id':'#commenter','sameAs':'https://github.com/commenter'}]}
        names,_,links=profile_claims(value,'https://person.example.org')
        self.assertEqual(names,['Owner'])
        self.assertEqual([l[0] for l in links],['https://reddit.com/user/otheralias'])

    def test_article_author_is_not_a_profile_owner(self):
        for value in ({'@type':'Article','author':{'@type':'Person','sameAs':'https://github.com/author'}},
                      {'@graph':[{'@type':'Article','author':{'@id':'#author'}},
                                 {'@type':'Person','@id':'#author','sameAs':'https://github.com/author'}]}):
            self.assertEqual(profile_claims(value,'https://news.example.org/story'),([],[],[]))

    def test_ambiguous_multiple_people_and_foreign_profile_are_not_ownership(self):
        for value in ([{'@type':'Person','sameAs':'https://github.com/one'},
                       {'@type':'Person','sameAs':'https://github.com/two'}],
                      {'@type':'ProfilePage','url':'https://other.example.org','mainEntity':{
                       '@type':'Person','sameAs':'https://github.com/other'}}):
            self.assertEqual(profile_claims(value,'https://person.example.org'),([],[],[]))

    def test_invalid_targets_do_not_break_valid_same_as_and_duplicates_collapse(self):
        value={'@type':'Person','sameAs':[None,123,'javascript:alert(1)',
                'https://twitch.tv/otheralias','https://twitch.tv/otheralias/']}
        links=profile_claims(value,'https://person.example.org')[2]
        self.assertEqual(len(links),1)
        self.assertEqual(links[0][0],'https://twitch.tv/otheralias')

    def test_rel_me_link_tag_and_parameterized_jsonld_type_are_read(self):
        parser=ProfileHTML('https://person.example.org')
        parser.feed('<link rel="me" href="https://github.com/otheralias"><script type="application/ld+json; charset=utf-8">'+
                    json.dumps({'@type':'ProfilePage','mainEntity':{'@type':'Person','name':'Owner','sameAs':'https://twitch.tv/otheralias'}})+'</script>')
        self.assertEqual({l[0] for l in parser.links},{'https://github.com/otheralias','https://twitch.tv/otheralias'})
        self.assertTrue(all(l[2] for l in parser.links))

    def test_nested_structured_claim_reaches_graph_and_connection_records(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory);store=Store(directory/'db');seed='https://person.example.org'
            store.confirm('self',seed,{},True,True,seed_profiles=[seed])
            engine=Engine(store,'self',directory/'cache','offline',disabled=('handle','email','proof'))
            body='<script type="application/ld+json">'+json.dumps({'@type':'ProfilePage','mainEntity':{
                '@type':'Person','name':'Public Person','sameAs':'https://twitch.tv/differentalias'}})+'</script>'
            engine.net.put(Response(seed,200,body,{'content-type':'text/html'},'2026-01-01T00:00:00Z','ok'))
            engine.net.put(Response('https://twitch.tv/differentalias',403,'Forbidden',{},'2026-01-01T00:00:00Z','blocked'))
            run=engine.run()
            connection=run['connections'][0]
            self.assertEqual(connection['target_url'],'https://twitch.tv/differentalias')
            self.assertEqual(connection['source_url'],seed)
            self.assertIn('sameAs',connection['quote'])
            target=next(n for n in run['graph']['nodes'] if n['platform']=='twitch')
            self.assertEqual(target['state'],'unknown')
            self.assertLessEqual(target['score'],.64)


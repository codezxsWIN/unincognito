import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store
from unincognito.self_declaration import annotate_profile


def page(url,links=()):
    response=Response(url,200,'Synthetic profile body',{'content-type':'text/html'},'2026-01-01T00:00:00Z','ok')
    return Page(url,response,name='Synthetic Person',text='Student in Example',links=list(links))


class HubFirstTests(unittest.TestCase):
    def engine(self,root):
        store=Store(root/'db');store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Example'},True,True,seed_profiles=['https://github.com/synthetic'])
        return Engine(store,'s',root/'cache','offline',disabled=('email','proof','domain'))

    def test_hub_and_three_linked_profiles_are_fetched_directly(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic',[('https://person.example/','My site',True)])
            node=engine.add(seed.url,engine.root,'seed',seed.response,'seed',0);node.provided_seed=True;engine.pages[node.url]=seed
            links=['https://codeberg.org/synthetic','https://dev.to/synthetic','https://medium.com/@synthetic']
            hub=page('https://person.example/',[(url,'Published link '+url,False) for url in links]);calls=[]
            async def fetch(url):calls.append(url);return hub if url==hub.url else page(url)
            with patch.object(engine.providers,'async_profile',side_effect=fetch),patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[])):
                asyncio.run(engine.async_hub_first())
            self.assertEqual(calls[0],hub.url)
            self.assertEqual(set(calls[1:]),set(links))
            self.assertEqual(len(calls),4)

    def test_no_links_falls_back_to_handle_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=seed)), \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[])), \
                 patch.object(engine.providers,'async_repository_content',AsyncMock(return_value=[])), \
                 patch.object(engine,'async_probe_handle',AsyncMock()) as probe, \
                 patch.object(engine,'async_keybase_reverse',AsyncMock()), \
                 patch.object(engine,'async_keybase_proofs',AsyncMock()), \
                 patch.object(engine,'async_domain_records',AsyncMock()), \
                 patch.object(engine,'async_seed_name_search',AsyncMock()), \
                 patch.object(engine,'async_read_evidence_pages',AsyncMock()), \
                 patch.object(engine,'async_handle_waves',AsyncMock()):
                asyncio.run(engine.async_run())
            self.assertTrue(any(call.args[0].provided_seed for call in probe.await_args_list))

    def test_nonplatform_link_is_fetched_once_without_becoming_a_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic')
            node=engine.add(seed.url,engine.root,'seed',seed.response,'seed',0);node.provided_seed=True;engine.pages[node.url]=seed
            target='https://other.example/about';readme=page(seed.url,[(target,'About',False),(target,'About again',False)])
            async def fetch(url):return page(url)
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=fetch)) as fetcher, \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[readme])):
                asyncio.run(engine.async_hub_first())
            self.assertEqual([c.args[0] for c in fetcher.await_args_list],[target])
            self.assertFalse(engine.platform_probes)
            self.assertIn(target,engine.evidence_pages)

    def test_declaration_plus_bound_fetch_preserves_sentence_and_tier(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic')
            node=engine.add(seed.url,engine.root,'seed',seed.response,'seed',0);node.provided_seed=True;engine.pages[node.url]=seed
            text='Find me on Codeberg at https://codeberg.org/synthetic.'
            readme=page('https://github.com/synthetic',[('https://codeberg.org/synthetic',text,True)])
            readme.text=text;annotate_profile(readme)
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=lambda url:page(url))), \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[readme])):
                asyncio.run(engine.async_hub_first())
            edge=next(e for e in engine.nodes['https://codeberg.org/synthetic'].evidence if e.type)
            self.assertEqual(edge.quote,text)
            self.assertEqual(edge.type,'self_declaration_plus_fetch_confirmation')
            self.assertEqual(edge.strength_tier,'self_declaration_plus_fetch_confirmation')

    def test_registry_record_does_not_claim_profile_page_was_fetched(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic')
            node=engine.add(seed.url,engine.root,'seed',seed.response,'seed',0);node.provided_seed=True;engine.pages[node.url]=seed
            text='Find me on npm at https://npmjs.com/~synthetic.'
            readme=page(seed.url,[('https://npmjs.com/~synthetic',text,True)])
            readme.text=text;annotate_profile(readme)
            npm=page('https://npmjs.com/~synthetic');npm.raw['profile_fetch_confirmed']=False
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=npm)), \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[readme])):
                asyncio.run(engine.async_hub_first())
            edge=next(e for e in engine.nodes[npm.url].evidence if e.type)
            self.assertEqual(edge.type,'self_declaration_plus_handle_match')
            self.assertIn('profile page not fetched',edge.detail)

    def test_later_provider_claim_anchors_hub_link_without_duplicating_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));seed=page('https://github.com/synthetic')
            node=engine.add(seed.url,engine.root,'seed',seed.response,'seed',0)
            node.provided_seed=True;engine.pages[node.url]=seed
            target='https://www.linkedin.com/in/independent-alias/'
            quote='{"provider":"linkedin","url":"'+target+'"}'
            response=Response('https://api.github.com/users/synthetic/social_accounts',200,
                              '['+quote+']',{},'2026-01-01T00:00:00Z','ok')
            social=Page(seed.url,response,links=[(target,quote,True)])
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=lambda url:page(url))), \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[social])):
                asyncio.run(engine.async_hub_first())
            linked=engine.nodes['https://linkedin.com/in/independent-alias']
            engine.add_page_links(node,social)
            engine.add_page_links(node,social)
            self.assertEqual(len(linked.evidence),1)
            self.assertTrue(linked.evidence[0].hard)
            self.assertEqual(linked.evidence[0].connection['relation'],'published_ownership_claim')
            self.assertTrue(engine.anchored_reader_path(linked))

    def test_new_response_receipt_is_retained_even_when_link_quote_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));target='https://codeberg.org/independent-alias'
            first=Response('https://example.org/about',200,'first public page body',{},'2026-01-01T00:00:00Z','ok')
            second=Response(first.url,200,'updated public page body',{},'2026-01-02T00:00:00Z','ok')
            for response in (first,second):
                node=engine.add(target,engine.root,'crosslink',response,'Find me on Codeberg',1)
            self.assertEqual({e.source_hash for e in node.evidence},{first.body_hash,second.body_hash})
            engine.recalculate()
            self.assertEqual(node.calculation['independent_sources'],1)

    def test_repeated_weak_observation_does_not_downgrade_a_declaration(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory));response=page('https://example.org/about').response
            target='https://codeberg.org/independent-alias'
            node=engine.add(target,engine.root,'crosslink',response,'Find me on Codeberg',1,hard=True)
            evidence=node.evidence[0]
            evidence.type=evidence.strength_tier='self_declaration_plus_fetch_confirmation'
            engine.add(target,engine.root,'crosslink',response,'Find me on Codeberg',1)
            self.assertEqual(len(node.evidence),1)
            self.assertTrue(evidence.hard)
            self.assertEqual(evidence.strength_tier,'self_declaration_plus_fetch_confirmation')

    def test_declared_profile_fields_expand_before_wave2_without_early_probes(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(Path(directory))
            seed_url='https://github.com/synthetic'
            alias_url='https://codeberg.org/nonlexicalalias'
            child_url='https://dev.to/secondalias'
            seed=page(seed_url)
            declaration='Find me on Codeberg at '+alias_url+'.'
            readme=page(seed_url,[(alias_url,declaration,True)])
            readme.text=declaration;annotate_profile(readme)
            alias=page(alias_url,[(child_url,'My other account',True)])
            pages={seed_url:seed,alias_url:alias,child_url:page(child_url)}
            before_wave2=[]
            original_waves=engine.async_handle_waves

            async def wave():
                before_wave2.append((engine.nodes[alias_url].expanded,
                                     child_url in engine.nodes,
                                     'nonlexicalalias' in engine.handles))
                await original_waves()

            async def probe(node,**kwargs):
                if node.handle!='synthetic':
                    self.assertTrue(any(row['handle']==node.handle for row in engine.wave2_queue_ordered))
                engine.handles.add(node.handle)

            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=lambda url:pages[url])), \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[readme])), \
                 patch.object(engine.providers,'async_repository_content',AsyncMock(return_value=[])), \
                 patch.object(engine,'async_probe_handle',side_effect=probe), \
                 patch.object(engine,'async_seed_name_search',AsyncMock()), \
                 patch.object(engine,'async_read_evidence_pages',AsyncMock()), \
                 patch.object(engine,'async_handle_waves',side_effect=wave):
                asyncio.run(engine.async_run())
            self.assertEqual(before_wave2,[(True,True,False)])
            self.assertEqual({row['handle'] for row in engine.wave2_queue_ordered},
                             {'nonlexicalalias','secondalias'})

if __name__=='__main__':unittest.main()

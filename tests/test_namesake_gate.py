import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store
from unincognito.self_declaration import annotate_profile


class NamesakeGateTests(unittest.TestCase):
    def declared_alias(self, root, *, anchored=True):
        store=Store(root/'db')
        store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Exampleville'},True,True,
                      seed_profiles=['https://github.com/synthetic'])
        engine=Engine(store,'s',root/'cache','offline',disabled=('email','proof','domain'))
        source_url='https://github.com/synthetic'
        target='https://codeberg.org/independent-alias'
        response=Response(source_url,200,'profile',{},'2026-01-01T00:00:00Z','ok')
        source=engine.add(source_url,engine.root,'seed',response,'seed',0)
        source.provided_seed=anchored
        engine.pages[source.url]=Page(source_url,response)
        sentence='Find me on Codeberg at '+target+'.'
        readme_response=Response('https://api.github.com/repos/synthetic/synthetic/readme',200,
                                sentence,{},'2026-01-01T00:00:00Z','ok')
        readme=annotate_profile(Page(source_url,readme_response,text=sentence,
                                    links=[(target,sentence,True)]))
        destination_response=Response(target,200,'Independent alias',{},'2026-01-01T00:00:00Z','ok')
        destination=Page(target,destination_response,name='Independent Alias',text='')
        with patch.object(engine.providers,'async_profile',AsyncMock(return_value=destination)), \
             patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[readme])):
            asyncio.run(engine.async_hub_first(seeds=[source]))
        return engine,source,engine.nodes[target],destination

    def test_fetched_self_declaration_allows_alias_expansion_without_context_match(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,source,node,page=self.declared_alias(Path(directory))
            self.assertEqual(node.evidence[0].strength_tier,'self_declaration_plus_fetch_confirmation')
            self.assertTrue(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'self_declared_link')
            self.assertEqual(node.operator_decision,'')
            self.assertFalse(node.provided_seed)
            self.assertEqual(node.evidence[0].parent,source.url)

    def test_declaration_on_an_unanchored_source_does_not_bypass_namesake_check(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,_,node,page=self.declared_alias(Path(directory),anchored=False)
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertNotEqual(node.namesake_status,'self_declared_link')

    def test_excluded_source_does_not_authorize_declared_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,source,node,page=self.declared_alias(Path(directory))
            source.operator_decision='excluded'
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertNotEqual(node.namesake_status,'self_declared_link')

    def check(self,name,bio,location='Elsewhere'):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Exampleville'},True,True)
            engine=Engine(store,'s',root/'cache','offline')
            url='https://github.com/other'
            response=Response('https://api.github.com/users/other',200,'profile',{},'2026-01-01T00:00:00Z','ok')
            raw=dict(login='other',type='User',name=name,bio=bio,company='Other Corp',location=location,blog='')
            node=engine.add(url,engine.root,'seed',response,'lead',0)
            accepted=asyncio.run(engine.async_context_gate(node,Page(url,response,name=name,text=bio,raw=raw)))
            check=next(f for f in node.facts if f.get('type')=='namesake_check')
            return node,accepted,check

    def test_name_match_with_only_location_mismatch_remains_possible_namesake(self):
        node,accepted,check=self.check('Synthetic Person','Quantitative analyst')
        self.assertFalse(accepted);self.assertEqual(node.namesake_status,'possible_namesake')
        self.assertEqual(check['fields_values']['location'],'Elsewhere');self.assertEqual(check['tokens_found'],[])
        self.assertEqual(check['decision'],'possible_namesake')
        self.assertEqual(check['context_mismatches'][0]['profile_field'],'location')

    def test_matching_bio_token_allows_expansion_without_identity_claim(self):
        node,accepted,check=self.check('Synthetic Person','Computer science student',location=None)
        self.assertTrue(accepted);self.assertEqual(node.namesake_status,'context_match')
        self.assertEqual(check['tokens_found'],['student']);self.assertIsNone(check['identity_probability'])

    def test_no_match_without_two_context_conflicts_remains_possible_namesake(self):
        node,accepted,check=self.check('Another Person','Quantitative analyst')
        self.assertFalse(accepted);self.assertEqual(node.namesake_status,'possible_namesake')
        self.assertEqual(check['decision'],'possible_namesake')

    def test_prior_name_only_lead_is_refetched_before_rechecking(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            subject=store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Exampleville'},True,True)
            url='https://github.com/other'
            prior_node=dict(url=url,platform='github',state='ok',namesake_status='possible_namesake',
                            observed_urls=[url],facts=[dict(field='name',source_url='https://api.github.com/users/other',source_hash='a'*64)])
            old=dict(subject_id='s',consent_sha256=subject['consent_sha256'],mode='offline',state='partial',graph=dict(nodes=[prior_node]))
            store.save_run('old','s',old)
            engine=Engine(store,'s',root/'cache','offline')
            response=Response('https://api.github.com/users/other',200,'new response',{},'2026-02-02T00:00:00Z','ok')
            raw=dict(login='other',type='User',name='Synthetic Person',bio='Quantitative analyst',company='Other Corp',location='Elsewhere',blog='')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(url,response,name=raw['name'],text=raw['bio'],raw=raw))) as fetch:
                asyncio.run(engine.async_recheck_namesake_hints())
            fetch.assert_awaited_once_with(url)
            node=engine.nodes[url];check=next(f for f in node.facts if f.get('type')=='namesake_check')
            self.assertEqual(node.namesake_status,'possible_namesake')
            self.assertEqual(check['fields_values']['location'],'Elsewhere')
            self.assertEqual(check['source_hash'],response.body_hash)
            self.assertNotEqual(check['source_hash'],'a'*64)

    def test_prior_hints_require_same_subject_consent_and_unexcluded_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            subject=store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True)
            node=dict(url='https://github.com/other',platform='github',state='ok',namesake_status='possible_namesake',
                      observed_urls=['https://github.com/other'],facts=[dict(field='name',source_url='https://api.github.com/users/other',source_hash='a'*64)],operator_decision='excluded')
            prior=dict(subject_id='s',consent_sha256=subject['consent_sha256'],mode='offline',state='partial',graph=dict(nodes=[node]))
            store.save_run('old','s',prior)
            self.assertEqual(store.prior_namesake_profile_urls('s',subject['consent_sha256'],'offline'),[])
            with self.assertRaises(PermissionError):store.prior_namesake_profile_urls('s','wrong','offline')

if __name__=='__main__':unittest.main()

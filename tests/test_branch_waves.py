"""Synthetic multi-wave and namesake tests; no actual internet traffic."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.model import Candidate
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


def response(url,status=200):
    return Response(url,status,'Synthetic profile',{},'2026-01-01T00:00:00Z','ok' if status==200 else 'absent')

def profile_page(url,*,name='Synthetic Adult',bio='Student Example College',links=()):
    """Bound fields for scheduling tests; this helper is not adapter/live proof."""
    if url.startswith('https://github.com/'):
        login=url.rsplit('/',1)[-1]
        raw=dict(login=login,type='User',name=name,bio=bio,company=None,location=None,blog='')
        bound=Response('https://api.github.com/users/'+login,200,json.dumps(raw),{},'2026-01-01T00:00:00Z','ok')
        return Page(url,bound,name=name,text=bio,links=list(links),raw=raw)
    return Page(url,response(url),name=name,text=bio,links=list(links))

class BranchWavesTests(unittest.TestCase):
    def make(self,folder):
        root=Path(folder);store=Store(root/'db')
        store.confirm('self','Synthetic Adult',{'occupation':'Student','college':'Example College','city':'Example City'},True,True)
        return Engine(store,'self',root/'cache','offline',budget=200)

    def test_bounded_handle_waves_prioritize_crosslink_and_skip_ineligible_kinds(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);seed_url='https://github.com/startalias'
            seed=engine.add(seed_url,engine.root,'seed',response(seed_url),'Seed',0)
            seed.provided_seed=True;engine.handles.add(seed.handle)
            owner_url='https://linkedin.com/in/sourceperson'
            owner=engine.add(owner_url,seed.url,'crosslink',response(seed.url),'Source profile',1)
            engine.handles.add(owner.handle)
            medium_url='https://medium.com/@akshaydamle.code'
            medium=engine.add(medium_url,owner.url,'crosslink',response(owner.url),'My profile '+medium_url,2)
            other_url='https://codeberg.org/otheralias'
            other=engine.add(other_url,seed.url,'crosslink',response(seed.url),'Another profile',1)
            other.handle='döt-नाम_1'  # Preserve the observed Unicode handle verbatim.
            visited=[]
            async def inspect(node):
                page=profile_page(node.url);engine.pages[node.url]=page;return page
            async def probe(node,probes_only=False):
                visited.append((node.handle,probes_only));engine.handles.add(node.handle)
                if node is medium:
                    url='https://github.com/third-alias'
                    engine.add(url,medium.url,'crosslink',response(medium.url),'Third wave',3)
                elif node.handle=='third-alias':
                    url='https://github.com/fourth-alias'
                    engine.add(url,node.url,'crosslink',response(node.url),'Fourth wave',4)
            with patch.object(engine,'async_inspect',side_effect=inspect),patch.object(engine,'async_probe_handle',side_effect=probe):
                asyncio.run(engine.async_handle_waves())
            self.assertEqual(visited,[('akshaydamle.code',True),('döt-नाम_1',True),('third-alias',True)])
            self.assertNotIn('fourth-alias',engine.handles)
            self.assertIn('three-wave cap reached',engine.wave3_reason)

            # Exercise the actual probe filtering separately in the same case.
            engine.handles.remove(medium.handle);engine.pages[medium.url]=Page(medium.url,response(medium.url))
            from unincognito.platform_registry import platforms
            registry=[p for p in platforms() if p.id in ('github','medium','x','spotify')]
            async def missing(url):return Page(url,response(url,404))
            with patch('unincognito.platform_registry.platforms',return_value=registry),patch.object(engine.providers,'async_profile',side_effect=missing):
                asyncio.run(engine.async_probe_handle(medium,probes_only=True))
            records=[p for p in engine.platform_probes if p.get('handle')=='akshaydamle.code']
            self.assertEqual({p['platform'] for p in records if p['state']=='skipped-by-kind'},{'x','spotify'})
            self.assertTrue(any(p['platform']=='github' and p['state']=='absent' for p in records))

    def test_context_gate_never_uses_search_snippet_or_url(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder)
            r=response('https://search.example.org');node=engine.add('https://github.com/student-example',engine.root,'seed',r,'Student at Example College',0)
            page=profile_page(node.url,name='A Different Doctor',bio='Cardiology, elsewhere')
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'excluded')
            self.assertIn('Neither the supplied name nor a context token',node.namesake_reason)
            page=profile_page(node.url,name='Synthetic Adult',bio='Studying at Example College')
            self.assertTrue(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_match')
            page.response.state='blocked';page.text='Student Example College'
            with patch.object(engine,'async_read_profile_evidence',AsyncMock(return_value=(None,[]))):
                self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_unavailable')
            node.provided_seed=True
            self.assertTrue(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'seed_exempt')

    def test_context_gate_rejects_nonbiographical_and_unbound_reader_content(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);url='https://codeberg.org/student-example'
            node=engine.add(url,engine.root,'seed',response('https://search.example.org'),'lead',0)
            page=Page(url,response(url),name='Synthetic Adult',text='Student at Example College',
                      raw={'context_is_biographical':False})
            with patch.object(engine,'async_read_profile_evidence',AsyncMock(return_value=(None,[]))):
                self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_unavailable')
            provider=response('https://search.example.org')
            other=dict(url='https://codeberg.org/someone-else',parent_url=None,state='ok',
                       text='Synthetic Adult Student at Example College',links=[])
            with patch.object(engine,'read_public_page',AsyncMock(return_value=(provider,[other]))):
                self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_unavailable')
            self.assertFalse(any(e.mechanism=='context' for e in node.evidence))
            self.assertNotIn(other['url'],engine.evidence_pages)
            # Even a substituted reader implementation cannot pass an unbound record.
            with patch.object(engine,'async_read_profile_evidence',AsyncMock(return_value=(provider,[other]))):
                self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            own=dict(other,url=url)
            with patch.object(engine,'read_public_page',AsyncMock(return_value=(provider,[own]))):
                self.assertTrue(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_match')
            self.assertIn(url,node.namesake_reason)

    def test_new_handles_from_links_fan_out_in_subsequent_waves(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);source='https://github.com/startalias';next_url='https://github.com/differentalias';last='https://gitlab.com/finalalias';fan='https://chess.com/member/differentalias'
            seed=engine.add(source,engine.root,'seed',response(source),'Synthetic starting profile',0);seed.provided_seed=True
            pages={source:profile_page(source,links=[(next_url,'My GitHub '+next_url,False)]),
                   next_url:profile_page(next_url,links=[(last,'My GitLab '+last,False)]),
                   last:profile_page(last),fan:profile_page(fan)}
            engine.pages[source]=pages[source]
            async def lookup(url):return pages.get(url) or Page(url,response(url,404))
            search=AsyncMock(return_value=(response('https://search.example.org'),[]))
            with patch.object(engine.providers,'async_profile',side_effect=lookup),patch.object(engine.providers,'async_search',search),patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[])),patch.object(engine.providers,'async_commits',AsyncMock(return_value=[])),patch.object(engine,'async_keybase_reverse',AsyncMock()),patch.object(engine,'async_keybase_proofs',AsyncMock()),patch.object(engine,'async_domain_records',AsyncMock()):
                asyncio.run(engine.async_process_queue())
            self.assertTrue({'startalias','differentalias','finalalias'} <= engine.handles)
            self.assertEqual(engine.nodes[next_url].namesake_status,'context_match')
            self.assertEqual(engine.nodes[last].namesake_status,'context_match')
            self.assertGreaterEqual(engine.nodes[last].hop,2)
            self.assertIn(fan,engine.nodes)
            self.assertTrue(any(p.get('parent')==next_url and p.get('handle')=='differentalias' for p in engine.platform_probes))
            scoped=[call.args[0] for call in search.await_args_list]
            self.assertIn('"differentalias" site:reddit.com',scoped)
            self.assertIn('"differentalias" site:wattpad.com',scoped)
            self.assertEqual(engine.net.http_attempts,[])

    def test_scoped_search_keeps_only_matching_observed_result_and_quote(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);url='https://github.com/differentalias'
            node=engine.add(url,engine.root,'seed',response(url),'Provided synthetic profile',0)
            node.provided_seed=True;engine.pages[url]=Page(url,response(url),name='Synthetic Adult',text='Student')
            search_response=response('https://search.example.org')
            async def search(query):
                if query=='"differentalias" site:reddit.com':
                    return search_response,[{'url':'https://reddit.com/user/differentalias','title':'differentalias', 'description':''},
                                            {'url':'https://reddit.com/user/unrelated','title':'unrelated','description':''}]
                return search_response,[]
            async def missing(target):return Page(target,response(target,404))
            with patch.object(engine.providers,'async_search',side_effect=search),patch.object(engine.providers,'async_profile',side_effect=missing):
                asyncio.run(engine.async_probe_handle(node))
            candidate=engine.nodes['https://reddit.com/user/differentalias']
            observed=[e for e in candidate.evidence if e.observation_type=='search_provider_record']
            self.assertTrue(any(e.quote=='differentalias' and e.source_hash==search_response.body_hash for e in observed))
            self.assertNotIn('https://reddit.com/user/unrelated',engine.nodes)
            self.assertTrue(any('site:reddit.com' in e.detail for e in observed))
            self.assertEqual(engine.net.http_attempts,[])

    def test_site_scoped_search_excludes_offsite_results_and_host_lookalikes(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);url='https://github.com/differentalias'
            node=engine.add(url,engine.root,'seed',response(url),'Provided synthetic profile',0)
            node.provided_seed=True;engine.pages[url]=Page(url,response(url),name='Synthetic Adult',text='Student')
            search_response=response('https://search.example.org')
            async def search(query):
                if query=='"differentalias" site:reddit.com':
                    return search_response,[
                        {'url':'https://www.reddit.com/user/differentalias','title':'differentalias'},
                        {'url':'https://github.com/differentalias.extra','title':'differentalias'},
                        {'url':'https://reddit.com.evil.example/user/differentalias','title':'differentalias'},
                        {'url':'https://reddit.com@evil.example/user/differentalias','title':'differentalias'},
                        {'url':'https://reddit.com:invalid/user/differentalias','title':'differentalias'},
                    ]
                return search_response,[]
            async def missing(target):return Page(target,response(target,404))
            with patch.object(engine.providers,'async_search',side_effect=search),patch.object(engine.providers,'async_profile',side_effect=missing):
                asyncio.run(engine.async_probe_handle(node))
            candidate=engine.nodes['https://reddit.com/user/differentalias']
            observed=[e for e in candidate.evidence if 'site:reddit.com' in e.detail]
            self.assertEqual(len(observed),1)
            self.assertEqual((observed[0].source_hash,observed[0].quote),(search_response.body_hash,'differentalias'))
            self.assertNotIn('https://github.com/differentalias.extra',engine.nodes)
            self.assertFalse(any('evil.example' in target for target in engine.nodes))
            self.assertTrue(any('site:reddit.com' in note and '4 off-site result(s)' in note for note in engine.notes))

    def test_scoped_search_runs_while_profile_probes_are_in_flight(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=self.make(folder);url='https://github.com/differentalias'
            node=engine.add(url,engine.root,'seed',response(url),'Provided synthetic profile',0)
            node.provided_seed=True;engine.pages[url]=Page(url,response(url),name='Synthetic Adult',text='Student')
            async def check_overlap():
                probe_started=asyncio.Event();scoped_started=asyncio.Event()
                async def lookup(target):
                    probe_started.set()
                    await scoped_started.wait()
                    return Page(target,response(target,404))
                async def search(query):
                    if query=='"differentalias" site:reddit.com':
                        await probe_started.wait()
                        scoped_started.set()
                        return response('https://search.example.org'),[{
                            'url':'https://reddit.com/user/differentalias',
                            'title':'differentalias','description':''}]
                    return response('https://search.example.org'),[]
                with patch.object(engine.providers,'async_profile',side_effect=lookup), \
                     patch.object(engine.providers,'async_search',side_effect=search):
                    await asyncio.wait_for(engine.async_probe_handle(node),timeout=2)
                self.assertTrue(probe_started.is_set() and scoped_started.is_set())
            asyncio.run(check_overlap())
            self.assertIn('https://reddit.com/user/differentalias',engine.nodes)
            self.assertTrue(any(p.get('handle')=='differentalias' for p in engine.platform_probes))
            self.assertEqual(engine.net.http_attempts,[])

if __name__=='__main__':unittest.main()

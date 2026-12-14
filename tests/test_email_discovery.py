"""Synthetic HTTP protocol tests for email-first mode in the existing engine."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

from unincognito.cli import main
from unincognito.email_discovery import EmailPrivacy, extract_email_handles, EmailDiscoverySources, registration_table
from unincognito.engine import Engine
from unincognito.model import now
from unincognito.net import Response, Transport
from unincognito.providers import Page, Providers
from unincognito.store import Store

ADDRESS='foo@example.com'


class EmailSeedTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.store=Store(self.root/'db')
        self.store.confirm('email-case','Example Adult',{'seed_email':ADDRESS,'city':'Thane'},True,True)
        self.engine=Engine(self.store,'email-case',self.root/'cache','offline',budget=5,use_prior_hints=False)

    def test_email_root_is_the_only_plaintext_export_location(self):
        self.engine.notes.append('Query '+ADDRESS)
        self.engine.queries.add('"'+ADDRESS+'"')
        result=self.engine.result()
        seed=result['graph']['nodes'].pop(0)
        self.assertEqual(seed['type'],'email_seed')
        self.assertEqual(seed['identifier'],ADDRESS)
        self.assertNotIn(ADDRESS,json.dumps(result))
        self.assertNotIn(quote(ADDRESS,safe=''),json.dumps(result))
        self.assertIn(self.engine.email_privacy.sha256,json.dumps(result))

    def test_offline_seed_only_run_is_pending_not_error(self):
        result=self.engine.result(final=True)
        self.assertEqual(result['state'],'pending')
        self.assertEqual(result['warning'],'Seed accepted; no discovery waves run yet')
        self.assertEqual(len([node for node in result['graph']['nodes'] if node.get('kind')=='email_seed']),1)
        self.assertEqual(result['graph']['edges'],[])

    def test_real_transport_logs_and_receipt_metadata_redact_and_replay(self):
        net=self.engine.net
        net.mode='live'
        url='https://example.org/search?q='+quote(ADDRESS,safe='')
        request=AsyncMock(return_value=(200,{'content-type':'application/json'},b'{"ok":true}'))
        with patch('unincognito.net.check_public'),patch.object(net,'_request',request):
            response=asyncio.run(net.async_get(url,api=True))
        response.note='Updated observation for '+ADDRESS
        for record in (net.events,net.http_attempts):
            serialized=json.dumps(record)
            self.assertNotIn(ADDRESS,serialized)
            self.assertNotIn(quote(ADDRESS,safe=''),serialized)
        for filename in net.cache.glob('*.json'):
            self.assertNotIn(ADDRESS,filename.read_text())
            self.assertNotIn(quote(ADDRESS,safe=''),filename.read_text())
        self.assertEqual(net.cached(url).url,url)

    def test_scan_cli_accepts_email_and_context_and_writes_artifacts(self):
        out=self.root/'cli/graph.json'
        stdout=io.StringIO()
        with redirect_stdout(stdout):
            code=main(['--data',str(self.root/'cli-db'),'scan','--email',ADDRESS,
                '--context','Example Adult, Thane','--confirm-consent','--adult',
                '--mode','offline','--budget','1','--cache',str(self.root/'cli-cache'),'--out',str(out)])
        self.assertEqual(code,0,stdout.getvalue())
        result=json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual(result['graph']['nodes'][0]['identifier'],ADDRESS)
        self.assertNotIn(ADDRESS,stdout.getvalue())
        self.assertTrue((out.parent/'email_registration_table.json').exists())
        self.assertTrue((out.parent/'email_discovery_evidence.json').exists())

    def test_repeating_identical_intake_preserves_existing_consent(self):
        args=['--data',str(self.root/'repeat-db'),'scan','--email',ADDRESS,'--context','Example Adult, Thane',
              '--confirm-consent','--adult','--mode','offline','--budget','1','--cache',str(self.root/'repeat-cache'),
              '--out',str(self.root/'repeat/graph.json')]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args),0)
            first=json.loads((self.root/'repeat/graph.json').read_text(encoding='utf-8'))
            self.assertEqual(main(args),0)
            second=json.loads((self.root/'repeat/graph.json').read_text(encoding='utf-8'))
        self.assertEqual(first['consent_sha256'],second['consent_sha256'])

    def test_unlinked_candidate_stays_possible_namesake_and_cannot_expand(self):
        response=Response('https://example.org/public',200,'Unrelated person',{},now(),'ok')
        node=self.engine.add('https://github.com/unrelated',self.engine.root,'seed',response,'Search lead',1)
        self.assertEqual(node.namesake_status,'possible_namesake')
        page=Page(node.url,response,text='Unrelated person',raw={'context_is_biographical':False})
        accepted=asyncio.run(self.engine.async_context_gate(node,page))
        self.assertFalse(accepted)
        self.assertEqual(node.namesake_status,'possible_namesake')

    def test_email_query_from_linked_parent_does_not_make_a_fetched_evidence_chain(self):
        source=Response('https://example.org/about',200,'Contact '+ADDRESS,{},now(),'ok')
        parent=self.engine.add(source.url,self.engine.root,'email',source,'Contact '+ADDRESS,1,
            connection={'email_seed_sha256':self.engine.email_privacy.sha256},observation_type='email_in_public_page')
        search=Response('https://api.search.brave.com/res/v1/web/search',200,'{}',{},now(),'ok')
        child=self.engine.add('https://github.com/unrelated',parent.url,'email',search,'Unverified search title',2,
            connection={'email_seed_sha256':self.engine.email_privacy.sha256},observation_type='search_provider_record')
        self.assertFalse(self.engine.email_evidence_chain(child))


class EmailRegistrationTests(unittest.TestCase):
    setUp=EmailSeedTests.setUp
    def source(self):return EmailDiscoverySources(ADDRESS,self.engine.net,self.engine.providers)

    def test_gravatar_public_json_extracts_three_links(self):
        source=self.source()
        urls=['https://github.com/first','https://keybase.io/second','https://medium.com/@third']
        body={'entry':[{'requestHash':source.sha256,'displayName':'Example Adult','aboutMe':'Public bio',
                        'profileUrl':'https://gravatar.com/example','urls':[{'value':url} for url in urls]}]}
        endpoint='https://en.gravatar.com/'+source.sha256+'.json'
        self.engine.net.put(Response(endpoint,200,json.dumps(body),{},now(),'ok'))
        result=asyncio.run(source.gravatar())
        self.assertEqual(result['state'],'ok')
        self.assertEqual(len(result['rows']),4)
        self.assertEqual([row['profile_url'] for row in result['rows'][1:]],urls)
        self.assertIn('Public bio',result['rows'][0]['quote'])

    def test_gravatar_404_is_no_public_profile_without_account_absence(self):
        source=self.source()
        endpoint='https://en.gravatar.com/'+source.sha256+'.json'
        self.engine.net.put(Response(endpoint,404,'',{},now(),'absent'))
        result=asyncio.run(source.gravatar())
        self.assertEqual(result['state'],'no_match')
        self.assertEqual([row['classification'] for row in result['rows']],['no_gravatar'])
        self.assertNotIn('not_registered',json.dumps(result))

    def test_table_has_all_registry_sites_and_explicit_unavailable_channels(self):
        from unincognito.platform_registry import platforms
        table=registration_table([{'channel':'hibp','state':'verification_required','rows':[]}])
        expected={item.hosts[0].removeprefix('*.').removeprefix('www.') for item in platforms()}
        self.assertTrue(expected<={row['site'] for row in table})
        self.assertTrue(all(row['registration_status']=='unknown' for row in table))
        self.assertTrue(all(row['channels']['reset']=='not_implemented' for row in table))
        self.assertTrue(all(row['channels']['hibp']=='verification_required' for row in table))

    def test_public_email_evidence_is_visible_without_claiming_registration(self):
        row=dict(profile_url='https://github.com/example',source_url='https://github.com/example',
                 source_hash='a'*64,fetched_at=now(),quote='Public email in a commit',
                 evidence_class='public commit')
        channels=[dict(channel='public_commits',state='ok',rows=[row,row]),
                  dict(channel='public_mentions',state='ok',rows=[dict(row),
                       dict(row,source_url='https://api.github.com/search/commits?q=example')])]
        table=registration_table(channels)
        github=next(item for item in table if item['site']=='github.com')
        self.assertEqual(table[0]['site'],'github.com')
        self.assertEqual(github['registration_status'],'unknown')
        self.assertEqual(github['confidence_tier'],'medium')
        self.assertEqual(len(github['evidence']),2)
        self.assertEqual({e['source_family'] for e in github['evidence']},{'github.com'})
        self.assertEqual(github['evidence'][0]['quote'],row['quote'])
        self.assertEqual(github['evidence'][0]['source_hash'],row['source_hash'])

    def test_unfetched_public_proposal_and_outbound_link_do_not_become_site_evidence(self):
        proposal=dict(profile_url='https://github.com/example',quote='Search proposal')
        mention=dict(profile_url='https://example.org/about',source_url='https://example.org/about',
                     source_hash='b'*64,fetched_at=now(),quote='Email and a link to GitHub',
                     extracted_profiles=[dict(profile_url='https://github.com/example',handle='example')])
        table=registration_table([dict(channel='public_mentions',state='ok',rows=[proposal,mention])])
        github=next(item for item in table if item['site']=='github.com')
        self.assertEqual(github['evidence'],[])
        observed=next(item for item in table if item['site']=='example.org')
        self.assertEqual(observed['registration_status'],'unknown')
        self.assertEqual(observed['evidence'][0]['source_url'],mention['source_url'])


class EmailStringSearchTests(unittest.TestCase):
    setUp=EmailSeedTests.setUp

    def test_three_public_pages_have_literal_quotes_hashes_and_extracted_handles(self):
        fixtures=[
            ('https://example.org/one',f'<p>{ADDRESS} — find @alpha.one and <a href="https://github.com/beta-two">code</a></p>',{'alpha.one','beta-two'}),
            ('https://example.org/two',f'<p>Contact {ADDRESS}; u/naïve.name-3 <a href="https://github.com/second">profile</a></p>',{'naïve.name-3','second'}),
            ('https://example.org/three',f'<p>{ADDRESS}; /~delta_code and <a href="https://github.com/epsilon">profile</a></p>',{'delta_code','epsilon'}),
        ]
        for url,body,_ in fixtures:
            self.engine.net.put(Response(url,200,body,{'content-type':'text/html'},now(),'ok'))
        async def search(query):
            response=Response('https://search.example.org/?q='+quote(query,safe=''),200,'{}',{},now(),'ok')
            return response,[{'url':url} for url,_,_ in fixtures] if query=='"'+ADDRESS+'"' else []
        source=EmailDiscoverySources(ADDRESS,self.engine.net,self.engine.providers)
        with patch.object(self.engine.providers,'async_search',side_effect=search):
            result=asyncio.run(source.mentions())
        self.assertEqual(len(result['rows']),3)
        for row,(_,body,expected) in zip(result['rows'],fixtures):
            self.assertIn(ADDRESS,row['quote'])
            self.assertEqual(set(row['extracted_handles']),expected)
            self.assertEqual(row['page_hash'],Response('',200,body,{},now(),'ok').body_hash)
            self.assertEqual(row['type'],'email_in_public_page')
            self.assertEqual(len(row['platform_links']),1)
        self.assertTrue(any(item['state']=='no_results' for item in result['query_coverage']))

    def test_local_part_hit_without_literal_email_is_not_email_evidence(self):
        url='https://example.org/unrelated'
        self.engine.net.put(Response(url,200,'Unrelated @same.name',{},now(),'ok'))
        response=Response('https://search.example.org',200,'{}',{},now(),'ok')
        with patch.object(self.engine.providers,'async_search',AsyncMock(return_value=(response,[{'url':url}]))):
            result=asyncio.run(EmailDiscoverySources(ADDRESS,self.engine.net,self.engine.providers).mentions())
        self.assertEqual(result['rows'],[])
        self.assertEqual(result['proposals'][0]['state'],'no_literal_email')

    def test_no_handle_discovery_does_not_reserve_budget_for_an_empty_queue(self):
        self.engine.net.budget=6
        async def search(query):
            self.engine.net.used+=1
            return Response('https://search.example.org',200,'{}',{},now(),'ok'),[]
        with patch.object(self.engine.providers,'async_search',side_effect=search) as request:
            result=asyncio.run(EmailDiscoverySources(ADDRESS,self.engine.net,self.engine.providers).mentions())
        self.assertEqual(request.call_count,6)
        self.assertTrue(any(row['state']=='budget_exhausted' for row in result['query_coverage']))

    def test_commit_page_reserves_profile_budget_before_pagination_finishes(self):
        self.engine.net.budget=12
        source=EmailDiscoverySources(ADDRESS,self.engine.net,self.engine.providers)
        response=Response('https://api.github.com/search/commits',200,'{}',{},now(),'ok')
        source.observe('public_commits',response,[dict(profile_url='https://github.com/observed',quote='Synthetic commit')])
        async def search(query):
            self.engine.net.used+=1
            return Response('https://search.example.org',200,'{}',{},now(),'ok'),[]
        with patch.object(self.engine.providers,'async_search',side_effect=search) as request:
            result=asyncio.run(source.mentions())
        self.assertEqual(request.call_count,4)
        self.assertTrue(any(row['state']=='deferred_for_expansion' for row in result['query_coverage']))


class EmailWaveQueueTests(unittest.TestCase):
    setUp=EmailSeedTests.setUp

    def record_page(self):
        url='https://example.org/about'
        body=f'{ADDRESS} @alpha.one @beta-two @naïve_name'
        response=Response(url,200,body,{},now(),'ok')
        self.engine.net.put(response)
        records=extract_email_handles(body,url)
        row=dict(page_url=url,quote=body,interpretation='Public page co-occurrence',
                 extracted_profiles=records,extracted_handles=[item['handle'] for item in records],
                 type='email_in_public_page',source_hash=response.body_hash,fetched_at=response.fetched_at)
        self.engine.record_email_public_page(row,response,self.engine.root,1)

    def test_three_handles_use_existing_wave_scheduler_and_persist_before_probing(self):
        self.record_page()
        queued=self.engine.result()['email_wave2_queue']
        self.assertEqual({item['handle'] for item in queued},{'alpha.one','beta-two','naïve_name'})
        self.assertEqual(len(self.engine.wave_probe_queue),3)
        called=[]
        async def probe(node,probes_only=False):
            called.append((node.handle,probes_only))
            self.engine.handles.add(node.handle)
        with patch.object(self.engine,'async_probe_handle',side_effect=probe):
            asyncio.run(self.engine.async_handle_waves())
        self.assertEqual({handle for handle,_ in called},{'alpha.one','beta-two','naïve_name'})
        self.assertTrue(all(mode for _,mode in called))
        self.assertEqual(len(self.engine.result()['email_wave2_queue']),3)

    def test_exhausted_budget_retains_all_email_queue_entries(self):
        self.record_page()
        self.engine.net.used=self.engine.net.budget
        with patch.object(self.engine,'async_probe_handle',AsyncMock()) as probe:
            asyncio.run(self.engine.async_handle_waves())
        probe.assert_not_awaited()
        result=self.engine.result()
        self.assertEqual(len(result['email_wave2_queue']),3)
        self.assertTrue(result['wave_stop_reason'])

    def test_source_handle_is_probed_before_deeper_profile_reads(self):
        root_url='https://dev.to/alpha'
        child_url='https://medium.com/@zzchild'
        body=f'Contact {ADDRESS} <a href="{child_url}">Published profile link</a>'
        response=Response(root_url,200,body,{},now(),'ok')
        self.engine.pages[root_url]=Page(root_url,response,text=body,links=[(child_url,'Published profile link',False)])
        self.engine.add(root_url,self.engine.root,'email',response,'Contact '+ADDRESS,0,
            connection={'email_seed_sha256':self.engine.email_privacy.sha256},observation_type='email_in_public_page')
        probed=[]
        async def probe(node,probes_only=False):
            probed.append(node.handle)
            self.engine.handles.add(node.handle)
        async def fetch(url):
            self.assertIn('alpha',probed,'Deeper profile read consumed budget before source-handle probes')
            return Page(url,Response(url,200,'Thane public profile',{},now(),'ok'),text='Thane public profile')
        with patch.object(self.engine,'async_probe_handle',side_effect=probe),patch.object(self.engine.providers,'async_profile',side_effect=fetch):
            asyncio.run(self.engine.async_public_identifier_expansion())
        self.assertEqual(probed[0],'alpha')

    def test_exact_email_on_fetched_profile_is_a_chain_without_same_handle_inference(self):
        url='https://dev.to/different_handle'
        response=Response(url,200,'Contact '+ADDRESS,{},now(),'ok')
        node=self.engine.add(url,self.engine.root,'handle',response,'different_handle',1)
        page=Page(url,response,text='Contact '+ADDRESS,emails=[ADDRESS])
        self.assertTrue(asyncio.run(self.engine.async_context_gate(node,page)))
        self.assertEqual(node.namesake_status,'email_evidence_chain')

    def test_observed_email_handles_precede_unlinked_search_variants(self):
        self.record_page()
        url='https://dev.to/aaa_variant'
        response=Response(url,200,'Thane public profile',{},now(),'ok')
        self.engine.add(url,self.engine.root,'seed',response,'Search result',1)
        self.engine.pages[url]=Page(url,response,text='Thane public profile')
        called=[]
        async def probe(node,probes_only=False):
            called.append(node.handle)
            self.engine.handles.add(node.handle)
        with patch.object(self.engine,'async_probe_handle',side_effect=probe):
            asyncio.run(self.engine.async_handle_waves())
        self.assertNotEqual(called[0],'aaa_variant')
        self.assertEqual(set(called[:3]),{'alpha.one','beta-two','naïve_name'})

    def test_profile_published_numeric_identifiers_are_not_fanned_out_as_handles(self):
        response=Response('https://example.org/about',200,'Published Discord account',{},now(),'ok')
        self.engine.queue_email_handle('123456789012345678',self.engine.root,response,'Published Discord account',
            'published cross-link',profile_url='https://discord.com/users/123456789012345678')
        self.assertEqual(self.engine.result()['email_wave2_queue'],[])
        self.assertEqual(self.engine.platform_probes[-1]['state'],'skipped-by-kind')


class EmailOutputTests(unittest.TestCase):
    setUp=EmailSeedTests.setUp

    def test_exported_tables_and_evidence_are_redacted_and_nonaccounts_do_not_score(self):
        from unincognito.email_discovery import write_email_artifacts
        from unincognito.evaluation import metrics
        EmailWaveQueueTests.record_page(self)
        result=self.engine.result()
        paths=write_email_artifacts(result,self.root/'export')
        self.assertEqual(len(paths),2)
        for filename in paths:
            content=Path(filename).read_text(encoding='utf-8')
            self.assertNotIn(ADDRESS,content)
            self.assertNotIn(quote(ADDRESS,safe=''),content)
        evidence=json.loads(Path(paths[1]).read_text(encoding='utf-8'))
        self.assertTrue(evidence['evidence'][0]['quote_redacted'])
        self.assertIn(self.engine.email_privacy.sha256,evidence['evidence'][0]['quote'])
        self.assertEqual(len(evidence['email_wave2_queue']),3)
        result['state']='insufficient-evidence'
        measurement=metrics([result],{'subjects':{'email-case':{'accounts':[]}}})
        self.assertEqual(measurement['candidate_total'],0)

    def test_profile_and_handle_evidence_report_handles_unscored_nodes(self):
        from unincognito.proof_report import write_proof
        EmailWaveQueueTests.record_page(self)
        output=self.root/'proof.md'
        write_proof(self.engine.result(),output)
        self.assertIn('identity score not applied',output.read_text(encoding='utf-8'))

    def test_breach_observation_with_blocked_public_search_is_partial_not_engine_error(self):
        self.engine.email_channels=[dict(channel='hibp',state='ok',rows=[dict(
            site='example.org',classification='historical_breach_exposure',quote='Synthetic breach',source_url='https://haveibeenpwned.com/PwnedWebsites#Synthetic')])]
        self.engine.net.log(Response('https://example.org/blocked',403,'',{},now(),'blocked'))
        result=self.engine.result(final=True)
        self.assertEqual(result['state'],'partial')
        self.assertEqual(len(result['graph']['nodes']),1)
        self.assertEqual(result['events'][0]['status'],403)

    def test_saved_public_response_preview_redacts_seed_but_checks_original_hash(self):
        from unincognito.server import receipt_view
        response=Response('https://example.org/about',200,'Contact '+ADDRESS,{},now(),'ok')
        self.engine.net.put(response)
        self.engine.net.log(response)
        view=receipt_view(self.store,self.engine.net.cache,self.engine.result(),response.body_hash)
        self.assertTrue(view['redacted'])
        self.assertEqual(view['integrity'],'verified')
        self.assertNotIn(ADDRESS,view['body'])

    def test_hibp_saved_response_cannot_bypass_mailbox_verification(self):
        from unincognito.server import receipt_view
        response=Response('https://haveibeenpwned.com/api/v3/breachedaccount/'+quote(ADDRESS,safe=''),
                          200,'{"breaches":[]}',{},now(),'ok',projection_type='hibp-account-breaches')
        self.engine.net.put(response)
        self.engine.net.log(response)
        with self.assertRaises(PermissionError):
            receipt_view(self.store,self.engine.net.cache,self.engine.result(),response.body_hash)

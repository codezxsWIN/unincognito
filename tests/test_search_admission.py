"""Admission checks reject provider noise while retaining independently sourced aliases."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import asyncio

from unincognito.account_review import account_view
from unincognito.email_search import search_queries
from unincognito.engine import Engine
from unincognito.model import graph_dict, now
from unincognito.net import Response
from unincognito.search_admission import result_admissions
from unincognito.store import Store
from unincognito.wave2_search import discovered_candidates
from unincognito.email_search import search_profile_lead


SUBJECT = dict(name='Example Adult', context=dict(city='Test Town', college='Example College',
                                                employer='Example AI', occupation='student'))
ROOT = dict(url='https://github.com/seed_alias', kind='public_profile')


def test_blocked_named_profile_index_is_visible_as_a_search_lead_without_expansion():
    url='https://linkedin.com/in/example-adult-123'
    search=Response('https://api.tavily.com/search',200,'{"results":[]}',{},now(),'ok')
    destination=dict(type='public_page_fetch_result',http_status=0,state='blocked',reason='robots.txt disallows this URL',fetched_at=now())
    hit=dict(title='Example Adult - Student at Example College',description='Example Adult studies at Example College',url=url)
    row=search_profile_lead(hit,url,search,destination,SUBJECT,'name')
    assert row['quote_basis']=='search_index_title_and_snippet'
    assert row['source_hash']==search.body_hash
    assert row['destination']['state']=='blocked'
    graph=graph_dict({},public_seed=ROOT,public_evidence=[row])
    node=next(n for n in graph['nodes'] if n['url']==url)
    assert node['kind']=='search_lead'
    assert node['score'] is None
    run=dict(subject_id='s',graph=graph,email_discovery_evidence=[row])
    assert url not in account_view(run)['not_admitted_urls']
    assert discovered_candidates([row])==[]


def test_blocked_unrelated_profile_or_definitive_absence_never_becomes_a_search_lead():
    url='https://github.com/unrelated-author'
    search=Response('https://api.tavily.com/search',200,'{}',{},now(),'ok')
    dest=dict(type='public_page_fetch_result',http_status=403,state='blocked')
    assert search_profile_lead(dict(title='Different Person',description='Comment by Example Adult'),url,search,dest,SUBJECT,'name') is None
    assert search_profile_lead(dict(title='Example Adult'),url,search,dict(dest,http_status=404,state='absent'),SUBJECT,'name') is None


def test_named_handle_in_index_body_can_identify_profile_even_if_title_is_a_followers_count():
    url='https://medium.com/@exampleadult06'
    search=Response('https://api.tavily.com/search',200,'{}',{},now(),'ok')
    dest=dict(type='public_page_fetch_result',http_status=403,state='blocked')
    row=search_profile_lead(dict(title='2 followers - Medium',description='Example Adult. Followers.'),url,search,dest,SUBJECT,'name')
    assert row is not None and row['confidence']=='low'


def async_test(function):
    def run():
        return asyncio.run(function())
    run.__name__ = function.__name__
    return run


def html_profile(name, bio, *, extra=''):
    person = dict(type='Person', name=name, description=bio)
    person['@type'] = person.pop('type')
    return '<script type="application/ld+json">'+json.dumps(person)+'</script>'+extra


def providers(url, body, *, hits=None):
    response = Response(url, 200, body, {'content-type':'text/html'}, now(), 'ok')
    return SimpleNamespace(net=SimpleNamespace(async_get=AsyncMock(return_value=response),
        exhaustion_reason=Mock(return_value='')), async_search=AsyncMock(return_value=(
            Response('https://api.tavily.com/search',200,'{}',{},now(),'ok'),
            hits if hits is not None else [dict(url=url,score=.99)])))


def test_failed_fetch_check_overrides_old_aggregate_returned_urls_in_graph_and_review():
    url='https://github.com/unrelated-person'
    rows=[dict(type='email_search_results',query='"seed_alias" site:github.com',
        returned_urls=[url],source_url='https://api.tavily.com/search',page_hash='a'*64),
        dict(type='public_page_no_handle_match',page_url=url,source_url=url,
        http_status=200,state='no_match',quote='',reason='Fetched page does not contain the searched handle',page_hash='b'*64)]
    graph=graph_dict({},public_seed=ROOT,public_evidence=rows)
    assert url not in [node['url'] for node in graph['nodes']]
    assert len(graph['evidence'])==2  # raw provider and failed fetch remain auditable
    old=dict(subject_id='s',consent_sha256='digest',graph=dict(nodes=[dict(url=url,kind='public_profile')],edges=[]),
             email_discovery_evidence=rows)
    before=json.dumps(old,sort_keys=True)
    view=account_view(old)
    assert url in view['not_admitted_urls']
    assert view['withheld_search_results'][0]['status']=='rejected'
    assert 'does not contain' in view['withheld_search_results'][0]['reason']
    assert json.dumps(old,sort_keys=True)==before


@async_test
async def test_cross_site_result_is_logged_without_fetching_or_adding_an_account():
    url='https://x.com/seed_alias'
    provider=providers(url,'<p>seed_alias</p>')
    rows=await search_queries(['"seed_alias" site:github.com'],provider,required_text='seed_alias',subject=SUBJECT)
    provider.net.async_get.assert_not_awaited()
    assert any(row.get('classification')=='outside_query_site' for row in rows)
    assert rows[0]['all_result_urls']==[url]
    assert rows[0]['returned_urls']==[]
    assert [node['url'] for node in graph_dict({},public_seed=ROOT,public_evidence=rows)['nodes']]==[ROOT['url']]


@async_test
async def test_other_person_mentioning_seed_in_comments_is_not_an_account_candidate():
    url='https://github.com/unrelated-person'
    provider=providers(url,html_profile('Other Person','Student',extra='<p>Comment by @seed_alias</p>'))
    rows=await search_queries(['"seed_alias" site:github.com'],provider,required_text='seed_alias',subject=SUBJECT)
    rejected=next(row for row in rows if row['type']=='public_page_rejected_profile')
    assert rejected['admission']['basis']=='unrelated_profile'
    assert rejected['namesake_check']['fields_values']['name']=='Other Person'
    assert rows[0]['returned_urls']==[]
    assert discovered_candidates(rows)==[]
    assert url not in [node['url'] for node in graph_dict({},public_seed=ROOT,public_evidence=rows)['nodes']]


@async_test
async def test_generic_student_or_ai_token_does_not_qualify_a_different_handle():
    url='https://github.com/different-alias'
    provider=providers(url,html_profile('Example Adult','Student interested in AI'))
    rows=await search_queries(['"seed_alias" site:github.com'],provider,required_text='seed_alias',subject=SUBJECT)
    row=next(row for row in rows if row['type']=='public_profile_possible_namesake')
    assert row['admission']['status']=='needs_context'
    assert row['admission']['specific_context_matches']==[]
    assert row['namesake_status']=='possible_namesake'
    assert discovered_candidates(rows)==[]


@async_test
async def test_matching_name_and_whole_college_qualify_alias_without_seed_string():
    url='https://github.com/different-alias'
    provider=providers(url,html_profile('Example Adult','Student at Example College'))
    rows=await search_queries(['"seed_alias" site:github.com'],provider,required_text='seed_alias',subject=SUBJECT)
    row=next(row for row in rows if row['type']=='public_page')
    assert row['admission']['basis']=='name_and_specific_context'
    assert rows[0]['returned_urls']==[url]
    assert url in [node['url'] for node in graph_dict({},public_seed=ROOT,public_evidence=rows)['nodes']]


@async_test
async def test_exact_handle_is_a_lead_without_claiming_ownership():
    url='https://github.com/seed_alias'
    provider=providers(url,html_profile('No public name',''))
    rows=await search_queries(['"seed_alias" site:github.com'],provider,required_text='seed_alias',subject=SUBJECT)
    row=next(row for row in rows if row['type']=='public_page')
    assert row['admission']['basis']=='exact_profile_handle'
    assert row['admission']['ownership']=='unverified'
    assert row['namesake_status']=='possible_namesake'


def test_structured_github_alias_can_qualify_via_shared_authored_link():
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);store=Store(root/'db')
        store.confirm('s','Example Adult',SUBJECT['context'],True,True)
        engine=Engine(store,'s',root/'cache','offline')
        url='https://github.com/different-alias'
        common='https://www.linkedin.com/in/specific-owner/'
        body=json.dumps(dict(login='different-alias',type='User',name='Alias',bio='Writing code',blog=common))
        engine.net.put(Response('https://api.github.com/users/different-alias',200,body,
            {'content-type':'application/json'},now(),'ok'))
        engine.providers.async_search=AsyncMock(return_value=(Response('https://api.tavily.com/search',200,'{}',{},now(),'ok'),[dict(url=url)]))
        source=dict(url=common,self_claim=True,source_url='https://api.github.com/users/seed_alias',
                    source_hash='a'*64,quote='{"blog":"'+common+'"}')
        import asyncio
        rows=asyncio.run(search_queries(['"seed_alias" site:github.com'],engine.providers,
            required_text='seed_alias',subject=SUBJECT,known_links=[source]))
        row=next(row for row in rows if row['type']=='public_page')
        assert row['admission']['basis']=='shared_published_profile_link'
        assert row['admission']['shared_links']==[source]
        assert row['source_url']=='https://api.github.com/users/different-alias'
        assert row['admission']['ownership']=='unverified'
        assert rows[0]['returned_urls']==[url]


def test_bare_search_results_and_blocked_fetches_never_create_profile_nodes():
    url='https://github.com/unreadable'
    rows=[dict(type='email_search_results',query='"seed_alias" site:github.com',returned_urls=[url]),
          dict(type='public_page_fetch_result',page_url=url,http_status=403,state='blocked')]
    assert result_admissions(rows)[url]['status']=='unverified'
    assert url not in [node['url'] for node in graph_dict({},public_seed=ROOT,public_evidence=rows)['nodes']]


def test_published_direct_link_is_not_erased_when_separate_search_fetch_is_blocked():
    url='https://github.com/unreadable'
    rows=[dict(type='email_search_results',returned_urls=[url]),
          dict(type='public_page_fetch_result',page_url=url,http_status=403,state='blocked')]
    run=dict(graph=dict(nodes=[dict(url=url,kind='public_profile')],edges=[dict(parent=ROOT['url'],target=url,
        type='profile_publishes_url',source_hash='a'*64)]),email_discovery_evidence=rows)
    assert url not in account_view(run)['not_admitted_urls']


def test_real_github_social_adapter_supplies_two_quoted_link_sources_for_alias_admission():
    from unincognito.public_expansion import _page_rows
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);store=Store(root/'db')
        seed='https://github.com/seed-alias'
        store.confirm('s','Example Adult',SUBJECT['context'],True,True,seed_profiles=[seed])
        engine=Engine(store,'s',root/'cache','offline')
        common='https://www.linkedin.com/in/specific-owner/'
        def put(url, data, status=200):
            engine.net.put(Response(url,status,json.dumps(data),{'content-type':'application/json'},
                                    now(),'ok' if status==200 else 'absent'))
        for handle in ('seed-alias','different-alias'):
            put('https://api.github.com/users/'+handle,dict(login=handle,type='User',name='Alias',bio='Writing code',blog=''))
            put('https://api.github.com/users/'+handle+'/social_accounts',[dict(provider='linkedin',url=common)])
            put('https://api.github.com/repos/'+handle+'/'+handle+'/readme',{},404)
        async def check():
            pages=[await engine.providers.async_profile(seed),*await engine.providers.async_profile_content('seed-alias')]
            source_rows=[]
            for page in pages:
                observations,_=_page_rows(page,seed)
                observations[0].setdefault('extracted_profiles',[]).append(dict(handle='seed-alias',platform='GitHub'))
                source_rows.extend(observations)
            known=next(item['known_links'] for item in discovered_candidates(source_rows) if item['handle']=='seed-alias')
            engine.providers.async_search=AsyncMock(return_value=(Response('https://api.tavily.com/search',200,'{}',{},now(),'ok'),
                [dict(url='https://github.com/different-alias')]))
            rows=await search_queries(['"seed-alias" site:github.com'],engine.providers,
                required_text='seed-alias',subject=SUBJECT,known_links=known)
            return next(row for row in rows if row['type']=='public_page')
        row=asyncio.run(check())
        assert row['admission']['basis']=='shared_published_profile_link'
        seed_claim=row['admission']['shared_links'][0]
        alias_claim=row['admission']['matching_profile_declarations'][0]
        assert seed_claim['source_url'].endswith('/users/seed-alias/social_accounts')
        assert alias_claim['source_url'].endswith('/users/different-alias/social_accounts')
        assert all(item['source_hash'] and item['fetched_at'] and common in item['quote'] for item in (seed_claim,alias_claim))
        assert any(item['handle']=='different-alias' for item in discovered_candidates([row]))


@async_test
async def test_search_pipeline_keeps_named_index_hit_when_real_fetch_path_is_blocked():
    url='https://linkedin.com/in/example-adult-123'
    source=providers(url,'',hits=[dict(url=url,title='Example Adult - Example College',
        description='Student at Example College',score=.9)])
    source.net.async_get=AsyncMock(side_effect=[
        Response(url,403,'denied',{},now(),'blocked'),
        Response('https://web.archive.org/web/2024/'+url,404,'',{},now(),'absent')])
    rows=await search_queries(['"Example Adult"'],source,subject=SUBJECT,required_text=SUBJECT['name'],intent='name')
    lead=next(row for row in rows if row['type']=='public_profile_search_lead')
    assert lead['destination']['http_status']==403
    assert lead['source_url']=='https://api.tavily.com/search'
    assert len(rows[0]['search_hits'])==1
    graph=graph_dict({},public_seed=ROOT,public_evidence=rows)
    assert next(node for node in graph['nodes'] if node['url']==url)['kind']=='search_lead'

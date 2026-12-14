"""Public-account review and expansion, using real adapters over offline receipts."""
import base64
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from unittest.mock import AsyncMock, patch

import pytest

from unincognito.account_review import account_view, disconnected_urls
from unincognito.engine import Engine
from unincognito.expansion import validate_expansion
from unincognito.model import digest, now
from unincognito.net import Response
from unincognito.public_expansion import contact_selection, public_contacts
from unincognito.store import Store


def prepare(directory):
    root = Path(directory)
    store = Store(root / 'db')
    store.confirm('adult', 'Example Adult', {'occupation': 'Student'}, True, True,
                  seed_profiles=['https://github.com/original-seed'], self_owned=True)
    subject = store.subject('adult')
    seed, selected, wrong = 'https://github.com/original-seed', 'https://github.com/approved-alias', 'https://github.com/wrong-person'
    result = dict(run_id='original', subject_id='adult', subject_name=subject['name'],
        subject_context=subject['context'], consent_sha256=subject['consent_sha256'],
        mode='offline', state='complete', public_web_mode=True, requests=8,
        graph=dict(seed_url=seed, evidence=[], nodes=[
            dict(url=seed, kind='public_profile', provided_seed=True, hop=0, evidence=[]),
            dict(url=selected, kind='public_page', score=.2, hop=1, evidence=[]),
            dict(url=wrong, kind='public_profile', hop=1, evidence=[]),
        ], edges=[dict(id='a', parent=seed, target=selected, type='search_returned_candidate'),
                  dict(id='b', parent=seed, target=wrong, type='search_returned_candidate')]))
    store.save_run('original', 'adult', result)
    return root, store, result, seed, selected, wrong


def put(engine, url, body, status=200, content_type='application/json'):
    if not isinstance(body, str):
        body = json.dumps(body)
    engine.net.put(Response(url, status, body, {'content-type': content_type}, now(),
                            'ok' if status == 200 else 'absent'))


def test_review_reload_undo_and_scores_are_independent():
    with tempfile.TemporaryDirectory() as folder:
        _, store, original, _, selected, wrong = prepare(folder)
        approved = store.review_account('original', selected, 'confirmed')
        rejected = store.review_account('original', wrong, 'rejected')
        assert rejected['graph'] == original['graph']
        assert rejected['requests'] == original['requests']
        assert disconnected_urls(store.run('original')) == {wrong}
        assert approved['operator_confirmations'][0]['adds_machine_evidence'] is False
        assert disconnected_urls(store.review_account('original', wrong, 'withdrawn')) == set()
        with pytest.raises(ValueError):
            store.review_account('original', 'https://github.com/not-in-graph', 'confirmed')


def test_reject_breaks_dependent_branch_but_preserves_alternative_path():
    with tempfile.TemporaryDirectory() as folder:
        _, store, original, seed, selected, wrong = prepare(folder)
        child = 'https://example.org/dependent'
        original['graph']['nodes'].append(dict(url=child, kind='public_page'))
        original['graph']['edges'].append(dict(id='c', parent=wrong, target=child))
        store.save_run('original', 'adult', original)
        rejected = store.review_account('original', wrong, 'rejected')
        assert disconnected_urls(rejected) == {wrong, child}
        rejected['graph']['edges'].append(dict(id='d', parent=seed, target=child))
        assert disconnected_urls(rejected) == {wrong}
        rejected['graph']['edges'].pop()
        store.save_run('original', 'adult', rejected)
        approved_child = store.review_account('original', child, 'confirmed')
        assert child not in disconnected_urls(approved_child)


def test_public_expansion_requires_review_and_rejects_changed_consent():
    with tempfile.TemporaryDirectory() as folder:
        root, store, previous, _, selected, _ = prepare(folder)
        with pytest.raises(PermissionError, match='Approve'):
            Engine(store, 'adult', root/'cache', 'offline', expansion_from=previous,
                   expansion_seed=selected, expansion_confirmed=True)
        approved = store.review_account('original', selected, 'confirmed')
        rejected = store.review_account('original', selected, 'rejected')
        with pytest.raises(ValueError, match='rejected'):
            validate_expansion(rejected, store.subject('adult'), 'offline', selected, True)
        changed = dict(approved, consent_sha256='0'*64)
        with pytest.raises(PermissionError, match='Consent'):
            validate_expansion(changed, store.subject('adult'), 'offline', selected, True)


def test_public_alias_expansion_uses_real_github_parser_and_retains_original_graph():
    with tempfile.TemporaryDirectory() as folder:
        root, store, original, seed, selected, wrong = prepare(folder)
        approved = store.review_account('original', selected, 'confirmed')
        approved = store.review_account('original', wrong, 'rejected')
        snapshots = []
        engine = Engine(store, 'adult', root/'cache', 'offline', expansion_from=approved,
            expansion_seed=selected, expansion_confirmed=True, expansion_id='expand-alias',
            progress=lambda value: snapshots.append(deepcopy(value)))
        put(engine, 'https://api.github.com/users/approved-alias', dict(login='approved-alias',
            type='User', name='Example Adult', bio='Student', blog='https://example.org/about',
            email='public@example.org'))
        put(engine, 'https://api.github.com/users/approved-alias/social_accounts',
            [dict(provider='github', url=wrong)])
        text = 'My blog: https://medium.com/@another-alias\n'
        put(engine, 'https://api.github.com/repos/approved-alias/approved-alias/readme',
            dict(encoding='base64', content=base64.b64encode(text.encode()).decode()))
        put(engine, 'https://api.github.com/users/approved-alias/repos?type=owner&sort=updated&direction=desc&per_page=30', [])
        put(engine, 'https://example.org/about', '<main><p>Phone: +1 202 555 0147</p>'
            '<a href="mailto:public@example.org">Email me</a>'
            '<a href="https://dev.to/another-alias">My writing</a></main>', content_type='text/html')
        with patch('httpx.AsyncClient.send', side_effect=AssertionError('offline test attempted network')):
            result = engine.run()
        observed = {event['url'] for event in result['events']}
        assert 'https://api.github.com/users/approved-alias' in observed
        assert not any('/original-seed' in url or '/wrong-person' in url for url in observed)
        assert result['graph']['seed_url'] == seed
        assert all(edge in result['graph']['edges'] for edge in original['graph']['edges'])
        assert result['operator_confirmations'] == approved['operator_confirmations']
        assert any(edge['parent'] == selected and edge['target'] == 'https://medium.com/@another-alias'
                   and text.strip() == edge['quote'] for edge in result['graph']['edges'])
        assert {row['contact_type'] for row in result['public_contacts']} == {'email', 'phone'}
        assert all(row['quote'] and row['source_hash'] and row['ownership'] == 'unverified'
                   for row in result['public_contacts'])
        assert result['expansion']['seed_url'] == selected
        assert result['expansion_history'][-1]['id'] == 'expand-alias'
        assert any(node['url'] == wrong for node in result['graph']['nodes'])  # audit retained
        assert wrong in disconnected_urls(result)
        assert len(snapshots) >= 2


def test_published_contacts_ignore_numbers_without_contact_signal():
    rows = public_contacts('ID: 123456789\nReach me at public@example.org\nPhone: +1 202 555 0147',
        [('tel:+12025550147', '<a href="tel:+12025550147">Call</a>')],
        source_url='https://example.org/about', source_hash=digest(b'body'),
        fetched_at=now(), account_url='https://example.org/me')
    assert {row['contact_type'] for row in rows} == {'email', 'phone'}
    assert not any(row['value'] == '123456789' for row in rows)
    assert all(row['quote'] and row['source_hash'] for row in rows)


def test_contact_query_can_only_select_persisted_contact_on_approved_source():
    with tempfile.TemporaryDirectory() as folder:
        _, store, previous, _, selected, _ = prepare(folder)
        rows = public_contacts('public@example.org', [], source_url=selected,
            source_hash=digest(b'profile'), fetched_at=now(), account_url=selected)
        previous['public_contacts'] = rows
        with pytest.raises(PermissionError):
            contact_selection(previous, selected, rows[0]['id'])
        store.save_run('original', 'adult', previous)
        approved = store.review_account('original', selected, 'confirmed')
        assert contact_selection(approved, selected, rows[0]['id']) == rows[0]
        with pytest.raises(ValueError):
            contact_selection(approved, selected, 'invented-contact')


def test_review_preserves_exact_recorded_url_for_www_and_trailing_slash():
    with tempfile.TemporaryDirectory() as folder:
        _, store, previous, _, _, _ = prepare(folder)
        url = 'https://www.linkedin.com/in/example-alias/'
        previous['graph']['nodes'].append(dict(url=url, kind='public_profile'))
        store.save_run('original', 'adult', previous)
        reviewed = store.review_account('original', url, 'rejected')
        assert reviewed['operator_confirmations'][-1]['account_url'] == url
        assert url in disconnected_urls(reviewed)


def test_profile_tabs_fold_into_one_account_and_utility_pages_are_resources():
    with tempfile.TemporaryDirectory() as folder:
        _, store, previous, seed, selected, _ = prepare(folder)
        tab = selected + '?tab=repositories'
        seed_alias = 'https://github.com/ORIGINAL-SEED?tab=stars'
        login = 'https://github.com/login?return_to=/original-seed'
        previous['graph']['nodes'].extend([dict(url=tab, kind='public_profile'),
            dict(url=seed_alias, kind='public_profile'), dict(url=login, kind='public_page')])
        view = account_view(previous)
        assert view['aliases'][tab] == selected
        assert view['aliases'][seed_alias] == seed
        assert login in view['resource_urls']
        store.save_run('original', 'adult', previous)
        reviewed = store.review_account('original', tab, 'rejected')
        assert {selected, tab}.issubset(disconnected_urls(reviewed))
        reviewed = store.review_account('original', selected, 'confirmed')
        assert selected not in disconnected_urls(reviewed)
        assert tab not in disconnected_urls(reviewed)


def test_github_seed_reads_structured_profile_not_global_html_navigation():
    with tempfile.TemporaryDirectory() as folder:
        root, store, _, seed, _, _ = prepare(folder)
        engine = Engine(store, 'adult', root/'cache', 'offline', disabled=('handle',))
        put(engine, seed, '<nav><a href="https://github.com/random-navigation-user">Random</a></nav>', content_type='text/html')
        put(engine, 'https://api.github.com/users/original-seed', dict(login='original-seed',
            type='User', name='Example Adult', bio='Student', blog='https://example.org/about'))
        put(engine, 'https://api.github.com/users/original-seed/social_accounts', [])
        put(engine, 'https://api.github.com/repos/original-seed/original-seed/readme', {}, status=404)
        with patch('httpx.AsyncClient.send', side_effect=AssertionError('offline attempted network')):
            result = engine.run()
        assert not any(node.get('handle') == 'random-navigation-user' for node in result['graph']['nodes'])
        assert seed not in {event['url'] for event in result['events']}
        assert any(edge['target'] == 'https://example.org/about' for edge in result['graph']['edges'])


def test_selected_public_contact_search_fetches_literal_mentions_without_claiming_identity():
    with tempfile.TemporaryDirectory() as folder:
        root, store, previous, _, selected, _ = prepare(folder)
        contacts = public_contacts('public@example.org', [], source_url=selected,
            source_hash=digest(b'profile'), fetched_at=now(), account_url=selected)
        previous['public_contacts'] = contacts
        store.save_run('original', 'adult', previous)
        approved = store.review_account('original', selected, 'confirmed')
        engine = Engine(store, 'adult', root/'cache', 'offline', expansion_from=approved,
            expansion_seed=selected, expansion_confirmed=True, expansion_contact=contacts[0]['id'])
        url = 'https://example.org/public-mention'
        put(engine, url, '<main><p>public@example.org was mentioned near @neighbor.</p>'
            '<a href="https://github.com/neighbor">A public link</a></main>', content_type='text/html')
        response = Response('https://api.tavily.com/search', 200, '{"results":[]}', {}, now(), 'ok')
        search = AsyncMock(return_value=(response, [dict(url=url, title='Public mention')]))
        with patch.object(engine.providers, 'async_search', search), patch('httpx.AsyncClient.send',
                side_effect=AssertionError('offline attempted network')):
            result = engine.run()
        search.assert_awaited_once_with('"public@example.org"')
        observation = next(row for row in result['email_discovery_evidence'] if row['type']=='public_page')
        assert 'public@example.org' in observation['quote']
        assert observation['contact_evidence_id'] == contacts[0]['id']
        assert observation['page_hash'] and observation['source_url'] == url
        assert any(row['handle']=='neighbor' for row in result['discovered_identities'])
        assert not any(item['account_url']=='https://github.com/neighbor' for item in result['operator_confirmations'])

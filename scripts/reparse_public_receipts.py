"""Rebuild a public run from its original receipts, with zero network requests."""
import argparse
import asyncio
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unincognito.configuration import load_local_env
from unincognito.coverage import coverage_matrix, coverage_summary
from unincognito.email_search import fetch_page_evidence
from unincognito.engine import Engine
from unincognito.model import graph_dict, now
from unincognito.public_discovery import published_declarations
from unincognito.search_admission import result_admissions, url_key
from unincognito.store import Store
from unincognito.wave2_search import discovered_candidates


async def reparse(store, path):
    archive = path.with_name('original-collection.json')
    if not archive.exists():
        archive.write_bytes(path.read_bytes())
    raw = archive.read_bytes()
    original = json.loads(raw)
    engine = Engine(store, original['subject_id'], path.parent/'receipts', 'offline',
                    use_prior_hints=False, search_provider=original['search_provider'])
    known = published_declarations(original['email_discovery_evidence'])
    rows = []
    async with engine.net:
        for old in original['email_discovery_evidence']:
            row = deepcopy(old)
            if row['type'] == 'public_page' and not row.get('provided_seed'):
                row = await fetch_page_evidence(old['page_url'], engine.providers, subject=engine.subject,
                    required_text=old.get('parent_handle') or engine.subject['name'],
                    intent='handle' if old.get('parent_handle') else 'name', known_links=known)
                if row['page_hash'] != old['page_hash']:
                    raise RuntimeError('Reparse receipt hash differs for ' + old['page_url'])
                row.update({key:old[key] for key in ('query','wave','parent_handle','discovery_path','parent_url') if key in old})
            rows.append(row)
    allowed = {c['handle'] for c in discovered_candidates([r for r in rows if not r.get('wave')])}
    for wave in (2,3):
        for row in rows:
            if row.get('wave') == wave and row.get('parent_handle') not in allowed:
                row.update(original_type=row['type'], type='source_withheld_after_reparse',
                    reason='Source was unrelated page content or archive navigation; raw observation retained')
        allowed.update(c['handle'] for c in discovered_candidates([r for r in rows if r.get('wave') == wave]))
    admissions = result_admissions(rows)
    for row in rows:
        if row['type'].endswith('_search_results'):
            row['returned_urls'] = [url for url in row.get('returned_urls', [])
                                    if admissions.get(url_key(url), {}).get('status') == 'admitted']
    seed = next(node for node in original['graph']['nodes'] if node.get('provided_seed'))
    seed = {key:seed[key] for key in ('url','kind','identifier','email_sha256','label') if key in seed}
    seed['label'] = engine.subject['name']
    result = deepcopy(original)
    result.update(graph=graph_dict({}, public_seed=seed, public_evidence=rows), email_discovery_evidence=rows)
    result['evidence'] = result['graph']['evidence']
    identities = {}
    for row in rows:
        if row['type'] == 'source_withheld_after_reparse':
            continue
        for item in row.get('extracted_profiles', []):
            identities[(item['handle'], row.get('source_url',''), item.get('platform'))] = dict(
                handle=item['handle'],source_url=row.get('source_url',''),evidence_quote=row.get('quote',''),
                platform_if_known=item.get('platform'))
    result['discovered_identities'] = list(identities.values())
    result['coverage_matrix'] = coverage_matrix(rows,result['events'])
    result['coverage_summary'] = coverage_summary(result['coverage_matrix'],result['requests'])
    result['parser_replay'] = dict(reparsed_at=now(),network_requests_during_reparse=engine.net.used,
        collection_engine_source_sha256=original['engine_source_sha256'],parser_engine_source_sha256=engine.code_hash,
        original_collection_sha256=hashlib.sha256(raw).hexdigest(),original_collection_path=str(archive))
    if engine.net.used:
        raise RuntimeError('Offline reparse unexpectedly consumed network requests')
    store.save_run(result['run_id'],result['subject_id'],result)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(run_id=result['run_id'],state=result['state'],requests=result['requests'],
        reparse_requests=engine.net.used,nodes=len(result['graph']['nodes']),edges=len(result['graph']['edges']),
        profiles=[n['url'] for n in result['graph']['nodes'] if n['kind']=='public_profile']),indent=2))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--data',required=True)
    args=parser.parse_args()
    load_local_env()
    asyncio.run(reparse(Store(args.data),args.run))

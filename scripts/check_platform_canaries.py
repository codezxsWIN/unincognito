"""Read-only adapter checks. Never graph, chain or retain canary profiles."""
import argparse
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
from unincognito.net import Transport
from unincognito.model import now,digest
from unincognito.platform_registry import platforms
from unincognito.providers import Providers

CANARIES=('torvalds','gvanrossum','defunkt','sindresorhus','kentcdodds')


class EphemeralTransport(Transport):
    def put(self,response):pass
    def cached(self,url):return None


async def check(platform,gate,preferred=None,network_ids=None):
    async with gate:
        # The directory can contain transport cooldowns/provider choice, never
        # response metadata or bodies. Everything is removed after this check.
        with tempfile.TemporaryDirectory() as folder:
            net=EphemeralTransport(folder,budget=30)
            providers=Providers(net);trials=[];classification='FAIL';reason='No substantive bound account response'
            async with net:
                if preferred is None and platform.id in ('stackoverflow','stackexchange'):preferred='kentcdodds'
                ordered=([preferred] if preferred in CANARIES else [])+[handle for handle in CANARIES if handle!=preferred]
                plan=[(handle,target) for handle in ordered for target in (platform.targets(handle) if platform.id=='bandcamp' else (platform.target(handle),))]
                for handle,target in plan:
                    api_username=platform.id=='stackoverflow' and not target
                    associated_id=(network_ids or {}).get(handle) if platform.id=='stackexchange' else None
                    if type(associated_id) is int and associated_id>0:
                        target=platform.profile_url.format(handle=associated_id)
                    if not target and not api_username:
                        classification='BLOCKED-IDENTIFIER';reason='Requires a service ID or domain; an unrelated username cannot be substituted';break
                    offset=len(net.http_attempts)
                    try:
                        if api_username:
                            # API 2.3 explicitly resolves a single username.
                            # The response supplies the numeric public profile
                            # URL; do not invent /users/{username} page routes.
                            from unincognito.registry_adapters import stackoverflow_profile
                            page=await stackoverflow_profile(providers,platform,'',handle)
                            target=page.url
                        else:page=await providers.async_profile(target)
                        response=page.response
                        quote=page.raw.get('registry_observation',{}).get('quote') or page.raw.get('account_quote') or page.text or page.name
                        network_label=platform.id=='stackexchange' and page.name.startswith('Stack Exchange account ')
                        extracted_name=bool(page.name.strip()) and not network_label
                        substantive=response.state=='ok' and len(quote.strip())>=20 and (extracted_name or network_label and bool(page.links))
                        trials.append(dict(canary_handle=handle,profile_url=target,endpoint=response.resolved_url or response.url,
                            status=response.status,state=response.state,fetched_at=response.fetched_at,
                            raw_response_sha256=response.body_hash,substantive_evidence=substantive,
                            evidence_quote_sha256=hashlib.sha256(quote.encode()).hexdigest(),
                            extracted_name_present=extracted_name,display_label_present=bool(page.name.strip()),
                            name_source='Bound network account ID label; no API display-name field' if network_label else 'Parsed RSS channel author title' if platform.id=='medium' else 'Parsed profile name or account alias',
                            extracted_text_characters=len(page.text),
                            http_attempts=net.http_attempts[offset:],
                            identifier_resolution='API username -> returned numeric profile' if api_username else 'same-provider account_id from authorized canary API' if associated_id else 'registry route',
                            extracted_links_count=len(page.links),published_resources_count=len(page.raw.get('published_resources',[])),
                            source_observation_kind=page.raw.get('content_kind','profile'),profile_namespace=page.raw.get('profile_type','')))
                        if substantive:
                            if api_username and network_ids is not None and type(page.raw.get('network_account_id')) is int:
                                network_ids[handle]=page.raw['network_account_id']
                            classification='PASS';reason='Real HTTP response, account-bound parser, nonempty extracted fields';break
                        if page.raw.get('access_status')=='BLOCKED-AUTH' or response.note.startswith('BLOCKED-AUTH'):
                            classification='BLOCKED-AUTH';reason=response.note;break
                        if response.status in (401,403):
                            is_bot=any(word in response.body.lower() for word in ('cloudflare','captcha','challenge-platform','verify you are human'))
                            classification='BLOCKED-CLOUDFLARE' if is_bot else 'BLOCKED-ACCESS'
                            reason='Access denied; no alternate identity, CAPTCHA handling or bypass attempted';break
                        if 'client challenge' in response.body.lower() or 'captcha' in response.note.lower():
                            classification='BLOCKED-BOT-CHECK';reason='Bot-check response; no bypass attempted';break
                        if response.state=='rate_limited':classification='BLOCKED-RATE-LIMIT';reason=response.note;break
                        if 'robots.txt' in response.note:classification='BLOCKED-ROBOTS';reason=response.note;break
                        if response.state=='unknown':
                            reason=response.note or 'Response not bound to requested account'
                            continue
                        if response.state!='absent':reason=response.note or 'Response not bound to requested account';break
                    except (ValueError,TypeError,KeyError,AttributeError) as exc:
                        classification='FAIL';reason='Parser exception: '+type(exc).__name__;break
            result=dict(platform=platform.id,adapter=platform.adapter,classification=classification,reason=reason,trials=trials,
                retained_profile_data=False,scope='Adapter protocol check only; no graph, chaining or identity inference')
            print(json.dumps(dict(platform=platform.id,classification=classification,trials=len(trials))),flush=True)
            return result


async def main(args):
    source=Path(__import__('unincognito').__file__).parent
    start_hash=digest(b''.join(p.read_bytes() for p in sorted(source.glob('*.py'))))
    registry_hash=digest((source/'platforms.yaml').read_bytes())
    gate=asyncio.Semaphore(5)
    entries=[p for p in platforms() if not args.platform or p.id in args.platform]
    preferred={}
    if args.prior:
        previous=json.loads(Path(args.prior).read_text(encoding='utf-8'))
        by_id={platform.id:platform for platform in entries}
        for row in previous.get('rows',[]):
            platform=by_id.get(row.get('platform'))
            if platform and row.get('classification')=='PASS' and row.get('trials'):
                handle=row['trials'][-1].get('canary_handle') or platform.match(row['trials'][-1].get('profile_url','')) or ''
                handle=handle.removesuffix(platform.options.get('handle_suffix',''))
                if handle in CANARIES:preferred[platform.id]=handle
    # Keep numeric identifier resolution in memory only. Verify the public site
    # adapter first, then its network adapter; never fetch its returned links.
    network_ids={};by_id={}
    site=next((p for p in entries if p.id=='stackoverflow'),None)
    if site:by_id[site.id]=await check(site,gate,preferred.get(site.id),network_ids)
    remaining=[p for p in entries if p is not site]
    for row in await asyncio.gather(*(check(p,gate,preferred.get(p.id),network_ids) for p in remaining)):by_id[row['platform']]=row
    rows=[by_id[p.id] for p in entries]
    report=dict(created_at=now(),engine_source_sha256=start_hash,
        platform_registry_sha256=registry_hash,
        source_changed_during_check=start_hash!=digest(b''.join(p.read_bytes() for p in sorted(source.glob('*.py')))),
        registry_changed_during_check=registry_hash!=digest((source/'platforms.yaml').read_bytes()),
        counts=dict(Counter(r['classification'] for r in rows)),total=len(rows),rows=rows,
        canary_policy='Only operator-authorized public developer handles. Raw responses and extracted personal values not persisted. Hashes, endpoints, parser outcomes and timestamps retained.',
        fixture_claim='No recorded fixtures are created from canary profiles')
    output=Path(args.out);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(dict(counts=report['counts'],output=str(output)),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');parser.add_argument('--out',default='data/platform-canary-check.json');parser.add_argument('--platform',action='append',default=[]);parser.add_argument('--prior')
    args=parser.parse_args()
    if not args.live:parser.error('Explicit --live required; this sends read-only public adapter requests')
    asyncio.run(main(args))

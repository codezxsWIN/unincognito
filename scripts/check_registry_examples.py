"""Live adapter contract checks against examples published by API maintainers.

These independent examples are not an identity graph, a self-audit, or a cohort.
The default refuses network use; pass --live deliberately.
"""
import argparse
import asyncio
import json
from pathlib import Path
from unincognito.model import now
from unincognito.net import Transport
from unincognito.providers import Providers

EXAMPLES=(
    ('devto','https://dev.to/ben','https://developers.forem.com/api/v0'),
    ('rubygems','https://rubygems.org/profiles/qrush','https://guides.rubygems.org/rubygems-org-api/'),
    ('hackernews','https://news.ycombinator.com/user?id=jl','https://github.com/HackerNews/API'),
    ('chess','https://www.chess.com/member/erik','https://www.chess.com/news/view/published-data-api'),
)

async def check(args):
    transport=Transport(args.cache,'live',budget=20,ttl=0)
    providers=Providers(transport,'brave')
    rows=[]
    try:
        for platform,url,documentation in EXAMPLES:
            page=await providers.async_profile(url)
            row=page.raw.get('registry_observation',{})
            rows.append(dict(row,platform=platform,documentation=documentation,
                parsed_name=page.name,passed=page.response.state=='ok' and bool(page.name),
                scope='Independent documentation example; no shared-person inference'))
    finally:
        if transport.client is not None:await transport.client.aclose()
    report=dict(created_at=now(),synthetic=False,scope='Live API contract checks, not self-audit or multi-hop proof',
        passed=sum(row['passed'] for row in rows),total=len(rows),rows=rows,events=transport.events)
    Path(args.out).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'passed':report['passed'],'total':report['total'],'out':str(Path(args.out).resolve()),
        'states':{row['platform']:row.get('state','unrecorded') for row in rows}}))
    return 0 if report['passed']==report['total'] else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Allow the four documented read-only example requests')
    parser.add_argument('--cache',default='data/registry-example-receipts')
    parser.add_argument('--out',default='data/registry-example-check.json')
    args=parser.parse_args()
    if not args.live:parser.error('No network attempted. Pass --live to check the four documentation examples.')
    raise SystemExit(asyncio.run(check(args)))

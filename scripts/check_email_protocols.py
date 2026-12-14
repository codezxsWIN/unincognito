"""Fixed public protocol canaries, not an email audit or ownership bypass."""
import argparse
import asyncio
from datetime import datetime
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.parse import urlencode
import unincognito
from unincognito.net import Transport
from unincognito.model import now,digest
from unincognito.email_public import hkp_uids,commit_observations,rdap_projection

# The active objective explicitly authorizes this public canary. There is no
# arbitrary-email argument and no HIBP, Gravatar, oracle, login or mail delivery.
CANARY='linus@kernel.org'


class NoReceiptTransport(Transport):
    def put(self,response):pass
    def cached(self,url):return None


async def main(args):
    code=Path(unincognito.__file__).parent
    before=digest(b''.join(path.read_bytes() for path in sorted(code.glob('*.py'))))
    rows=[]
    with tempfile.TemporaryDirectory() as folder:
        net=NoReceiptTransport(folder,budget=15)
        net.minimum_intervals['keys.openpgp.org']=60
        async with net:
            response=await net.async_get('https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':CANARY}),api=True)
            entry=dict(channel='pgp_keyserver',url=response.resolved_url or response.url,status=response.status,state=response.state,
                timestamp=response.fetched_at,raw_response_sha256=response.body_hash,raw_profile_data_retained=False)
            if response.state=='ok':
                try:
                    parsed=hkp_uids(response.body,CANARY,datetime.fromisoformat(response.fetched_at).timestamp())
                    entry.update(parser='accepted',matching_uid_count=len(parsed),names_present=sum(bool(row['real_name']) for row in parsed))
                except ValueError:entry.update(parser='rejected')
            rows.append(entry)
            response=await net.async_get('https://api.github.com/search/commits?'+urlencode({'q':'author-email:"'+CANARY+'"','per_page':20}),api=True)
            entry=dict(channel='public_commits',url=response.resolved_url or response.url,status=response.status,state=response.state,
                timestamp=response.fetched_at,raw_response_sha256=response.body_hash,raw_profile_data_retained=False)
            if response.state=='ok':
                try:
                    parsed=commit_observations(response.json(),CANARY)
                    entry.update(parser='accepted',matching_commit_count=len(parsed['rows']),coverage_state=parsed['state'])
                except ValueError:entry.update(parser='rejected')
            rows.append(entry)
            response=await net.async_get('https://rdap.org/domain/example.org',api=True)
            entry=dict(channel='whois_protocol',url=response.resolved_url or response.url,status=response.status,state=response.state,
                timestamp=response.fetched_at,raw_response_sha256=response.body_hash,raw_contact_data_retained=False)
            if response.state=='ok':
                try:
                    projection=rdap_projection(response.json(),'Owner@example.org','example.org')
                    entry.update(parser='accepted',matching_fields=len(projection['matches']))
                    if args.fixture_dir:
                        directory=Path(args.fixture_dir);directory.mkdir(parents=True,exist_ok=True)
                        fixture={'scope':'Recorded privacy-filtered public RDAP response for reserved example.org; full contacts discarded.',
                            'source_url':entry['url'],'fetched_at':response.fetched_at,'raw_response_sha256':response.body_hash,
                            'query_mailbox':'Owner@example.org','projection':projection}
                        (directory/'rdap-example-org.projection.json').write_text(json.dumps(fixture,indent=2),encoding='utf-8')
                except ValueError:entry.update(parser='rejected')
            rows.append(entry)
        report=dict(created_at=now(),engine_source_sha256=before,
            source_changed_during_check=before!=digest(b''.join(path.read_bytes() for path in sorted(code.glob('*.py')))),
            rows=rows,http_attempts=net.http_attempts,requests=net.used,
            scope='Public protocol checks only. No subject graph, canary profile/UID contents, address ownership grant or live verified-email audit.',
            not_tested=['HIBP email range without configured subscription','Gravatar mailbox audit','search providers without keys','oracle'])
    output=Path(args.out);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');parser.add_argument('--out',default='data/email-protocol-check.json');parser.add_argument('--fixture-dir')
    args=parser.parse_args()
    if not args.live:parser.error('Explicit --live required for these fixed public protocol checks')
    asyncio.run(main(args))

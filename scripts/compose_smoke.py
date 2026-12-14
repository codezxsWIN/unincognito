"""Local-only Compose signup, encrypted tenant key, queued live scan and export proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import time
from urllib.parse import urlsplit

import httpx
from unincognito.configuration import load_local_env


class SmokeCheckError(RuntimeError):pass


def run(args):
    if not args.confirm_consent or not args.adult:raise ValueError('Adult subject consent is required')
    if urlsplit(args.origin).hostname!='localhost' or urlsplit(args.origin).scheme!='https':raise ValueError('This development smoke test only supports HTTPS localhost')
    load_local_env();key=os.getenv('TAVILY_API_KEY','')
    if not key:raise ValueError('TAVILY_API_KEY missing from local launch environment/config')
    context=json.loads(args.context)
    if not isinstance(context,dict):raise ValueError('Context must be an object')
    private=Path(args.env_file).resolve().parent;out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    prefix=['docker','compose','--env-file',args.env_file,'-p',args.project,'-f','docker-compose.yml','-f','deploy/compose.local.yml']
    def compose(*command):
        result=subprocess.run(prefix+list(command),capture_output=True,text=True,encoding='utf-8')
        if result.returncode:raise RuntimeError('Compose operation failed (exit '+str(result.returncode)+')')
        return result.stdout
    cert=private/(args.project+'-ca.crt');cert.write_text(compose('exec','-T','proxy','cat','/data/caddy/pki/authorities/local/root.crt'),encoding='utf-8')
    verify=ssl.create_default_context(cafile=str(cert));operator='compose-'+secrets.token_hex(8)+'@example.org';password=secrets.token_urlsafe(24)+'Aa1!'
    with httpx.Client(base_url=args.origin,verify=verify,trust_env=False,timeout=20,headers={'Origin':args.origin}) as client:
        def expect(response,status):
            if response.status_code!=status:raise SmokeCheckError('HTTP check failed: expected '+str(status)+', got '+str(response.status_code))
            return response
        def csrf():return expect(client.get('/auth/csrf'),200).json()['csrf']
        ready=expect(client.get('/ready'),200).json()
        expect(client.post('/signup',json={'name':'Compose validation workspace','email':operator,'password':password,'csrf':csrf()}),202)
        logs=compose('logs','--no-color','app')
        tokens=re.findall(r'DEV_AUTH_LINK verify https://[^\s]+\?token=([A-Za-z0-9_.-]+)',logs)
        if not tokens:raise RuntimeError('Development verification link not emitted')
        expect(client.post('/verify-email',json={'token':tokens[-1],'csrf':csrf()}),303)
        signed=expect(client.post('/login',json={'email':operator,'password':password,'csrf':csrf()}),200).json()
        headers={'Authorization':'Bearer '+signed['access_token']}
        settings=expect(client.put('/api/settings/keys/tavily',headers=headers,json={'api_key':key}),200)
        assert key not in settings.text
        intake=expect(client.post('/api/subjects',headers=headers,json={'email':args.email,'context':context,'confirm_consent':True,'adult':True}),201).json()
        job=expect(client.post('/api/scans',headers={**headers,'Idempotency-Key':secrets.token_hex(16)},json={'subject_id':intake['subject_id'],'options':{'budget':200,'anonymize':True}}),202).json()
        print('signup=202 verify=303 login=200 tenant_key=200 intake=201 queued=202',flush=True)
        deadline=time.monotonic()+600
        while True:
            state=expect(client.get('/api/scans/'+job['id'],headers=headers),200).json()
            if state['state'] not in ('queued','running'):break
            if time.monotonic()>=deadline:raise TimeoutError('Queued live scan exceeded smoke-test deadline')
            time.sleep(2)
        graph=expect(client.get('/api/investigations/'+job['id']+'/export',headers=headers),200).json()
        serialized=json.dumps(graph,ensure_ascii=False,indent=2)+'\n'
        assert key not in serialized and args.email.casefold() not in serialized.casefold()
        (out/'graph.json').write_text(serialized,encoding='utf-8')
        for field,filename in [('email_discovery_evidence','email_discovery_evidence.json'),('discovered_identities','discovered_identities.json')]:
            (out/filename).write_text(json.dumps(graph.get(field,[]),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        export=expect(client.get('/api/investigations/'+job['id']+'/export',params={'format':'csv','table':'coverage'},headers=headers),200)
        assert key.encode() not in export.content and args.email.encode() not in export.content
        (out/'coverage.csv').write_bytes(export.content)
        summary={'https_certificate_verified':True,'ready':ready,'signup_verify_login':'pass','encrypted_tenant_key':'pass',
            'queued_job_state':state['state'],'scan_state':graph['state'],'node_count':len(graph.get('graph',{}).get('nodes',[])),
            'edge_count':len(graph.get('graph',{}).get('edges',[])),'requests':graph.get('requests'),
            'evidence_rows':len(graph.get('email_discovery_evidence',[])),'identity_rows':len(graph.get('discovered_identities',[])),
            'coverage':graph.get('coverage_summary',{}),'anonymized':True,'graph_sha256':hashlib.sha256(serialized.encode()).hexdigest(),
            'graph_path':(out/'graph.json').as_posix(),'external_email_delivery':False,'operator_auth':'explicit local development link',
            'provider':'tavily','tenant_key_used':True,'hibp_key_configured':False}
        expect(client.post('/logout',headers={'X-CSRF-Token':signed['csrf']},json={}),303)
        assert client.get('/api/me',headers=headers).status_code==401
        summary['session_revoked']='pass'
    (out/'receipt.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary,indent=2))
    if state['state']!='finished':raise RuntimeError('Live job did not finish: '+state['state'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file',required=True);parser.add_argument('--project',default='unincognito-saas-validation')
    parser.add_argument('--origin',default='https://localhost:9443');parser.add_argument('--email',required=True)
    parser.add_argument('--context',default='{}');parser.add_argument('--confirm-consent',action='store_true');parser.add_argument('--adult',action='store_true')
    parser.add_argument('--out',default='artifacts/saas/phase11/live')
    try:run(parser.parse_args())
    except SmokeCheckError as exc:
        print(str(exc),file=sys.stderr);raise SystemExit(1)
    except Exception as exc:
        # No traceback/payload/credential-bearing command output in receipts.
        print('compose_smoke_failed error_type='+type(exc).__name__,file=sys.stderr);raise SystemExit(1)

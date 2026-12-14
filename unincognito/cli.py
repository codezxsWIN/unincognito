from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import uuid
import getpass
from .engine import Engine
from .evaluation import evaluate
from .store import Store
from .expansion import set_outcome
from .email_verification import EmailVerifier,smtp_readiness
from .identity_intake import identifier_seed
from .configuration import load_local_env


def parser():
    p = argparse.ArgumentParser(description="Consent-enforced live-web identity evidence chains")
    p.add_argument("--data", default="data", help="Private local SQLite directory")
    sub = p.add_subparsers(dest="command", required=True)
    saas=sub.add_parser('saas-serve',help='Start the authenticated multi-tenant SaaS application')
    saas.add_argument('--host',default='127.0.0.1')
    saas.add_argument('--port',type=int,default=8774)
    saas.add_argument('--dev-auth-links',action='store_true',help='Print verification/reset links locally in development only')
    saas.add_argument('--tls-cert',help='Optional local HTTPS certificate path')
    saas.add_argument('--tls-key',help='Optional local HTTPS private-key path')
    operator=sub.add_parser('operator-add',help='Trusted local administration: attach an operator to an existing tenant')
    operator.add_argument('--tenant',type=int,required=True)
    operator.add_argument('--email',required=True)
    operator.add_argument('--role',choices=('operator','tenant_admin','platform_admin'),default='tenant_admin')
    operator.add_argument('--verified',action='store_true',help='Server administrator attests this operator address is verified')
    operator.add_argument('--confirm-local-admin',action='store_true',required=True)
    password_source=operator.add_mutually_exclusive_group()
    password_source.add_argument('--password-file',help='Private local file; password never appears in command arguments')
    password_source.add_argument('--password-env',help='Name of the environment variable containing the password')
    enroll = sub.add_parser("enroll", help="Enroll an adult after explicit operator consent confirmation")
    enroll.add_argument("--id", required=True)
    enroll.add_argument("--name", required=True)
    enroll.add_argument("--context", default="{}", help="JSON object with occupation/city/college/employer/graduation_year/age_band")
    consent = enroll.add_mutually_exclusive_group(required=True)
    consent.add_argument("--consent", help="Optional signed consent file; only hash and path are stored")
    consent.add_argument("--confirm-consent", action="store_true", help="Explicitly confirm the adult subject consents to this public scan")
    enroll.add_argument("--consent-at", help="ISO signed timestamp with timezone; confirmation defaults to now")
    enroll.add_argument("--adult", action="store_true", help="Attest subject is at least 18")
    enroll.add_argument('--self-owned',action='store_true',help='Also confirm that you are the subject; required for verified-mailbox features')
    enroll.add_argument("--seed-profile", action="append", default=[], help="A public seed profile belonging to the consenting subject, never a ground-truth account list")
    revoke = sub.add_parser("revoke")
    revoke.add_argument("id")
    ownership=sub.add_parser('confirm-ownership',help='Confirm that a saved identity belongs to you; do not use for another person')
    ownership.add_argument('id')
    ownership.add_argument('--self-owned',action='store_true',required=True)
    sub.add_parser("subjects")
    sub.add_parser('email-readiness',help='Check SMTP settings without sending email or printing credentials')
    code=sub.add_parser('email-code',help='Send a confirmation code to an email address you own')
    code.add_argument('--subject',required=True)
    code.add_argument('--email',required=True)
    code.add_argument('--confirm-own-email',action='store_true',required=True)
    verify=sub.add_parser('verify-email',help='Enter the delivered code privately to verify your mailbox')
    verify.add_argument('--subject',required=True)
    verify.add_argument('--challenge',required=True)
    verify.add_argument('--code-stdin',action='store_true',help='Read the code from standard input instead of the hidden interactive prompt')
    verified=sub.add_parser('verified-emails',help='List active verified mailboxes for your own identity')
    verified.add_argument('--subject',required=True)
    email_audit=sub.add_parser('email-audit',help='Audit public sources and breach metadata for an already code-verified mailbox')
    email_audit.add_argument('--subject',required=True)
    email_audit.add_argument('--email',required=True)
    email_audit.add_argument('--cache',default='data/email-receipts')
    email_audit.add_argument('--mode',choices=('live','offline'),default='live')
    email_audit.add_argument('--out',required=True)
    email_audit.add_argument('--hibp-key',help='HIBP API key; defaults to HIBP_API_KEY and is excluded from output')
    email_audit.add_argument('--domain',action='append',default=[],help='A domain you own; never inferred from the email provider')
    email_audit.add_argument('--confirm-own-domains',action='store_true',help='Confirm ownership of all explicitly supplied domains')
    email_audit.add_argument('--oracle-enabled',action='store_true',help='Enable the optional account-status oracle; only Mozilla (1/20 target sites) is implemented')
    email_audit.add_argument('--oracle-site',action='append',default=[],help='Explicit per-site opt-in; currently mozilla only')
    email_audit.add_argument('--acknowledge-oracle-warning',action='store_true',help='Acknowledge sending this verified mailbox to the selected provider; results are not identity proof')
    doctor = sub.add_parser("doctor", help="Test configured live search with a fixed non-person documentation query")
    doctor.add_argument("--cache", default="data/receipts")
    seed = sub.add_parser("seed", help="Enroll explicitly synthetic test identities; cannot run them live")
    seed.add_argument("--fixtures", default="fixtures")
    scan = sub.add_parser("scan")
    scan.add_argument("id", nargs='?')
    scan_seed=scan.add_mutually_exclusive_group()
    scan_seed.add_argument('--email',help='Start an email-first investigation')
    scan_seed.add_argument('--profile',action='append',help='Start from a public profile URL')
    scan_seed.add_argument('--name',help='Start a name search with context')
    scan.add_argument('--context',default='',help='Context JSON, or "name, city" for an email/profile seed')
    scan.add_argument('--confirm-consent',action='store_true',help='Confirm adult-subject consent for new intake')
    scan.add_argument('--adult',action='store_true')
    scan.add_argument('--self-owned',action='store_true')
    scan.add_argument('--hibp-key',help='Optional production HIBP key; excluded from logs and exports')
    scan.add_argument('--anonymize',action='store_true',help='Mask email addresses, handles and subject labels in outputs')
    scan.add_argument("--mode", choices=("live", "offline"), default="live")
    scan.add_argument("--cache", default="data/receipts")
    scan.add_argument("--budget", type=int, default=None,help='Explicit request cap; default comes from the scan profile')
    scan.add_argument('--scan-profile',choices=('quick','deep'),help='Email/username investigations default to deep: 1000 requests, 20 minutes, three waves')
    scan.add_argument("--out", help="Write complete auditable graph JSON")
    scan.add_argument("--disable", choices=("handle", "crosslink", "email", "proof", "domain"), action="append", default=[])
    scan.add_argument('--occupation',help='Subject role, such as student; required for a live name search unless already recorded')
    scan.add_argument('--review-run',help='Saved waiting shortlist to continue after selecting profiles')
    choices=scan.add_mutually_exclusive_group()
    choices.add_argument('--approve-profile',action='append',default=[],help='Profile ID from the shortlist to investigate; repeat for multiple profiles')
    choices.add_argument('--skip-profiles',action='store_true',help='Skip all pending profiles without deeper requests')
    scan.add_argument('--unattended',action='store_true',help='Explicitly opt into automatic candidate expansion instead of interactive profile review')
    dive=sub.add_parser('deep-dive',help='Expand a discovered profile you own with a fresh budget; retain the source investigation')
    dive.add_argument('run_id',help='Saved investigation containing the discovered profile')
    dive.add_argument('--profile',required=True,help='Exact profile URL in that saved graph')
    dive.add_argument('--confirm-own-profile',action='store_true',required=True,help='Confirm that this discovered profile belongs to you')
    dive.add_argument('--budget',type=int,default=150)
    dive.add_argument('--cache',default='data/receipts')
    dive.add_argument('--out',help='Write the expanded graph, history and separate findings ledger')
    ev = sub.add_parser("evaluate")
    ev.add_argument("--truth", required=True, help="Private local complete account lists; never passed to discovery")
    ev.add_argument("--mode", choices=("live", "offline"), default="offline")
    ev.add_argument("--cache", default="data/receipts")
    ev.add_argument("--out", default="data/evaluation")
    server = sub.add_parser("serve")
    server.add_argument("--cache", default="data/receipts")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument('--listen',choices=('127.0.0.1','0.0.0.0'),default='127.0.0.1',help='Use 0.0.0.0 only inside a container with its port published on host loopback')
    proof = sub.add_parser("proof", help="Render every hop, source quote and confidence calculation from a scan JSON")
    proof.add_argument("--graph", required=True)
    proof.add_argument("--out", required=True)
    gmail = sub.add_parser('gmail-import', help='Extract per-site evidence locally from a subject-supplied mbox export')
    gmail.add_argument('path', help='An mbox file or directory containing .mbox files')
    gmail.add_argument('--subject-email', help='Keep only messages addressed To this exact email address')
    gmail.add_argument('--out', help='Write extracted evidence JSON; the same JSON is printed to stdout')
    check = sub.add_parser('email-check', help='Merge historical breach and public-profile evidence for a code-verified mailbox')
    check.add_argument('--subject', required=True)
    check.add_argument('--email', required=True)
    check.add_argument('--hibp-key', help='HIBP API key; defaults to HIBP_API_KEY and is excluded from output')
    check.add_argument('--cache', default='data/email-receipts')
    check.add_argument('--mode', choices=('live', 'offline'), default='live')
    check.add_argument('--budget', type=int, default=10)
    check.add_argument('--out', required=True)
    hibp_test = sub.add_parser('hibp-test', help='Run live HIBP public test accounts with the public test key')
    hibp_test.add_argument('--case', action='append', choices=('account-exists', 'multiple-breaches', 'opt-out'),
                           help='Repeat to select cases; defaults to all three')
    hibp_test.add_argument('--cache', default='data/hibp-test-receipts')
    hibp_test.add_argument('--out', required=True)
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    p = parser()
    args = p.parse_args(argv)
    try:
        load_local_env()
        if args.command=='saas-serve':
            from .saas import serve_saas
            try:serve_saas(args.data,args.host,args.port,args.dev_auth_links,args.tls_cert,args.tls_key)
            except Exception as exc:
                print(json.dumps({'event':'startup_failed','error_type':type(exc).__name__}),file=sys.stderr);return 2
            return 0
        if args.command=='operator-add':
            import os,secrets
            from .auth import AuthService
            from .tenant_db import Database
            secret=(Path(args.password_file).read_text(encoding='utf-8').strip() if args.password_file else
                    os.getenv(args.password_env) if args.password_env else getpass.getpass('New operator password: '))
            database=Database(os.environ['DATABASE_URL']) if os.getenv('DATABASE_URL') else Database.local(args.data)
            try:result=AuthService(database,secrets.token_bytes(32)).provision(args.tenant,args.email,secret,role=args.role,verified=args.verified)
            finally:database.engine.dispose()
            print(json.dumps(result,indent=2));return 0
        if args.command == 'hibp-test':
            from .hibp_test import run_hibp_test
            from .net import run_sync
            result = run_sync(run_hibp_test(args.cache, args.case))
            payload = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(payload, encoding='utf-8')
            print(payload, end='')
            return 0 if all(case['passed'] for case in result['results']) else 1
        if args.command == 'gmail-import':
            from .gmail_import import import_mailbox
            source = Path(args.path).resolve()
            out = Path(args.out).resolve() if args.out else None
            if out and (out == source or (out.exists() and source.is_file() and out.samefile(source))
                        or (source.is_dir() and out.parent == source and out.suffix.lower() == '.mbox')):
                raise ValueError('Output must not overwrite an input mailbox')
            result = import_mailbox(source, args.subject_email)
            payload = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
            if out:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(payload, encoding='utf-8')
            print(payload, end='')
            return 0
        store = Store(args.data)
        if args.command == 'email-check':
            from .email_sources import EmailSources
            from .net import run_sync
            if not 1 <= args.budget <= 20:raise ValueError('Email-check budget must be between 1 and 20')
            result = run_sync(EmailSources(store, args.subject, args.email, args.cache, args.mode,
                                          budget=args.budget, hibp_mode='account', hibp_key=args.hibp_key).run_site_evidence())
            payload = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(payload, encoding='utf-8')
            print(payload, end='')
        elif args.command=='email-readiness':
            print(json.dumps(smtp_readiness(),indent=2))
        elif args.command=='email-code':
            print(json.dumps(EmailVerifier(store).issue(args.subject,args.email,args.confirm_own_email),indent=2))
        elif args.command=='verify-email':
            code=sys.stdin.readline().strip() if args.code_stdin else getpass.getpass('Code from your mailbox: ').strip()
            print(json.dumps(EmailVerifier(store).verify(args.subject,args.challenge,code),indent=2))
        elif args.command=='verified-emails':
            print(json.dumps(EmailVerifier(store).list_verified(args.subject),indent=2))
        elif args.command=='email-audit':
            from .email_sources import EmailSources
            from .net import run_sync
            result=run_sync(EmailSources(store,args.subject,args.email,args.cache,args.mode,
                  domains=args.domain,confirm_own_domains=args.confirm_own_domains,oracle_enabled=args.oracle_enabled,
                  oracle_sites=args.oracle_site,acknowledge_oracle_warning=args.acknowledge_oracle_warning,
                  hibp_mode='account',hibp_key=args.hibp_key).run())
            out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(dict(rows=len(result['rows']),channels=[dict(channel=c['channel'],state=c['state']) for c in result['channels']],output=str(out)),indent=2))
        elif args.command == "enroll":
            if args.confirm_consent:
                result = store.confirm(args.id, args.name, json.loads(args.context), True, args.adult,
                                       args.consent_at, args.seed_profile,self_owned=args.self_owned)
            else:
                if not args.consent_at:
                    raise ValueError("A signed document requires --consent-at")
                result = store.enroll(args.id, args.name, json.loads(args.context), args.consent,
                                      args.adult, args.consent_at, seed_profiles=args.seed_profile,self_owned=args.self_owned)
            print(f"Enrolled {result['id']}; consent SHA-256 {result['consent_sha256']}")
        elif args.command=='confirm-ownership':
            record=store.confirm_ownership(args.id,args.self_owned)
            print('Self ownership recorded for '+record['id']+'; existing consent and sources preserved')
        elif args.command == "revoke":
            store.revoke(args.id)
            print("Consent revoked; further scans are refused")
        elif args.command == "subjects":
            print(json.dumps(store.subjects(), indent=2))
        elif args.command == "doctor":
            from .net import Transport
            from .providers import Providers
            provider = Providers(Transport(args.cache, mode="live", budget=5))
            response, results = provider.search("Keybase Ed25519 signature packet documentation")
            print(json.dumps({"provider": provider.search_provider, "status": response.status,
                              "state": response.state, "note": response.note,
                              "results": [{"url": r["url"], "title": r["title"]} for r in results]}, indent=2))
            return 0 if response.state == "ok" and results else 2
        elif args.command == "seed":
            fixture_root = Path(args.fixtures)
            roster = json.loads((fixture_root / "roster.json").read_text(encoding="utf-8"))
            for s in roster:
                store.enroll(s["id"], s["name"], s["context"], fixture_root / "SYNTHETIC-CONSENT.txt",
                             True, "2026-01-01T00:00:00Z", synthetic=True)
            print(f"Seeded {len(roster)} synthetic test identities; live scanning is disabled for these records")
        elif args.command=='deep-dive':
            if not 1<=args.budget<=200:raise ValueError('Request budget must be between 1 and 200')
            previous=store.run(args.run_id)
            if not previous:raise ValueError('The source investigation does not exist')
            previous=dict(previous,run_id=args.run_id)
            subject_id=previous['subject_id'];mode=previous['mode'];run_id=uuid.uuid4().hex[:16]
            engine=Engine(store,subject_id,args.cache,mode,budget=args.budget,
                expansion_from=previous,expansion_seed=args.profile,expansion_confirmed=args.confirm_own_profile,expansion_id=run_id)
            def persist(snapshot):store.save_run(run_id,subject_id,dict(snapshot,run_id=run_id))
            engine.progress=persist
            persist(engine.result())
            try:
                result=engine.run();result['run_id']=run_id;persist(result)
            except (Exception,KeyboardInterrupt) as exc:
                failure=store.run(run_id)
                failure.update(state='interrupted' if isinstance(exc,KeyboardInterrupt) else 'error',error=str(exc))
                set_outcome(failure,failure['state']);persist(failure)
                raise
            if args.out:
                out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
                out.write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(dict(run_id=run_id,state=result['state'],source_run=args.run_id,
                seed=args.profile,requests=result['requests'],new_profiles=len(result['expansion']['new_profile_urls'])),indent=2))
        elif args.command == "scan":
            if args.email or args.profile or args.name:
                if args.id:raise ValueError('Choose an enrolled subject ID or a new seed, not both')
                if not args.confirm_consent or not args.adult:
                    raise PermissionError('New intake requires --confirm-consent and --adult')
                from .identity_intake import parse_subject_context
                from .email_verification import normalize_email
                from .model import digest
                context=parse_subject_context(args.context)
                name=context.pop('name',args.name or ('Email seed' if args.email else 'Profile seed'))
                if args.email:context['seed_email']=normalize_email(args.email)
                args.id='input-'+digest(json.dumps(dict(context=context,name=name,profiles=args.profile or []),sort_keys=True).encode())[:16]
                try:existing=store.authorize(args.id,args.mode)
                except PermissionError:existing=None
                if existing:
                    if existing['name']!=name or existing['context']!=context or existing.get('seed_profiles',[])!=(args.profile or []):
                        raise ValueError('Seed identifier conflicts with a different enrolled brief')
                    if args.self_owned:store.confirm_ownership(args.id,True)
                else:
                    store.confirm(args.id,name,context,True,True,seed_profiles=args.profile or [],self_owned=args.self_owned)
            elif not args.id:
                raise ValueError('Supply an enrolled subject ID or --email, --profile, or --name')
            elif args.context:
                raise ValueError('Context belongs to new intake; update the enrolled brief before scanning its ID')
            if args.budget is not None and not 1 <= args.budget <= 10000:
                raise ValueError("Request budget must be between 1 and 10000")
            subject=store.authorize(args.id,args.mode)
            occupation=args.occupation if args.occupation is not None else subject['context'].get('occupation','')
            if args.mode=='live' and not subject.get('seed_profiles') and not identifier_seed(subject['context']) and (not occupation.strip() or not any(subject['context'].get(key,'').strip() for key in ('city','college','employer'))):
                raise ValueError('Provide occupation plus city, college or employer, or an owned profile URL, before a live name search')
            if args.review_run and args.unattended:
                raise ValueError('Use profile approval or unattended scanning, not both')
            if args.review_run and not (args.approve_profile or args.skip_profiles):
                raise ValueError('Choose --approve-profile from the shortlist, or --skip-profiles')
            if not args.review_run and (args.approve_profile or args.skip_profiles):
                raise ValueError('Profile decisions require --review-run')
            previous=store.run(args.review_run) if args.review_run else None
            if args.review_run and not previous:
                raise ValueError('The saved review does not exist')
            review_only=False
            result = Engine(store, args.id, args.cache, args.mode, disabled=args.disable, budget=args.budget,
                review_only=review_only,review_from=previous,approved_urls=args.approve_profile,occupation=occupation or None,scan_profile=args.scan_profile,
                hibp_key=args.hibp_key,anonymize=args.anonymize).run()
            run_id=uuid.uuid4().hex[:16];result['run_id']=run_id
            store.save_run(run_id, args.id, result)
            if previous:
                store.save_run(args.review_run,args.id,dict(previous,state='reviewed',reviewed_by=run_id,approved_urls=args.approve_profile,
                    stage='Profile choices recorded; continued in another investigation',
                    warning='Historical shortlist; profile decisions were recorded in investigation '+run_id))
            if not args.out and any(node.get('kind')=='email_seed' for node in result['graph']['nodes']):
                args.out=str(Path(args.data)/'email-results'/run_id/'graph.json')
            if args.out:
                out = Path(args.out)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(result, indent=2), encoding="utf-8")
                if result.get('public_web_mode') or result.get('email_registration_table'):
                    from .email_discovery import write_email_artifacts
                    for artifact in write_email_artifacts(result,out.parent):
                        print('Email artifact: '+Path(artifact).name)
            print(json.dumps({k: result[k] for k in ("subject_id", "state", "mode", "synthetic", "requests", "warning")}, indent=2))
            print(f"Candidates: {len(result['graph']['nodes'])}; edges: {len(result['graph']['edges'])}")
            if result['state']=='awaiting-review':
                print('Review run: '+run_id+'; no pending profile will be fetched without your selection.')
                for node in result['graph']['nodes']:
                    if node.get('operator_decision')=='needs_review':
                        print('Profile ID: '+node['url'])
                        print('Published/proposed URL: '+(node.get('fetch_url') or node['url']))
                        print('Evidence: '+node['evidence'][0]['quote'][:400])
                print('Continue with scan '+args.id+' --review-run '+run_id+' --approve-profile PROFILE_ID (or --skip-profiles). Keep the same --mode and --cache.')
        elif args.command == "evaluate":
            result = evaluate(store, args.truth, args.cache, args.mode, args.out)
            print(json.dumps({"synthetic": result["synthetic"], "cohort_size": result["cohort_size"],
                              "full": result["metrics"]["full"]}, indent=2))
            print(f"Report written to {Path(args.out).resolve()}")
        elif args.command == "serve":
            from .server import serve
            serve(store, args.cache, args.port,args.listen)
        elif args.command == "proof":
            from .proof_report import write_proof
            print(write_proof(json.loads(Path(args.graph).read_text(encoding="utf-8")), args.out).resolve())
    except (ValueError, PermissionError, OSError, KeyError) as exc:
        print(f"unincognito: {exc}", file=sys.stderr)
        return 2
    return 0

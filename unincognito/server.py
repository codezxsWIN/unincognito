from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import sqlite3
from pathlib import Path
import secrets
import threading
from urllib.parse import urlsplit,parse_qs
import uuid
from .engine import Engine,words
from .net import Transport
from .model import digest,now
from .runtime import exclusive_server
from .expansion import validate_expansion,set_outcome
from .email_verification import EmailVerifier,smtp_readiness
from .email_audits import EmailAudits,audit_csv
from .email_oracle import SUPPORTED_SITES
from .identity_intake import identifier_seed
from .gmail_source import gmail_snapshot
from .scan_limits import scan_limits
from .configuration import SEARCH_PROVIDERS, default_search_provider


def review_request_budget(review,approved):
    if review is None:return 200
    limits=review.get('limits') or {}
    budget=limits.get('requests',100)
    if type(budget) is not int or not 1<=budget<=10000:
        raise ValueError('The saved investigation has an invalid request limit')
    used=review.get('requests',0);elapsed=review.get('elapsed_seconds',0)
    if type(used) is not int or used<0 or type(elapsed) not in (int,float) or not 0<=elapsed<1e9:
        raise ValueError('The saved investigation has invalid usage accounting')
    if approved and (used>=budget or elapsed>=limits.get('seconds',240)):
        raise ValueError('This investigation has exhausted its request or time budget; start a deep dive with a fresh budget instead')
    return budget


def receipt_view(store, cache, result, body_hash):
    if not re.fullmatch(r'[a-f0-9]{64}', body_hash):
        raise ValueError('Invalid receipt hash')
    store.authorize(result['subject_id'], result.get('mode', 'offline'))
    observations = [e for e in result.get('events', []) if e.get('body_hash') == body_hash]
    if not observations:
        raise FileNotFoundError('Receipt is not referenced by this investigation')
    seed=next((node for node in result.get('graph',{}).get('nodes',[]) if node.get('kind')=='email_seed'),None)
    privacy=None
    if seed:
        from .email_discovery import EmailPrivacy
        privacy=EmailPrivacy(seed['identifier'])
        if any(e.get('projection_type')=='hibp-account-breaches' for e in observations):
            from .net import HIBP_TEST_CASES,HIBP_TEST_DOMAIN
            public_tests={case+'@'+HIBP_TEST_DOMAIN for case in HIBP_TEST_CASES}
            if seed['identifier'].casefold() not in public_tests:
                EmailVerifier(store).authorize(result['subject_id'],seed['identifier'])
    active_cache = Path(cache)
    fixtures = Path(__file__).parent.parent / 'fixtures' / 'synthetic'
    if result.get('synthetic') and fixtures.exists():
        active_cache = fixtures
    body = (active_cache / 'bodies' / body_hash).read_bytes()
    if digest(body) != body_hash:
        raise ValueError('Receipt integrity check failed')
    preview = body.decode('utf-8', errors='replace')
    view_kind = 'saved_response'
    if any(urlsplit(e.get('url','')).hostname == 'api.groq.com' for e in observations):
        view_kind = 'executed_tool_records'
        try:
            payload = json.loads(preview)
            if isinstance(payload,dict) and isinstance(payload.get('error'),(dict,str)):
                view_kind='provider_error'
                preview=json.dumps({'error':payload['error']},ensure_ascii=False,indent=2)
            else:
                records = payload['choices'][0]['message'].get('executed_tools', [])
                if not isinstance(records, list):
                    records = []
                preview = json.dumps(records, ensure_ascii=False, indent=2)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            preview = 'No structured executed-tool records found in the saved response.'
    if privacy:preview=privacy.redact(preview)
    return dict(body_hash=body_hash, integrity='verified', byte_count=len(body),redacted=bool(privacy),
                observations=observations, body=preview[:50000], view_kind=view_kind,
                truncated=len(preview) > 50000,
                interpretation=('Seed email redacted from preview; integrity verified against the original saved bytes. ' if privacy else '')+('Executed-tool records extracted from the hash-verified saved response; generated answers and reasoning excluded'
                                if view_kind == 'executed_tool_records' else
                                'Provider error extracted from the hash-verified saved response; generated answers and reasoning excluded'
                                if view_kind == 'provider_error' else 'Saved response data; inspect source context before accepting a claim'))


def provider_readiness(cache):
    provider = default_search_provider()
    if provider not in SEARCH_PROVIDERS:
        return dict(provider=provider, state='invalid_configuration', configured=False, retry_after_seconds=0)
    key, host = SEARCH_PROVIDERS[provider]
    remaining = Transport(cache).cooldown_remaining(host)
    configured = bool(os.getenv(key))
    return dict(provider=provider, configured=configured,
                state='missing_key' if not configured else 'cooldown' if remaining else 'configured_not_validated',
                retry_after_seconds=int(remaining)+1 if remaining else 0)


def serve(store, cache, port=8765, listen='127.0.0.1'):
    if listen != '127.0.0.1':raise ValueError('The local workspace is loopback-only; use saas-serve for authenticated deployment')
    with exclusive_server(store.directory):
        store.interrupt_pending_runs()
        _serve(store,cache,port,listen)


def _serve(store, cache, port,listen='127.0.0.1'):
    token = secrets.token_urlsafe(32)
    jobs, lock = {}, threading.Lock()
    email_audits=EmailAudits(store,cache)
    email_audits.interrupt_pending()
    static = Path(__file__).parent / "static"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Requests may contain subject IDs; keep the local console quiet.
            return

        def send(self, status, body, content_type="application/json"):
            if isinstance(body,dict) and isinstance(body.get('graph'),dict):
                from .account_review import account_view
                body=dict(body,account_view=account_view(body))
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def valid_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self):
            if not self.valid_host():
                return self.send(403, {"error": "Local host required"})
            path = urlsplit(self.path).path
            if path == "/api/session":
                return self.send(200, {"token": token})
            if path.startswith("/api/"):
                if not secrets.compare_digest(self.headers.get("X-Session-Token", ""), token):
                    return self.send(403, {"error": "Session token required"})
                if path == "/api/subjects":
                    return self.send(200, [{k: s.get(k) for k in ("id", "name", "context", "synthetic", "consent_at", "revoked_at",'operator_is_subject','ownership_confirmed_at','seed_profiles')} for s in store.subjects()])
                if path == '/api/readiness':
                    return self.send(200, provider_readiness(cache))
                if path=='/api/gmail/source':
                    try:return self.send(200,gmail_snapshot(store.directory))
                    except (ValueError,OSError) as exc:return self.send(409,{'error':str(exc)})
                if path=='/api/email/readiness':return self.send(200,dict(smtp_readiness(),oracle_supported_sites=SUPPORTED_SITES,oracle_target_sites=20,oracle_default_enabled=False))
                if path=='/api/email/audits' or path.startswith('/api/email/audits/'):
                    try:
                        query=parse_qs(urlsplit(self.path).query)
                        subject_id=query['subject_id'][0]
                        if path=='/api/email/audits':return self.send(200,email_audits.list(subject_id))
                        parts=path.split('/')
                        if len(parts) not in (5,6) or (len(parts)==6 and parts[5]!='csv'):
                            return self.send(404,{'error':'Unknown email audit route'})
                        record=email_audits.get(parts[4],subject_id)
                        if len(parts)==6:return self.send(200,audit_csv(record,query.get('channel',[''])[0]),'text/csv; charset=utf-8')
                        return self.send(200,record)
                    except PermissionError as exc:return self.send(403,{'error':str(exc)})
                    except FileNotFoundError as exc:return self.send(404,{'error':str(exc)})
                    except (KeyError,ValueError) as exc:return self.send(400,{'error':str(exc)})
                if path=='/api/email/verified':
                    try:
                        subject_id=parse_qs(urlsplit(self.path).query)['subject_id'][0]
                        return self.send(200,EmailVerifier(store).list_verified(subject_id))
                    except (KeyError,PermissionError,ValueError) as exc:return self.send(400,{'error':str(exc)})
                if path=='/api/expansions':
                    query=parse_qs(urlsplit(self.path).query)
                    try:
                        subject_id=query['subject_id'][0];seed=query['node_url'][0]
                        store.authorize(subject_id,'offline')
                        return self.send(200,store.expansions(subject_id,seed))
                    except (KeyError,PermissionError,ValueError) as exc:
                        return self.send(400,{'error':str(exc)})
                if path == "/api/runs":
                    return self.send(200, store.runs())
                if path == '/api/active-scan':
                    with lock:
                        active = next((dict(run_id=run_id, result=result) for run_id, result in jobs.items()
                                       if result.get('state') == 'loading'), None)
                    return self.send(200, active or {})
                if path == '/api/interrupted-scans':
                    return self.send(200,store.interrupted_runs())
                if path == '/api/pending-review':
                    pending=next((r for r in store.runs() if r.get('state')=='awaiting-review'),None)
                    return self.send(200,dict(store.run(pending['id']),run_id=pending['id']) if pending else {})
                if path.startswith("/api/runs/"):
                    parts = path.split('/')
                    run_id = parts[3]
                    with lock:
                        result = jobs.get(run_id)
                    result = result or store.run(run_id)
                    if len(parts) == 6 and parts[4] == 'receipts' and result:
                        try:
                            return self.send(200, receipt_view(store, cache, result, parts[5]))
                        except PermissionError as exc:
                            return self.send(403, {'error': str(exc)})
                        except FileNotFoundError as exc:
                            return self.send(404, {'error': str(exc)})
                        except (ValueError, OSError) as exc:
                            return self.send(409, {'error': str(exc)})
                    if len(parts) != 4:
                        return self.send(404, {'error':'Unknown investigation route'})
                    return self.send(200 if result else 404, dict(result, run_id=run_id) if result else {"error": "Run does not exist"})
                return self.send(404, {"error": "Unknown API route"})
            filename = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}.get(path)
            if not filename:
                return self.send(404, "Not found", "text/plain")
            mime = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8"}
            return self.send(200, (static / filename).read_bytes(), mime[filename.rsplit(".", 1)[-1]])

        def do_POST(self):
            if not self.valid_host() or not secrets.compare_digest(self.headers.get("X-Session-Token", ""), token):
                return self.send(403, {"error": "Local session required"})
            origin = self.headers.get("Origin")
            if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
                return self.send(403, {"error": "Cross-origin action refused"})
            if self.path not in ("/api/scans", "/api/enroll",'/api/ownership','/api/account-confirmation','/api/email/request-code','/api/email/verify-code','/api/email/audits'):
                return self.send(404, {"error": "Unknown API route"})
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self.send(415, {"error": "JSON required"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= (16384 if self.path=='/api/scans' else 4096):
                    raise ValueError("Invalid request size")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError('A JSON object is required')
                if self.path=='/api/account-confirmation':
                    run_id=data['run_id']
                    if not isinstance(run_id,str):raise ValueError('Choose a saved investigation')
                    with lock:
                        if jobs.get(run_id,{}).get('state')=='loading':
                            return self.send(409,{'error':'Wait for this investigation to finish'})
                        result=(store.review_account(run_id,data['account_url'],data['decision']) if 'decision' in data
                                else store.confirm_account(run_id,data['account_url'],data.get('confirmed')))
                        if run_id in jobs:jobs[run_id]=result
                    return self.send(200,result)
                if self.path=='/api/email/request-code':
                    return self.send(202,EmailVerifier(store).issue(data['subject_id'],data['email'],data.get('confirm_own_email')))
                if self.path=='/api/email/verify-code':
                    return self.send(200,EmailVerifier(store).verify(data['subject_id'],data['challenge_id'],data.get('code')))
                if self.path=='/api/email/audits':
                    with lock:
                        if email_audits.active() or any(r.get('state')=='loading' for r in jobs.values()):
                            return self.send(409,{'error':'An investigation is already running'})
                        audit_id=email_audits.start(data)
                    return self.send(202,{'audit_id':audit_id})
                if self.path=='/api/ownership':
                    record=store.confirm_ownership(data['subject_id'],data.get('self_owned'))
                    return self.send(200,{'id':record['id'],'operator_is_subject':True,'ownership_confirmed_at':record['ownership_confirmed_at']})
                if self.path == "/api/enroll":
                    if data.get("consent_confirmed") is not True:
                        raise PermissionError("Operator must confirm consent before intake")
                    subject = "self-" + uuid.uuid4().hex[:10]
                    if data.get("consent_sha256"):
                        record = store.enroll_digest(subject, data["name"], data["context"],
                            data["consent_sha256"], "browser-local:" + data["consent_filename"],
                            data.get("adult") is True, data["consent_at"], seed_profiles=data.get("seed_profiles", []),self_owned=data.get('self_owned') is True)
                    else:
                        record = store.confirm(subject, data["name"], data["context"], True,
                            data.get("adult") is True, data.get("consent_at"), data.get("seed_profiles", []),self_owned=data.get('self_owned') is True)
                    return self.send(201, {"id": record["id"], "name": record["name"]})
                subject_id, mode = data["subject_id"], data.get("mode", "offline")
                if mode not in ('live','offline'):
                    raise ValueError('Source mode must be live or offline')
                authorized = store.authorize(subject_id, mode)
                occupation=data.get('occupation',authorized['context'].get('occupation',''))
                if not isinstance(occupation,str) or len(occupation)>150:
                    raise ValueError('Provide a short occupation or role')
                if mode=='live' and not authorized.get('synthetic') and not authorized.get('seed_profiles') and not identifier_seed(authorized['context']):
                    if not occupation.strip() or not any(authorized['context'].get(k,'').strip() for k in ('city','college','employer')):
                        raise ValueError('Before searching a name, provide the person\'s occupation plus city, college or employer, or start from an owned profile URL')
                review_id=data.get('review_of')
                expansion_source=None
                expansion_id=data.get('deep_dive_of')
                expansion_seed=data.get('node_url')
                if expansion_id:
                    if review_id or data.get('restart_of') or data.get('approved_urls'):
                        raise ValueError('Deep dive, restart and shortlist approval are separate actions')
                    expansion_source=store.run(expansion_id)
                    if expansion_source:expansion_source=dict(expansion_source,run_id=expansion_id)
                    validate_expansion(expansion_source,authorized,mode,expansion_seed,data.get('confirm_own_profile'))
                    if data.get('contact_id'):
                        from .public_expansion import contact_selection
                        contact_selection(expansion_source,expansion_seed,data['contact_id'])
                    if occupation.strip()!=expansion_source.get('subject_context',{}).get('occupation',''):
                        raise ValueError('Your role changed; create a new investigation before a deep dive')
                review=None
                approved=data.get('approved_urls',[])
                if not isinstance(approved,list) or len(approved)>45:
                    raise ValueError('Provide a list of at most 45 profiles from the saved shortlist')
                if review_id:
                    review=store.run(review_id)
                    if not review or review.get('state')!='awaiting-review' or review.get('subject_id')!=subject_id or review.get('mode')!=mode:
                        raise ValueError('Select profiles from a waiting review for this subject and mode')
                    if review.get('consent_sha256')!=authorized['consent_sha256']:
                        raise PermissionError('Consent record changed; create a new shortlist')
                    pending={n['url'] for n in review['graph']['nodes'] if n.get('operator_decision')=='needs_review'}
                    if not isinstance(approved,list) or not all(isinstance(url,str) and url in pending for url in approved):
                        raise ValueError('Approval contains a profile outside the saved shortlist')
                    if occupation.strip()!=review.get('subject_context',{}).get('occupation',''):
                        raise ValueError('The subject brief changed; create a new shortlist before selecting profiles')
                    for key in ('occupation','city','college','employer'):
                        value=authorized['context'].get(key,'')
                        if value and words(value)!=words(review.get('subject_context',{}).get(key,'')):
                            raise ValueError('The subject brief changed; create a new shortlist before selecting profiles')
                elif approved:
                    raise ValueError('Profile approvals require a saved shortlist')
                restart_of=data.get('restart_of')
                if restart_of:
                    if review_id:raise ValueError('Restart and shortlist approval are separate actions')
                    previous=store.run(restart_of)
                    if not previous or previous.get('state')!='interrupted' or previous['subject_id']!=subject_id or previous.get('mode')!=mode:
                        raise ValueError('Restart must reference an interrupted run with the same subject and mode')
                    if previous.get('expansion'):
                        expansion_seed=previous['expansion']['seed_url']
                        expansion_id=restart_of
                        expansion_source=dict(previous,run_id=restart_of)
                        if previous.get('consent_sha256') is None:
                            expansion_id=previous['expansion']['parent_run_id']
                            parent=store.run(expansion_id)
                            expansion_source=dict(parent,run_id=expansion_id) if parent else None
                        validate_expansion(expansion_source,authorized,mode,expansion_seed,
                            previous['expansion'].get('operator_confirmed_subject_profile') is True or
                            previous['expansion'].get('operator_confirmed_profile_ownership') is True)
                        if occupation.strip()!=expansion_source.get('subject_context',{}).get('occupation',''):
                            raise ValueError('Your role changed; create a new investigation before restarting this deep dive')
                review_only=False
                fixture_cache = Path(__file__).parent.parent / "fixtures" / "synthetic"
                active_cache = fixture_cache if authorized.get("synthetic") and mode == "offline" and fixture_cache.exists() else cache
                run_id = uuid.uuid4().hex[:16]
                selected_profile=data.get('scan_profile')
                limits=scan_limits(selected_profile,identifier=bool(identifier_seed(authorized['context'])))
                request_budget=150 if expansion_source else review_request_budget(review,approved) if review else limits['requests']
                if review:
                    selected_profile=review.get('scan_profile','quick')
                    limits=dict(review.get('limits') or limits,requests=request_budget)
                elif expansion_source:
                    selected_profile='quick'
                    limits=scan_limits(selected_profile,budget=request_budget)
                with lock:
                    if email_audits.active() or any(r.get("state") == "loading" for r in jobs.values()):
                        return self.send(409, {"error": "An investigation is already running"})
                    initial=dict(state='loading',subject_id=subject_id,subject_name=authorized['name'],mode=mode,
                                 run_id=run_id,restart_of=restart_of,graph=dict(nodes=[],edges=[]),events=[],scan_profile=selected_profile or limits['profile'],limits=limits)
                    if review is not None:
                        initial.update(graph=review.get('graph',{'nodes':[],'edges':[]}),
                                       events=review.get('events',[]),http_attempts=review.get('http_attempts',[]),
                                       evidence_pages=review.get('evidence_pages',[]),
                                       subject_context=review.get('subject_context',{}),review_of=review_id,
                                       stage='Starting selected profiles from saved evidence')
                    if expansion_source:
                        initial.update(graph=expansion_source['graph'],events=expansion_source.get('events',[]),
                            subject_context=authorized['context'],synthetic=authorized.get('synthetic',False),
                            expansion=dict(id=run_id,run_id=run_id,seed_url=expansion_seed,parent_run_id=expansion_id,state='loading',started_at=now(),request_budget=request_budget,operator_confirmed_profile_ownership=authorized.get('operator_is_subject') is True,operator_confirmed_subject_profile=True),
                            expansion_history=expansion_source.get('expansion_history',[]),stage='Starting a fresh-budget deep dive')
                    store.save_run(run_id,subject_id,initial)
                    jobs[run_id] = initial
                    if review is not None:
                        reviewed=dict(review,state='reviewed',reviewed_by=run_id,approved_urls=approved,
                            stage='Profile choices recorded; continued in another investigation',
                            warning='Historical shortlist; profile decisions were recorded in investigation '+run_id)
                        store.save_run(review_id,subject_id,reviewed)
                        jobs[review_id]=reviewed
                def progress(result):
                    snapshot=json.loads(json.dumps(dict(result,run_id=run_id,restart_of=restart_of,mode=mode)))
                    set_outcome(snapshot,snapshot['state'])
                    # Publish only committed snapshots, so a browser never sees
                    # progress which would disappear on process interruption.
                    store.save_run(run_id,subject_id,snapshot)
                    with lock:
                        jobs[run_id] = snapshot
                def worker():
                    engine=None
                    try:
                        engine = Engine(store, subject_id, active_cache, mode, progress=progress,
                            budget=request_budget,
                            review_only=review_only,review_from=review,approved_urls=approved,occupation=occupation or None,
                            expansion_from=expansion_source,expansion_seed=expansion_seed,
                            expansion_confirmed=expansion_source is not None,expansion_id=run_id,scan_profile=selected_profile,
                            expansion_contact=data.get('contact_id'))
                        result=engine.run()
                    except Exception as exc:
                        with lock:
                            result = dict(jobs[run_id])
                        if engine is not None:
                            try:result=engine.result(final=True)
                            except Exception:pass  # Scoring failure must not discard transport receipts.
                            result.update(http_attempts=json.loads(json.dumps(engine.net.http_attempts)),
                                events=json.loads(json.dumps(engine.net.events)),
                                requests=engine.prior_requests+engine.net.used,phase_requests=engine.net.used)
                        result.update(state='error', subject_id=subject_id, error=str(exc),
                                      stage='Stopped after an error; collected observations retained')
                    try:
                        progress(result)
                    except Exception as exc:
                        with lock:
                            failure=dict(jobs[run_id])
                            failure.update(state='error',error='Progress persistence failed: '+str(exc),persistence_failed=True)
                            jobs[run_id]=failure
                threading.Thread(target=worker, daemon=True).start()
                return self.send(202, {"run_id": run_id})
            except (ValueError, TypeError, KeyError, PermissionError) as exc:
                return self.send(400, {"error": str(exc)})
            except (sqlite3.Error,OSError) as exc:
                return self.send(503, {'error':'Investigation storage is unavailable: '+str(exc)})

    server = ThreadingHTTPServer((listen, port), Handler)
    print(f"unincognito is serving at http://127.0.0.1:{port} (Ctrl+C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

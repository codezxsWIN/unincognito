from __future__ import annotations

import json
import re
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from .model import canonical, digest, now
from .expansion import set_outcome
from .identity_intake import identifier_seed
from .tenant_db import Database, tenant_id as validate_tenant_id


class Store:
    def __init__(self, directory="data", *, tenant_id=1, database=None):
        self.directory = Path(directory)
        self.tenant_id = validate_tenant_id(tenant_id)
        self.database = database or Database.local(self.directory)
        self.path = Path(self.database.engine.url.database) if self.database.engine.dialect.name == 'sqlite' else None
        if database is None and tenant_id == 1:
            self.database.ensure_operator()
            from .migrate_storage import import_legacy
            legacy = self.directory / 'unincognito.sqlite3'
            if legacy.exists():
                import_legacy(self.database, legacy)
        with self.connect():
            self.directory.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self):
        with self.database.scoped(self.tenant_id) as transaction:
            yield transaction

    @staticmethod
    def _save_subject(db, record):
        db.upsert('subjects', dict(id=record['id'], record=json.dumps(record)))
        db.upsert('consent_records', dict(id=record['id']+':'+record['consent_sha256'],
            subject_id=record['id'], record=json.dumps(record)))

    def enroll(self, subject_id, name, context, consent_path, adult, consent_at, synthetic=False, seed_profiles=(), self_owned=False):
        document = Path(consent_path)
        content = document.read_bytes()
        if not content.strip():
            raise ValueError("Consent document is empty")
        return self.enroll_digest(subject_id, name, context, digest(content), str(document.resolve()), adult, consent_at, synthetic, seed_profiles,self_owned)

    def confirm(self, subject_id, name, context, confirmed, adult, consent_at=None, seed_profiles=(),self_owned=False):
        if confirmed is not True:
            raise PermissionError("Operator must explicitly confirm consent before intake")
        timestamp = consent_at or now()
        statement = json.dumps({"subject_id": subject_id, "name": name, "adult": adult,
                                "consent_at": timestamp, "operator_confirmed_consent": True,"operator_is_subject":self_owned is True}, sort_keys=True)
        return self.enroll_digest(subject_id, name, context, digest(statement.encode()),
                                  "operator-confirmation", adult, timestamp, seed_profiles=seed_profiles,self_owned=self_owned)

    def enroll_digest(self, subject_id, name, context, consent_hash, consent_reference, adult, consent_at, synthetic=False, seed_profiles=(),self_owned=False):
        if not isinstance(consent_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", consent_hash) or not consent_reference:
            raise ValueError("A valid consent SHA-256 and consent reference are required")
        if adult is not True:
            raise ValueError("Adult attestation is required")
        if not isinstance(name, str) or not isinstance(subject_id, str) or not name.strip() or not subject_id.strip():
            raise ValueError("Subject ID and name are required")
        if len(name) > 200 or len(subject_id) > 100:
            raise ValueError("Subject name or ID is too long")
        if not isinstance(context, dict) or not all(isinstance(k, str) and isinstance(v, str) and len(v) <= 300 for k, v in context.items()):
            raise ValueError("Context must be a JSON object with text values")
        identifier_seed(context)
        if not isinstance(seed_profiles, (tuple, list)) or len(seed_profiles) > 3:
            raise ValueError("At most three owned seed profile URLs may be supplied")
        originals=[]
        for url in seed_profiles:
            if not isinstance(url,str):
                raise ValueError('Seed profiles must be public HTTP(S) URLs')
            canonical(url)  # Validate; identity normalization must not rewrite intake.
            if url.strip() not in originals:
                originals.append(url.strip())
        seed_profiles=originals
        if set(context) - {"college", "city", "employer", "occupation", "graduation_year", "age_band", "seed_email", "seed_username"}:
            raise ValueError("Unknown identity context field")
        if "age_band" in context and context["age_band"] not in {"18-24", "25-34", "35-44", "45-54", "55+"}:
            raise ValueError("Use an adult age band: 18-24, 25-34, 35-44, 45-54, 55+")
        timestamp = datetime.fromisoformat(consent_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None or timestamp > datetime.now(timezone.utc):
            raise ValueError("Consent time must include a timezone and cannot be in the future")
        record = dict(id=subject_id, name=name.strip(), context=context, adult=True,
                      consent_at=timestamp.isoformat(), consent_sha256=consent_hash,
                      consent_reference=consent_reference, revoked_at=None, synthetic=synthetic,
                      consent_method="operator-confirmation" if consent_reference == "operator-confirmation" else "document-hash",
                      seed_profiles=seed_profiles,operator_is_subject=self_owned is True,
                      ownership_confirmed_at=timestamp.isoformat() if self_owned is True else None)
        with self.connect() as db:
            self._save_subject(db, record)
        return record

    def subject(self, subject_id):
        with self.connect() as db:
            row = db.select('subjects', ['record'], {'id': subject_id}).fetchone()
        if not row:
            raise PermissionError("No consent record exists for this subject")
        return json.loads(row[0])

    def authorize(self, subject_id, mode):
        s = self.subject(subject_id)
        if not s.get("consent_sha256") or not s.get("consent_at") or not s.get("adult") or s.get("revoked_at"):
            raise PermissionError("Scan refused: absent, revoked, or invalid adult consent")
        if s.get("synthetic") and mode != "offline":
            raise PermissionError("Synthetic enrollment cannot authorize live requests")
        return s

    def confirm_ownership(self,subject_id,confirmed):
        if confirmed is not True:raise PermissionError('Explicit confirmation that this identity is yours is required')
        record=self.authorize(subject_id,'offline')
        if record.get('synthetic'):raise PermissionError('Synthetic records cannot be converted into live identities')
        record.update(operator_is_subject=True,ownership_confirmed_at=now())
        statement=json.dumps({'subject_id':subject_id,'operator_is_subject':True,
            'confirmed_at':record['ownership_confirmed_at'],'consent_sha256':record['consent_sha256']},sort_keys=True)
        record['ownership_sha256']=digest(statement.encode())
        with self.connect() as db:self._save_subject(db,record)
        return record

    def revoke(self, subject_id):
        record = self.subject(subject_id)
        record["revoked_at"] = now()
        with self.connect() as db:
            self._save_subject(db, record)

    def subjects(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.select('subjects', ['record'], order_by=['id'])]

    def save_run(self, run_id, subject_id, result):
        with self.connect() as db:
            db.upsert('investigations', dict(id=run_id, subject_id=subject_id,
                created_at=now(), result=json.dumps(result)), update=['result'])
            db.save_projection(run_id,result)
            self._record_expansion(db,run_id,subject_id,result)

    @staticmethod
    def _record_expansion(db,run_id,subject_id,result):
        expansion=result.get('expansion')
        if not expansion:return
        if expansion.get('id')!=run_id:raise ValueError('Expansion ID must match the saved investigation ID')
        summary=dict(expansion,run_id=run_id,state=result['state'])
        db.upsert('expansions', dict(run_id=run_id,subject_id=subject_id,seed_url=expansion['seed_url'],
            started_at=expansion.get('started_at') or now(),summary=json.dumps(summary)), update=['summary'])

    def expansions(self,subject_id,seed_url):
        canonical(seed_url)
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.select('expansions', ['summary'],
                {'subject_id':subject_id,'seed_url':seed_url},order_by=['-started_at','-run_id'])]

    def interrupt_pending_runs(self):
        """Called only by the exclusive server owner after process startup."""
        changed=[]
        with self.connect() as db:
            for run_id,raw in db.select('investigations', ['id','result']).fetchall():
                result=json.loads(raw)
                if result.get('state')!='loading':
                    continue
                result.update(state='interrupted',interrupted_at=now(),
                    stage='Interrupted by server shutdown or process exit',
                    warning='The previous process stopped before this investigation finished. Saved observations are retained; restart from saved inputs to search again.')
                set_outcome(result,'interrupted')
                db.update('investigations', {'result':json.dumps(result)}, {'id':run_id})
                db.save_projection(run_id,result)
                self._record_expansion(db,run_id,result['subject_id'],result)
                changed.append(run_id)
        return changed

    def interrupted_runs(self):
        with self.connect() as db:
            records=db.select('investigations', ['id','result'], order_by=['-created_at']).fetchall()
        parsed=[dict(json.loads(raw),run_id=run_id) for run_id,raw in records]
        restarted={r.get('restart_of') for r in parsed if r.get('restart_of')}
        return [r for r in parsed if r.get('state')=='interrupted' and r['run_id'] not in restarted][:20]

    def run(self, run_id):
        with self.connect() as db:
            row = db.select('investigations', ['result'], {'id':run_id}).fetchone()
        return json.loads(row[0]) if row else None

    def export_run(self,run_id,operator_id,*,format='json',table='evidence',query=''):
        """Serialize an authorized download and its audit receipt atomically."""
        from . import audit
        with self.connect() as db:
            actor=db.select('operators',filters={'id':operator_id}).mappings().first()
            if not actor or not actor['verified_at']:raise PermissionError('Verified operator required')
            row=db.select('investigations',filters={'id':run_id}).mappings().first()
            if not row:return None
            result=json.loads(row['result'])
            # The persisted FK is authoritative even when output subject_id is anonymized.
            subject=self.authorize(row['subject_id'],result.get('mode','live'))
            if result.get('consent_sha256') and result['consent_sha256']!=subject['consent_sha256']:
                raise PermissionError('Investigation consent has changed')
            if format=='json':content=json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8')
            elif format=='csv':
                from .findings import csv_download
                content=csv_download(result,table,query)
            else:raise ValueError('Export format must be json or csv')
            audit.record(db,operator_id,'export_downloaded',audit.reference('investigation',run_id),
                         metadata={'export_format':format,'count':len(content)})
            return content

    def confirm_account(self, run_id, account_url, confirmed):
        """Append an operator statement without changing machine evidence or scores."""
        if type(confirmed) is not bool:
            raise ValueError('Choose confirm or withdraw explicitly')
        return self.review_account(run_id, account_url, 'confirmed' if confirmed else 'withdrawn')

    def review_account(self, run_id, account_url, decision):
        from .account_review import reviewable
        if decision not in ('confirmed', 'rejected', 'withdrawn'):
            raise ValueError('Choose confirmed, rejected or withdrawn')
        if not isinstance(account_url,str):
            raise ValueError('Choose an account from the saved investigation')
        target=canonical(account_url)
        with self.connect() as db:
            row=db.select('investigations', ['result'], {'id':run_id}).fetchone()
            if not row:raise ValueError('Saved investigation not found')
            result=json.loads(row[0])
            if result.get('state')=='loading':raise ValueError('Wait for this investigation to finish')
            subject=self.authorize(result['subject_id'],result['mode'])
            if result.get('consent_sha256')!=subject['consent_sha256']:
                raise PermissionError('Consent changed; create a new investigation')
            nodes=result.get('graph',{}).get('nodes',[])
            node=next((n for n in nodes if n.get('url')==account_url),None)
            if node is None:
                node=next((n for n in nodes if n.get('url','').startswith(('https://','http://'))
                           and canonical(n['url'])==target),None)
            if not reviewable(node):
                raise ValueError('Choose a profile in this saved investigation')
            target=node['url']
            result.setdefault('operator_confirmations',[]).append(dict(
                type='operator_account_confirmation',subject_id=subject['id'],run_id=run_id,
                account_url=target,confirmed=decision=='confirmed',decision=decision,
                confirmed_at=now(),consent_sha256=subject['consent_sha256'],channel='local_operator_review',
                statement={'confirmed':'The operator confirms this account belongs to the subject.',
                           'rejected':'The operator rejected this connection: this account is not the subject.',
                           'withdrawn':'The operator cleared the account review decision.'}[decision],adds_machine_evidence=False))
            db.update('investigations', {'result':json.dumps(result)}, {'id':run_id})
            db.save_projection(run_id,result)
        return dict(result,run_id=run_id)

    def prior_account_confirmations(self,subject_id,consent_sha256,mode,limit=100):
        """Reuse the latest scoped operator decision without importing old evidence."""
        subject=self.authorize(subject_id,mode)
        if subject['consent_sha256']!=consent_sha256:
            raise PermissionError('Consent changed; previous account decisions are unavailable')
        with self.connect() as db:
            records=db.select('investigations', ['id','result'], {'subject_id':subject_id},
                order_by=['-created_at'],limit=limit).fetchall()
        latest={}
        for run_id,raw in records:
            try:result=json.loads(raw)
            except (TypeError,ValueError):continue
            if (not isinstance(result,dict) or result.get('subject_id')!=subject_id
                or result.get('consent_sha256')!=consent_sha256 or result.get('mode')!=mode):continue
            for item in result.get('operator_confirmations',[]):
                if (not isinstance(item,dict) or item.get('type')!='operator_account_confirmation'
                    or item.get('subject_id')!=subject_id or item.get('adds_machine_evidence') is not False):continue
                if item.get('consent_sha256'):
                    if item['consent_sha256']!=consent_sha256:continue
                elif item.get('run_id')!=run_id:continue
                confirmed=item.get('confirmed',item.get('decision')!='withdrawn')
                if type(confirmed) is not bool:continue
                try:
                    account=canonical(item['account_url'])
                    stamp=datetime.fromisoformat(item['confirmed_at'].replace('Z','+00:00'))
                    if stamp.utcoffset() is None:continue
                except (KeyError,TypeError,ValueError,AttributeError):continue
                key=(stamp.astimezone(timezone.utc),not confirmed)
                if account not in latest or key>latest[account][0]:
                    latest[account]=(key,dict(item,account_url=account,confirmed=confirmed,consent_sha256=consent_sha256))
        return [entry[1] for account,entry in sorted(latest.items())]

    def prior_namesake_profile_urls(self, subject_id, consent_sha256, mode, limit=50):
        """Return previously observed namesake URLs as hints, never as current evidence."""
        subject=self.authorize(subject_id,mode)
        if subject.get('consent_sha256')!=consent_sha256:
            raise PermissionError('Consent changed; previous profile hints are unavailable')
        with self.connect() as db:
            records=db.select('investigations', ['result'], {'subject_id':subject_id},
                order_by=['-created_at'],limit=limit).fetchall()
        seen=set();hints=[]
        for (raw,) in records:
            try:result=json.loads(raw)
            except (TypeError,ValueError):continue
            if (not isinstance(result,dict) or result.get('subject_id')!=subject_id or
                result.get('consent_sha256')!=consent_sha256 or result.get('mode')!=mode or
                result.get('state') in (None,'loading','error')):continue
            graph=result.get('graph')
            if not isinstance(graph,dict) or not isinstance(graph.get('nodes'),list):continue
            for node in graph['nodes']:
                if not isinstance(node,dict) or node.get('provided_seed') or node.get('platform') in ('web',None):continue
                url=node.get('url')
                if not isinstance(url,str) or url in seen:continue
                seen.add(url)
                if node.get('operator_decision')=='excluded' or node.get('namesake_status')!='possible_namesake':continue
                if node.get('state')!='ok' or not isinstance(node.get('observed_urls'),list):continue
                for observed in node['observed_urls']:
                    try:
                        if canonical(observed)!=url:continue
                    except (TypeError,ValueError):continue
                    facts=node.get('facts',[])
                    if not isinstance(facts,list) or not any(isinstance(f,dict) and f.get('field')=='name' and
                        f.get('source_url') and re.fullmatch(r'[0-9a-f]{64}',str(f.get('source_hash',''))) for f in facts):continue
                    hints.append(observed);break
        return hints

    def prior_observed_web_urls(self, subject_id, consent_sha256, mode, host=None, limit=50):
        """Return prior observed URLs as fetch hints, not current evidence or ownership."""
        from urllib.parse import urlsplit
        if host is not None and (not isinstance(host,str) or not re.fullmatch(r'[a-z0-9.-]+',host)):
            raise ValueError('Expected a hostname')
        with self.connect() as db:
            records=db.select('investigations', ['id','result'], {'subject_id':subject_id},
                order_by=['-created_at'],limit=limit).fetchall()
        found={}
        for run_id,raw in records:
            try:result=json.loads(raw)
            except (TypeError,ValueError):continue
            if (not isinstance(result,dict) or result.get('subject_id')!=subject_id or
                result.get('consent_sha256')!=consent_sha256 or result.get('mode')!=mode or
                result.get('state') in (None,'loading','error')):continue
            graph=result.get('graph')
            if not isinstance(graph,dict) or not isinstance(graph.get('nodes'),list):continue
            for node in graph['nodes']:
                if not isinstance(node,dict) or node.get('platform')!='web' or node.get('operator_decision')=='excluded':continue
                observed=node.get('observed_urls')
                evidence=node.get('evidence')
                if not isinstance(observed,list) or not isinstance(evidence,list):continue
                for url in observed:
                    if not isinstance(url,str):continue
                    try:
                        parsed=urlsplit(url)
                        if (parsed.scheme not in ('http','https') or not parsed.hostname or (host is not None and parsed.hostname!=host) or parsed.username or parsed.password
                                or parsed.port not in (None,80,443) or canonical(url)!=node.get('url')):continue
                    except (ValueError,TypeError):continue
                    for row in evidence:
                        if (not isinstance(row,dict) or row.get('target')!=node['url'] or
                            not isinstance(row.get('source_url'),str) or not row['source_url'] or
                            not isinstance(row.get('quote'),str) or not row['quote'].strip() or
                            not isinstance(row.get('fetched_at'),str) or not row['fetched_at'].strip() or
                            not re.fullmatch(r'[0-9a-f]{64}',str(row.get('source_hash','')))):continue
                        found.setdefault(url,dict(url=url,prior_run_id=run_id,source_url=row['source_url'],
                                                  source_hash=row['source_hash'],fetched_at=row['fetched_at'],quote=row['quote']))
                        break
        return list(found.values())

    def prior_linked_sources(self, subject_id, consent_sha256, mode, limit=50):
        """Return scheduling hints from this consent's prior sourced crosslinks.

        These hints are not evidence in a new run; a caller must rediscover and
        fetch the source again before adding any current observation.
        """
        with self.connect() as db:
            records = db.select('investigations', ['result'], {'subject_id':subject_id},
                order_by=['-created_at'],limit=limit).fetchall()
        sources=set()
        for (raw,) in records:
            try:result=json.loads(raw)
            except (TypeError, ValueError):continue
            if (not isinstance(result,dict) or result.get('subject_id')!=subject_id or
                result.get('consent_sha256')!=consent_sha256 or result.get('mode')!=mode or
                result.get('state') in (None,'loading','error')):
                continue
            pages=result.get('evidence_pages')
            graph=result.get('graph')
            if not isinstance(pages,list) or not isinstance(graph,dict):continue
            valid_pages={}
            for page in pages:
                if (not isinstance(page,dict) or page.get('kind')!='provider_page_record' or
                    page.get('reader_state')!='ok' or not page.get('published_links')):continue
                url,parent,source_hash=page.get('url'),page.get('parent'),page.get('source_hash')
                if not all(isinstance(x,str) and x for x in (url,parent,source_hash)):continue
                if not re.fullmatch(r'[0-9a-f]{64}',source_hash):continue
                valid_pages[(url,parent)]=source_hash
            edges=graph.get('edges',[])
            if not isinstance(edges,list):continue
            for edge in edges:
                if (not isinstance(edge,dict) or edge.get('mechanism')!='crosslink' or
                    edge.get('observation_type')!='provider_rendered_page' or
                    not isinstance(edge.get('quote'),str) or not edge['quote'].strip() or
                    not isinstance(edge.get('target'),str) or not edge['target'].strip() or
                    not isinstance(edge.get('fetched_at'),str) or not edge['fetched_at'].strip()):continue
                source,parent=edge.get('source_url'),edge.get('parent')
                if not isinstance(source,str) or not isinstance(parent,str):continue
                if (source,parent) in valid_pages and valid_pages[(source,parent)]==edge.get('source_hash'):
                    sources.add((source,parent))
        return sources

    def runs(self):
        with self.connect() as db:
            records=db.select('investigations', ['id','subject_id','created_at','result'],
                order_by=['-created_at'],limit=100).fetchall()
        return [dict(id=r[0],subject_id=r[1],created_at=r[2],
                     **{k:data.get(k) for k in ('state','mode','search_provider','restart_of','expansion')})
                for r in records for data in [json.loads(r[3])]]

    def run_page(self,*,limit=50,before=None):
        from .tenant_db import investigations
        if type(limit) is not int or not 1<=limit<=200:raise ValueError('History limit must be between 1 and 200')
        with self.connect() as db:
            condition=None
            if before:
                previous=db.select('investigations',['id','created_at'],{'id':before}).mappings().first()
                if not previous:raise ValueError('Unknown investigation history cursor')
                c=investigations.c;condition=(c.created_at<previous['created_at'])|((c.created_at==previous['created_at'])&(c.id<previous['id']))
            rows=db.select('investigations',['id','subject_id','created_at','result'],order_by=['-created_at','-id'],limit=limit+1,where=condition).mappings().all()
            records=[]
            for row in rows[:limit]:
                result=json.loads(row['result']);records.append(dict(id=row['id'],subject_id=row['subject_id'],created_at=row['created_at'],
                    **{key:result.get(key) for key in ('state','mode','search_provider','restart_of','expansion')}))
            return dict(investigations=records,next_cursor=rows[limit-1]['id'] if len(rows)>limit else None)

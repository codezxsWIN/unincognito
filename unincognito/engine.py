from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import asdict, replace, fields
import asyncio
import heapq
import json
import re
import time
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, unquote
from .model import Candidate, Evidence, MECHANISMS, canonical, digest, graph_dict, identity, now, score
from .net import Transport, run_sync
from .providers import Providers, keybase_url
from .proofs import active_kids, verify_binding
from .connections import audit_connections, add_identifier_nodes
from . import __version__
from .public_reader import medium_byline, public_url
from .expansion import validate_expansion,restore_nodes,snapshot_hash
from .archive_fallback import archive_fallback


def words(value):
    return re.findall(r"[^\W_]+", value.casefold(), re.UNICODE)


def contains(text, value):
    wanted = words(value)
    haystack = " " + " ".join(words(text)) + " "
    return bool(wanted) and (" " + " ".join(wanted) + " ") in haystack


def handle_distance(handle, seed):
    """Normalized Levenshtein distance; never alter the handle used for probes."""
    a,b=handle.casefold(),seed.casefold()
    previous=list(range(len(b)+1))
    for i,ca in enumerate(a,1):
        current=[i]
        for j,cb in enumerate(b,1):
            current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(ca!=cb)))
        previous=current
    return previous[-1]/max(len(a),len(b),1)

def wave_source(node, nodes=None):
    """Rank the strongest recorded discovery source without asserting identity."""
    choices=[]
    for e in node.evidence:
        source=e.source_url.casefold()
        if nodes and e.parent in nodes and nodes[e.parent].platform=='web':
            choices.append((0,'personal_domain'))
        elif e.observation_type in ('search_provider_record','native_platform_search'):
            choices.append((3,'search_result'))
        elif 'comment' in source:
            choices.append((2,'comment'))
        elif '/posts/' in source or '/post/' in source:
            choices.append((1,'post'))
        else:
            choices.append((0,'profile_page'))
    return min(choices,default=(3,'search_result'))


def handle_search_match(handle, item):
    """Classify a literal search hit without claiming the target is owned.

    A registered profile may use a separator-delimited variant of the searched
    handle. Inspect the returned URL itself rather than guessing a profile
    from a title, snippet, article, or domain containing the same letters.
    """
    reference = unquote(' '.join(str(item.get(k) or '') for k in ('url', 'title', 'description')))
    if re.search(r'(?<![\w.-])' + re.escape(handle) + r'(?![\w.-])', reference, re.IGNORECASE):
        return 'exact'
    from .platform_registry import identify_profile
    try:
        match = identify_profile(item.get('url', ''))
    except (TypeError, ValueError):
        return None
    if not match:
        return None
    platform, observed = match
    if platform.options.get('identifier_kind', 'handle') not in ('handle', 'profile_slug'):
        return None
    prefix = handle.casefold()
    observed = observed.casefold()
    if observed.startswith(prefix) and re.fullmatch(r'[._-][a-z0-9][a-z0-9._-]{0,63}', observed[len(prefix):]):
        return 'variant'
    return None


def focal_profile_record(node, record):
    """Bind a reader's root record to the actual requested profile URL."""
    if not isinstance(record, dict) or record.get('parent_url') is not None:
        return False
    requested, returned = public_url(node.fetch_url), public_url(record.get('url'))
    if not requested or not returned:
        return False
    a, b = urlsplit(requested), urlsplit(returned)
    return (a.hostname.removeprefix('www.') == b.hostname.removeprefix('www.') and
            a.path == b.path and a.query == b.query and
            (a.scheme == b.scheme or (a.scheme == 'http' and b.scheme == 'https')))


class Engine:
    def __init__(self, store, subject_id, cache, mode="live", disabled=(), budget=None,
                 max_nodes=45, max_hops=4, progress=None, review_only=None, review_from=None, approved_urls=(), occupation=None,
                 expansion_from=None,expansion_seed=None,expansion_confirmed=False,expansion_id=None,scan_profile=None,expansion_contact=None,
                 use_prior_hints=None,hibp_key=None,anonymize=False,credentials=None,search_provider=None,before_request=None,write_guard=None):
        self.store, self.subject_id, self.mode = store, subject_id, mode
        # Authorize before transport creation, search, cache replay, or any provider call.
        self.subject = store.authorize(subject_id, mode)
        from .anonymize import Anonymizer
        self.anonymizer = Anonymizer(self.subject["name"]) if anonymize else None
        if use_prior_hints is None:
            use_prior_hints=(review_from or expansion_from or {}).get('use_prior_hints',True)
        if not isinstance(use_prior_hints,bool):raise ValueError('Prior-hint policy must be a boolean')
        self.use_prior_hints=use_prior_hints
        if expansion_from is not None:
            if review_from is not None:raise ValueError('A deep dive and shortlist continuation are separate actions')
        if occupation is not None:
            if not isinstance(occupation,str) or len(occupation)>150:
                raise ValueError('Occupation must be text, at most 150 characters')
            self.subject=dict(self.subject,context=dict(self.subject['context'],occupation=occupation.strip()))
        if expansion_from is not None:
            validate_expansion(expansion_from,self.subject,mode,expansion_seed,expansion_confirmed)
        if expansion_contact:
            from .public_expansion import contact_selection
            contact_selection(expansion_from or {}, expansion_seed, expansion_contact)
        self.expansion_contact=expansion_contact
        from .identity_intake import identifier_seed
        self.identifier_seed=identifier_seed(self.subject['context'])
        from .email_discovery import EmailPrivacy
        self.email_privacy = EmailPrivacy(self.identifier_seed[1]) if self.identifier_seed and self.identifier_seed[1] else None
        if credentials is not None and hibp_key is not None:
            raise ValueError('Tenant scans must obtain HIBP credentials from tenant settings')
        self._email_hibp_key = credentials.get('HIBP_API_KEY','') if credentials is not None else hibp_key
        self.email_discovery_evidence = []
        self.public_web_state = None
        self.email_handle_nodes = {}
        if self.email_privacy:
            if review_from:review_from = self.email_privacy.restore(review_from)
            if expansion_from:expansion_from = self.email_privacy.restore(expansion_from)
        from .scan_limits import scan_limits
        limits=scan_limits(scan_profile,identifier=bool(self.identifier_seed),budget=budget)
        self.scan_profile=limits['profile'];self.time_limit=limits['seconds'];self.max_waves=limits['waves']
        budget=limits['requests']
        self.expand_readable=bool(self.identifier_seed) and review_from is None and expansion_from is None
        self.email_channels=[];self.expansion_queue=[];self.deferred_leads=[]
        self.public_email_addresses_checked=set()
        if self.expand_readable:max_nodes=max(max_nodes,200);max_hops=min(max_hops,3)
        if mode=='live' and not self.subject.get('seed_profiles') and not self.identifier_seed:
            context=self.subject['context']
            if not context.get('occupation','').strip() or not any(context.get(key,'').strip() for key in ('city','college','employer')):
                raise ValueError('Clarify the subject occupation plus city, college or employer before a live name search, or provide an owned profile URL')
        self.review_only=False if review_only is None else review_only
        self.review_flow=self.review_only or review_from is not None
        self.resuming_review=review_from is not None
        self.review_of=(review_from or {}).get('run_id')
        self.prior_requests=0
        self.operator_selection_count=None
        self.request_limit=budget
        self.search_limit=min(100,self.request_limit)
        self.net = Transport(cache, mode, budget, authorize=lambda: store.authorize(subject_id, mode),time_limit=self.time_limit,credentials=credentials,before_request=before_request,
                             **({'write_guard':write_guard} if write_guard is not None else {}))
        if self.anonymizer:
            self.net.output_redactor = self.anonymizer.redact
        if self.email_privacy:
            self.net.record_redactor = self.email_privacy.redact
            self.net.record_restore = self.email_privacy.restore
        self.providers = Providers(self.net, search_provider=(search_provider or
            ('tavily' if credentials is not None else "brave" if self.subject.get("synthetic") else None)))
        self.disabled = set(disabled)
        if self.disabled - set(MECHANISMS):
            raise ValueError("Unknown disabled mechanism")
        self.root = "subject:" + subject_id
        self.nodes, self.pages, self.queue = {}, {}, []
        self._score_signature=None
        self.queued, self.sequence, self.queries = set(), 0, set()
        self.emails, self.handles, self.domains = set(), set(), set()
        self.handle_waves_complete = False
        self.wave2_queue_ordered = []
        self.wave3_queue_ordered = []
        self.wave3_reason = ''
        self.wave_probe_queue = []
        self.carried_coverage = []
        self._carried_probe_count = 0
        self.wave_stop_reason = ''
        self.hub_profile_content = {}
        self.suppressed_handle_targets = set()
        self.unconfirmed_email_targets = set()
        self.notes, self.failures = [], []
        self.connections = {}
        self.evidence_pages = {}
        self.document_queue = {}
        self.archive_observations = {}
        self._archive_tasks = {}
        self.reader_attempts = set()
        self._prior_linked_sources = None
        self.platform_probes = []
        self.platform_searches = {}
        self.site_search_pause = {}
        self.expansion=None
        self.expansion_history=[]
        self.operator_confirmations=[]
        self.remembered_account_decisions={}
        if use_prior_hints and review_from is None and expansion_from is None:
            self.operator_confirmations=store.prior_account_confirmations(subject_id,self.subject['consent_sha256'],mode)
            self.remembered_account_decisions={item['account_url']:item['confirmed'] for item in self.operator_confirmations}
        self.expansion_ledger=None
        self.max_nodes, self.max_hops = max_nodes, max_hops
        self.progress = progress or (lambda result: None)
        self._next_progress_at=0.0
        self.started = self.net.started
        self.stage = 'Preparing authorized search'
        self.code_hash = digest(b"".join(file.read_bytes() for file in sorted(Path(__file__).parent.glob("*.py"))))
        self.registry_hash=digest(Path(__file__).with_name('platforms.yaml').read_bytes())
        if review_from is not None:
            self.restore_review(review_from,approved_urls)
        if expansion_from is not None:
            self.restore_expansion(expansion_from,expansion_seed,expansion_id)

    def restore_expansion(self,previous,seed,expansion_id):
        import uuid
        self.restore_operator_confirmations(previous)
        # Public graphs contain typed page/contact leads, not Candidate records.
        # Keep the snapshot intact and expand the selected URL in the public path.
        self.public_expansion_from=deepcopy(previous)
        if previous.get('public_web_mode'):
            self.resuming_review=True
            self.review_only=False;self.review_flow=False
            self.expansion_history=deepcopy(previous.get('expansion_history',[]))
            self.expansion=dict(id=expansion_id or uuid.uuid4().hex[:16],seed_url=seed,
                parent_run_id=previous.get('run_id'),parent_snapshot_sha256=snapshot_hash(previous),
                started_at=now(),state='loading',request_budget=self.request_limit,
                new_node_budget=self.max_nodes,additional_hops=self.max_hops,
                previous_run_requests=previous.get('requests',0),operator_confirmed_subject_profile=True)
            return
        self.nodes=restore_nodes(previous['graph'])
        node=self.nodes[seed]
        node.operator_decision='approved'
        node.expanded=False
        self.max_nodes+=len(self.nodes)
        self.max_hops+=node.hop
        self.sequence=1;self.queue=[(0,1,seed)];self.queued={seed}
        self.resuming_review=True  # Start from the selected node, never repeat name discovery.
        self.review_only=False;self.review_flow=False
        self.net.events=deepcopy(previous.get('events',[]))
        for event in self.net.events:event.setdefault('carried_from_run',previous.get('run_id'))
        self._expansion_event_offset=len(self.net.events)
        self.platform_probes=deepcopy(previous.get('platform_probes',[]))
        self.platform_searches=deepcopy(previous.get('platform_searches',{}))
        self.restore_discovery_ledger(previous,fresh_budget=True)
        self._expansion_probe_offset=len(self.platform_probes)
        self._expansion_baseline_urls=set(self.nodes)
        self._expansion_baseline_evidence={e.id for item in self.nodes.values() for e in item.evidence}
        self._expansion_baseline_evidence.update(edge.get('id') for edge in previous['graph'].get('edges',[]))
        self._expansion_baseline_facts={json.dumps(fact,sort_keys=True) for item in self.nodes.values() for fact in item.facts}
        self.evidence_pages={p['url']:deepcopy(p) for p in previous.get('evidence_pages',[])}
        self.document_queue={p['url']:deepcopy(p) for p in previous.get('document_queue',[])}
        for entry in self.document_queue.values():
            entry.setdefault('carried_from_run',previous.get('run_id'))
            if entry['parent']==seed and entry['state'] not in ('ok','absent','reference_only','excluded'):
                entry.update(state='queued',resource_depth=1,reason='Selected profile received a fresh expansion budget')
            elif entry['state'] in ('queued','loading'):
                entry.update(state='not_selected_for_expansion',reason='Fresh expansion starts only from the selected profile')
        self.archive_observations={p['original_url']:deepcopy(p) for p in previous.get('archive_observations',[])}
        for connection in previous.get('connections',[]):
            self.connections[(connection['source_account'],connection['service'],connection['account_id'])]=deepcopy(connection)
        self.expansion_history=deepcopy(previous.get('expansion_history',[]))
        self.expansion=dict(id=expansion_id or uuid.uuid4().hex[:16],seed_url=seed,parent_run_id=previous.get('run_id'),
            parent_snapshot_sha256=snapshot_hash(previous),started_at=now(),state='loading',
            request_budget=self.request_limit,new_node_budget=self.max_nodes-len(self.nodes),
            additional_hops=self.max_hops-node.hop,previous_run_requests=previous.get('requests',0),
            operator_confirmed_profile_ownership=self.subject.get('operator_is_subject') is True,
            operator_confirmed_subject_profile=True)
        self.expansion_ledger=dict(seed_discovery_evidence=deepcopy([edge for edge in previous['graph'].get('edges',[]) if edge.get('target')==seed]),
            seed_discovery_facts=deepcopy(node.facts))
        self.stage='Deep dive: inspecting your selected profile'

    def restore_review(self,previous,approved_urls):
        if previous.get('state')!='awaiting-review' or previous.get('subject_id')!=self.subject_id or previous.get('mode')!=self.mode:
            raise ValueError('Approval must reference a waiting review for this subject and mode')
        if previous.get('consent_sha256')!=self.subject['consent_sha256']:
            raise PermissionError('Consent record changed; create a new shortlist')
        self.restore_operator_confirmations(previous)
        old_context=previous.get('subject_context',self.subject['context'])
        for key in ('occupation','city','college','employer'):
            current_value=self.subject['context'].get(key,'')
            if current_value and words(current_value)!=words(old_context.get(key,'')):
                raise ValueError('The subject brief changed; create a new shortlist before approving profiles')
        pending={n['url'] for n in previous['graph']['nodes'] if n.get('operator_decision')=='needs_review'}
        if not isinstance(approved_urls,(list,tuple)) or not all(isinstance(url,str) for url in approved_urls):
            raise ValueError('Choose profiles from the saved shortlist')
        chosen=set(approved_urls)
        if not chosen<=pending:
            raise ValueError('Approval contains a profile outside the pending shortlist')
        self.operator_selection_count=len(chosen)
        self.subject=dict(self.subject,context=dict(old_context))
        candidate_fields={f.name for f in fields(Candidate)}
        evidence_fields={f.name for f in fields(Evidence)}
        for raw in previous['graph']['nodes']:
            if raw.get('kind') in ('linked_identifier','email_seed','discovered_handle'):
                continue
            values={key:deepcopy(value) for key,value in raw.items() if key in candidate_fields and key!='evidence'}
            values['evidence']=[Evidence(**{k:deepcopy(v) for k,v in e.items() if k in evidence_fields}) for e in raw['evidence']]
            node=Candidate(**values)
            if node.url in pending:
                node.operator_decision='approved' if node.url in chosen else 'excluded'
                node.expanded=node.url not in chosen
            self.nodes[node.url]=node
            if node.url in chosen:
                self.sequence+=1
                heapq.heappush(self.queue,(0,self.sequence,node.url));self.queued.add(node.url)
        self.evidence_pages={p['url']:deepcopy(p) for p in previous.get('evidence_pages',[])}
        self.document_queue={p['url']:deepcopy(p) for p in previous.get('document_queue',[])}
        self.archive_observations={p['original_url']:deepcopy(p) for p in previous.get('archive_observations',[])}
        self.net.events=deepcopy(previous.get('events',[]))
        for event in self.net.events:
            event.setdefault('carried_from_run',self.review_of)
        self.net.http_attempts=deepcopy(previous.get('http_attempts',[]))
        for attempt in self.net.http_attempts:
            attempt.setdefault('carried_from_run',self.review_of)
        self.prior_requests=previous.get('requests',0)
        original_limit=previous.get('limits',{}).get('requests',self.request_limit)
        if type(original_limit) is not int or not 1<=original_limit<=10000:
            raise ValueError('The saved investigation has an invalid request limit')
        self.request_limit=original_limit
        self.time_limit=previous.get('limits',{}).get('seconds',240)
        if type(self.time_limit) not in (int,float) or not 1<=self.time_limit<=3600:raise ValueError('Invalid saved scan deadline')
        self.net.time_limit=self.time_limit
        self.scan_profile=previous.get('scan_profile','quick')
        for key, attribute, minimum, maximum in (
            ('nodes','max_nodes',1,10000), ('hops','max_hops',0,100),
            ('waves','max_waves',1,3), ('searches','search_limit',0,100)):
            value=previous.get('limits',{}).get(key,getattr(self,attribute))
            if type(value) is not int or not minimum<=value<=maximum:
                raise ValueError('Invalid saved '+key+' limit')
            setattr(self,attribute,value)
        self.email_channels=deepcopy(previous.get('email_channels',[]))
        self.net.budget=max(0,self.request_limit-self.prior_requests)
        active_elapsed=previous.get('elapsed_seconds',0)
        self.started-=active_elapsed;self.net.started-=active_elapsed
        self.queries=set(previous.get('queries',[]))
        self.notes=list(previous.get('notes',[]))
        self.notes.append('Operator approved '+str(len(chosen))+' pending profiles before further requests; approval does not increase identity support')
        for connection in previous.get('connections',[]):
            self.connections[(connection['source_account'],connection['service'],connection['account_id'])]=deepcopy(connection)
        self.failures=deepcopy(previous.get('proof_failures',[]))
        self.reader_attempts=set(previous.get('reader_attempts',[]))
        self.platform_probes=deepcopy(previous.get('platform_probes',[]))
        self.platform_searches=deepcopy(previous.get('platform_searches',{}))
        self.restore_discovery_ledger(previous)
        self.handles=set(previous.get('handled_handles',[
            p['handle'] for p in self.platform_probes if p.get('handle') and
            (p.get('requested') or p.get('http_status',0)>0)]))
        self.handles.difference_update(self.nodes[url].handle for url in chosen)
        self.expansion_history=deepcopy(previous.get('expansion_history',[]))
        self.site_search_pause=deepcopy(previous.get('site_search_pause',{}))

    def restore_discovery_ledger(self,previous,*,fresh_budget=False):
        """Carry observations, not a claim that old probes ran in this phase."""
        self.carried_coverage=deepcopy(previous.get('coverage_matrix',[]))
        for row in self.carried_coverage:
            row.setdefault('carried_from_run',previous.get('run_id'))
        self._carried_probe_count=len(self.platform_probes)
        self.public_email_addresses_checked=set(previous.get('public_email_addresses_checked',
            [c['email'].casefold() for c in previous.get('email_channels',[]) if c.get('email')]))
        if fresh_budget:self.email_channels=deepcopy(previous.get('email_channels',[]))
        self.email_discovery_evidence=deepcopy(previous.get('email_discovery_evidence',[]))
        for key in ('wave2_queue_ordered','wave3_queue_ordered','wave_probe_queue',
                    'deferred_leads','expansion_queue'):
            setattr(self,key,deepcopy(previous.get(key,[])))
        self.wave3_reason=previous.get('wave3_reason','')
        self.wave_stop_reason='' if fresh_budget else previous.get('wave_stop_reason','')

    def restore_operator_confirmations(self,previous):
        if previous.get('subject_id')!=self.subject_id or previous.get('consent_sha256')!=self.subject['consent_sha256']:
            return
        for item in previous.get('operator_confirmations',[]):
            if item.get('type')!='operator_account_confirmation' or item.get('subject_id')!=self.subject_id:continue
            bound=(item.get('consent_sha256')==self.subject['consent_sha256'] if item.get('consent_sha256') else
                   bool(item.get('run_id')) and item['run_id']==previous.get('run_id'))
            if bound:
                record=deepcopy(item);record.setdefault('consent_sha256',self.subject['consent_sha256'])
                if record not in self.operator_confirmations:self.operator_confirmations.append(record)

    def add(self, url, parent, mechanism, response, quotation, hop, hard=False, detail="", group="", connection=None, observation_type=None,document=False):
        observation_type = observation_type or ('search_provider_record' if urlsplit(response.url).hostname in
                            ('api.groq.com','api.search.brave.com','api.tavily.com') else 'direct_public_response')
        if parent == self.root and observation_type in ('search_provider_record','native_platform_search') and mechanism != 'context':
            hop = max(1, hop)
        if mechanism in self.disabled or hop > self.max_hops:
            return None
        original_url = url
        try:
            url = canonical(url)
        except (ValueError, TypeError):
            return None
        if parent!=self.root and observation_type in ('search_provider_record','native_platform_search'):
            try:self_result=canonical(parent)==url
            except (ValueError,TypeError):self_result=False
            if self_result:
                self.notes.append('Search returned the source profile itself; no discovery edge: '+original_url)
                return None
        # Do not transform content URLs (posts/repos/searches) into account identities.
        platform, handle = identity(url)
        if platform == "web" and not document:
            path = urlsplit(url).path
            host = urlsplit(url).hostname
            if host in {"github.com", "gitlab.com", "keybase.io", "x.com", "linkedin.com",
                        "wattpad.com", "instagram.com", "pinterest.com", "linktr.ee", "youtube.com", "reddit.com",
                        "discord.com", "steamcommunity.com", "open.spotify.com", "twitch.tv", "stackoverflow.com"}:
                return None
            if len([x for x in path.split("/") if x]) > 2:
                return None
            if path.startswith('/@') and len(path.strip('/').split('/')) > 1:
                return None  # Federated status URLs are content, not profiles.
        if url not in self.nodes:
            if len(self.nodes) >= self.max_nodes:
                self.notes.append('Candidate budget reached; additional proposals were not investigated')
                proposal=dict(url=url,parent=parent,mechanism=mechanism,hop=hop,reason='Node budget exhausted')
                if proposal not in self.deferred_leads:self.deferred_leads.append(proposal)
                return None
            self.nodes[url] = Candidate(url, hop=hop)
            if self.email_privacy:
                self.nodes[url].namesake_status='possible_namesake'
                self.nodes[url].namesake_reason='Context or a fetched email-evidence chain has not been checked; expansion is withheld.'
        node = self.nodes[url]
        if self.remembered_account_decisions.get(url) is True and node.operator_decision not in ('excluded','approved'):
            node.operator_decision='approved'
        references = node.probe_urls if mechanism == 'handle' else node.observed_urls
        if original_url not in references:
            if mechanism != 'handle' and not node.observed_urls:
                node.fetch_url = original_url
            references.append(original_url)
        if not node.fetch_url:
            node.fetch_url = original_url
        # Matching contextual facts at a later account are root evidence, but do
        # not reset the structural search distance and permit unlimited fan-out.
        if mechanism != "context":
            node.hop = min(node.hop, hop)
        # Normalize visible content for copy detection, alongside source-group deduplication.
        text_hash = digest(" ".join(re.sub(r"<[^>]+>", " ", response.body).split()).casefold().encode())
        if response.resolved_url and response.state=='ok' and 'text/html' in response.headers.get('content-type',''):
            # Actual redirect resolution binds the quote's source family. A
            # requested alias must not become a second independent source.
            group=response.resolved_url
        e = Evidence(parent, url, mechanism, response.url, quotation, response.body_hash, hop,
                     detail, hard, group, response.fetched_at, text_hash, connection or {},
                     observation_type)
        existing = next((x for x in node.evidence
                         if (x.parent, x.mechanism, x.source_url, x.source_hash, x.quote) ==
                            (e.parent, e.mechanism, e.source_url, e.source_hash, e.quote)), None)
        evidence_changed = existing is None
        if existing is None:
            node.evidence.append(e)
        else:
            # Hub-first can discover a link before its provider connection is
            # processed. Enrich that same receipt without counting it twice.
            if e.hard and not existing.hard:
                existing.hard = True
                evidence_changed = True
            if (e.connection and e.connection != existing.connection and
                    (existing.connection.get('provider_verified') is None or
                     e.connection.get('provider_verified') is True or
                     e.connection.get('provider_verified') == existing.connection.get('provider_verified'))):
                existing.connection = e.connection
                evidence_changed = True
            if evidence_changed and e.detail and not existing.strength_tier:
                existing.detail = e.detail
            e = existing
        self.refresh_source_depths()
        if url not in self.queued and evidence_changed and not node.expanded:
            self.sequence += 1
            priority = (4 if e.hard else 1) + min(2, len(handle) / 10) - node.hop * 0.3
            heapq.heappush(self.queue, (-priority, self.sequence, url))
            self.queued.add(url)
        return node

    def refresh_source_depths(self):
        """Keep shortest published-link paths from supplied profiles despite search shortcuts."""
        depths = {n.url: 0 for n in self.nodes.values() if n.provided_seed}
        if not depths:
            # A validated name-search starting point stays one hop from intake.
            # Context evidence on later accounts must not create new roots.
            depths = {n.url: 1 for n in self.nodes.values()
                      if (n.namesake_status == 'context_match' or n.operator_decision == 'approved')
                      and any(e.parent == self.root and e.mechanism == 'seed'
                              and e.observation_type in ('search_provider_record','native_platform_search')
                              for e in n.evidence)}
        if not depths:
            return
        children = {}
        for node in self.nodes.values():
            for evidence in node.evidence:
                if (evidence.mechanism in ('crosslink','proof','domain','email')
                        and evidence.observation_type not in ('search_provider_record','native_platform_search')
                        and evidence.parent in self.nodes and evidence.parent != node.url):
                    children.setdefault(evidence.parent, set()).add(node.url)
        pending = list(depths)
        for parent in pending:
            for target in children.get(parent, ()):
                if target not in depths:
                    depths[target] = depths[parent] + 1
                    pending.append(target)
        for url, depth in depths.items():
            self.nodes[url].hop = depth

    def recalculate(self):
        signature=(self.root,self.max_hops,tuple(
            (n.url,n.state,n.provided_seed,n.namesake_status,n.operator_decision,
             tuple(e.id for e in n.evidence)) for n in self.nodes.values()))
        if signature==self._score_signature:
            return
        # Evaluate each target along simple paths. No circular chain can manufacture support.
        # Only ancestors reachable through this node's parent edges can affect
        # cycle rejection. Memoize equivalent path states, preserving depth caps.
        reachable={}
        for target in self.nodes:
            seen=set();pending=[e.parent for e in self.nodes[target].evidence]
            while pending:
                parent=pending.pop()
                if parent in seen or parent not in self.nodes:continue
                seen.add(parent);pending.extend(e.parent for e in self.nodes[parent].evidence)
            reachable[target]=seen
        memo={}
        score_memo={}
        def visit(url, ancestors):
            if url == self.root:
                return 1.0
            if url in ancestors or len(ancestors) > self.max_hops + 2:
                return 0.0
            original=self.nodes[url]
            # These scores do not depend on parents. In particular, walking
            # incoming cycles cannot change an excluded account or given seed.
            if original.namesake_status=='excluded' or original.operator_decision=='excluded' or original.state=='absent':
                return 0.0
            if original.provided_seed and original.state=='ok':
                return 1.0
            key=(url,frozenset(ancestors & reachable[url]),len(ancestors))
            if key in memo:return memo[key]
            parents = {e.parent: visit(e.parent, ancestors | {url})
                       if e.parent in self.nodes or e.parent == self.root else 0.0
                       for e in original.evidence}
            score_key=(url,tuple(parents.items()))
            if score_key not in score_memo:
                # Distinct ancestor paths often produce the same parent support.
                # Inputs on this candidate are fixed throughout this calculation.
                node=copy(original)
                score(node,parents)
                score_memo[score_key]=node.score
            memo[key]=score_memo[score_key]
            return memo[key]
        for node in self.nodes.values():
            if (node.namesake_status=='excluded' or node.operator_decision=='excluded' or
                    (node.provided_seed and node.state=='ok')):
                score(node,{})
                continue
            parents = {e.parent: visit(e.parent, {node.url})
                       if e.parent in self.nodes or e.parent == self.root else 0.0
                       for e in node.evidence}
            score(node, parents)
        self._score_signature=signature

    def emit_progress(self,force=False):
        """Coalesce UI snapshots; keep every observation in the final result."""
        if not force and time.monotonic()<self._next_progress_at:
            return False
        self.progress(self.result())
        # Start the interval after serialization/storage too. A slow callback
        # must not cause another full snapshot immediately on its return.
        self._next_progress_at=time.monotonic()+1.0
        return True

    async def async_search(self, query, parent, mechanism, hop, name_hint=None, *, pivot=None):
        if mechanism in self.disabled or query in self.queries or len(self.queries) >= self.search_limit:
            if pivot is not None:
                pivot['search_state']=('disabled' if mechanism in self.disabled else
                    'already_queried' if query in self.queries else 'search_limit')
            if mechanism not in self.disabled and query not in self.queries and len(self.queries)>=self.search_limit:
                self.notes.append('Search query cap reached; query not dispatched: '+query)
            return []
        self.queries.add(query)
        self.stage = 'Searching public sources'
        self.emit_progress()
        response, results = await self.providers.async_search(query)
        if pivot is not None:
            pivot['search_state']=response.state
            pivot['search_response']=dict(source_url=response.url,source_hash=response.body_hash,
                fetched_at=response.fetched_at,http_status=response.status,note=response.note)
        found = []
        for item in results:
            title = item.get("title") if isinstance(item.get("title"), str) else ""
            snippet = item.get("description") if isinstance(item.get("description"), str) else ""
            if parent == self.root:
                if self.identifier_seed:
                    handle,email=self.identifier_seed
                    reference=title+' '+snippet+' '+item['url']
                    if not (email and email.casefold() in reference.casefold()) and not handle_search_match(handle,item):
                        self.notes.append('Discarded identifier-search hit without a bound email/handle: '+item['url'])
                        continue
                else:
                    target_name=name_hint or self.subject['name']
                    compact = "".join(words(target_name))
                    reference = title + " " + snippet + " " + item["url"].replace("-", " ")
                    if not contains(reference, target_name) and compact not in "".join(words(item["url"])):
                        self.notes.append("Discarded unrelated name-search hit: " + item["url"])
                        continue
            if self.record_indexed_page(item, query, response, parent):
                continue
            # A search result is a proposal; its snippet is never a hard identity proof.
            connection=dict(relation='unverified_search_lead',query=query)
            if pivot is not None:
                connection['pivot_source']={key:pivot[key] for key in
                    ('email','source_url','source_hash','fetched_at','quote')}
                connection['destination_email_match']=None
            node = self.add(item["url"], parent, mechanism, response,
                            "\n".join(part for part in (title, snippet) if part.strip()) or item["url"], hop, False,
                            f"Search proposal for {query!r}; destination must be checked. "
                            + ("No snippet returned; the retained title/URL is not a profile quote. " if not snippet.strip() else "")
                            + response.note, group=response.url,connection=connection, observation_type='search_provider_record')
            if node:
                found.append(node)
        return found

    async def async_seed_name_search(self):
        """Search from an owned seed's observed name, retaining proposals for review."""
        if self.resuming_review or self.expansion is not None or 'seed' in self.disabled:
            return
        plans=[]
        supplied=self.subject['name'].strip()
        supplied_is_url=bool(re.match(r'^(?:https?://|[^\s/]+\.[a-z]{2,}/)',supplied,re.I))
        for node in list(self.nodes.values()):
            if not node.provided_seed:continue
            page=self.pages.get(node.url)
            if not page or page.response.state!='ok' or not page.raw.get('context_is_biographical',True):continue
            name=(page.name if supplied_is_url else supplied).strip().replace('"',' ')
            if len(words(name))<2 or len(name)>150 or '://' in name:continue
            hints=[self.subject['context'][key].strip().replace('"',' ') for key in ('employer','college','city')
                   if self.subject['context'].get(key,'').strip()]
            # A published name is a query lead, not a claim that namesakes are
            # the same person. An observed handle and operator context anchor it.
            queries=[f'"{name}" "{node.handle}"']
            hints=list(dict.fromkeys(hints))
            role=self.subject['context'].get('occupation','').strip().replace('"',' ')
            city=self.subject['context'].get('city','').strip().replace('"',' ')
            for hint in hints:
                query=f'"{name}" "{hint}"'
                # A city alone is a weak discriminator for namesakes. Use the
                # supplied role for that query while retaining handle, college,
                # employer and paired-context routes for profiles omitting it.
                if role and hint==city and role.casefold()!=hint.casefold():
                    query+=f' "{role}"'
                queries.append(query)
            # Pair independent supplied facts to find results where a single
            # common name or broad city would bury the relevant profile.
            queries.extend(f'"{name}" "{left}" "{right}"'
                           for index,left in enumerate(hints) for right in hints[index+1:])
            if not hints and self.subject['context'].get('occupation','').strip():
                role=self.subject['context']['occupation'].strip().replace('"',' ')
                queries.append(f'"{name}" "{role}"')
            for query in queries:
                if query not in self.queries and not any(item[0]==query for item in plans):plans.append((query,name,node.url))
        for query,name,source in plans:
            if len(self.queries)>=self.search_limit:break
            if self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:break
            found=await self.async_search(query,self.root,'seed',0,name_hint=name)
            for candidate in found:
                if not self.anchored_reader_path(candidate):candidate.operator_decision='needs_review'
            self.notes.append('Seed-derived query '+repr(query)+' from '+source+'; results are unconfirmed proposals, not identity links')
            self.emit_progress()

    def record_indexed_page(self, item, query, response, parent):
        """Retain relevant content without turning posts/documents into accounts."""
        try:
            url=item['url'];canonical(url)
            parsed=urlsplit(url)
        except (ValueError,TypeError,KeyError):
            return
        is_post=(parsed.hostname=='linkedin.com' or (parsed.hostname or '').endswith('.linkedin.com')) and parsed.path.startswith('/posts/')
        is_document=parsed.path.lower().endswith('.pdf')
        is_listing=parsed.hostname=='marketplace.visualstudio.com' and parsed.path.rstrip('/')=='/items'
        is_directory=(parsed.hostname or '').removeprefix('www.') in ('aeroleads.com','rocketreach.co','signalhire.com')
        unresolved_profile=(parsed.hostname or '').removeprefix('www.')=='stackoverflow.com' and parsed.path.startswith('/users/') and identity(url)[0]=='web'
        parts=parsed.path.strip('/').split('/')
        is_article=(parsed.hostname in ('medium.com','www.medium.com') and len(parts)>1 and
                    parts[0].startswith('@') and parts[1] not in ('followers','following','about')) or bool(
                    re.search(r'/(?:blog|articles|posts)/[^/]+',parsed.path) and not is_post)
        if not (is_post or is_document or is_article or is_directory or unresolved_profile or is_listing):
            return
        if url not in self.evidence_pages and len(self.evidence_pages)>=100:
            self.notes.append('Public evidence page budget reached')
            return True
        title=item.get('title') if isinstance(item.get('title'),str) else url
        snippet=item.get('description') if isinstance(item.get('description'),str) else ''
        # Do not promote student/account numbers from document snippets into UI.
        redact=lambda text:re.sub(r'\b\d{6,}\b','[identifier redacted]',text)
        previous=self.evidence_pages.get(url,{})
        if previous.get('kind') in ('provider_page_record','provider_access_error'):
            previous['queries']=sorted(set(previous.get('queries',[])+[query]))
            observation=dict(quote=redact(title+'\n'+snippet),source_url=response.url,
                             source_hash=response.body_hash,fetched_at=response.fetched_at)
            indexed=previous.setdefault('indexed_observations',[])
            if observation not in indexed:
                indexed.append(observation)
            return True
        self.evidence_pages[url]=dict(previous,url=url,title=redact(title),quote=redact(title+'\n'+snippet),
            kind='indexed_software_listing' if is_listing else 'unresolved_profile_url' if unresolved_profile else 'directory_mention' if is_directory else 'indexed_post' if is_post else 'indexed_article' if is_article else 'indexed_document',parent=parent,
            observation_source_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
            queries=sorted(set(previous.get('queries',[])+[query])),destination_fetched=False,
            interpretation='Indexed title/snippet only; ownership and destination accessibility are unverified',
            quote_format='indexed metadata; long numeric identifiers redacted')
        return True

    def record_published_document(self,url,parent,response,quotation):
        previous=self.evidence_pages.get(url)
        if not self.record_indexed_page(dict(url=url,title=url),'',response,parent):
            return False
        reference=dict(parent=parent,source_url=response.url,source_hash=response.body_hash,
                       fetched_at=response.fetched_at,quote=quotation[:1500])
        if previous:
            self.evidence_pages[url]=previous
        document=self.evidence_pages.get(url)
        if document:
            document['queries']=[q for q in document.get('queries',[]) if q]
            document.setdefault('published_references',[])
            if reference not in document['published_references']:
                document['published_references'].append(reference)
            if not previous:
                document.update(kind='published_document_link',quote=quotation[:1500],
                    interpretation='Published document reference; a document is not an account and its destination may not have been read')
        return True

    async def async_seed(self):
        if self.identifier_seed and not self.subject.get('seed_profiles'):
            await self.async_identifier_seed()
            return
        for url in self.subject.get("seed_profiles", []):
            page = await self.providers.async_profile(url)
            if self.record_published_document(url,self.root,page.response,page.text or page.response.note or url):
                continue
            node = self.add(url, self.root, "seed", page.response, page.text or page.name or page.response.note or
                            f"HTTP {page.response.status}", 0, detail="Operator supplied an owned seed profile after confirming consent", group=url)
            if node:
                node.provided_seed = True
                self.pages[node.url] = page
        if self.subject.get("seed_profiles"):
            # A profile URL is an account-first investigation, not a person's
            # name to send to global name-search endpoints.
            return
        for url, response, quotation in await self.providers.async_discover(self.subject["name"]):
            self.add(url, self.root, "seed", response, quotation, 0,
                     detail="Public platform-wide name search; candidate identity must still be corroborated", group=url)
        name = self.subject["name"].replace('"', " ")
        hints = [v for k, v in self.subject["context"].items()
                 if k in ("college", "employer", "city") and v]
        # Keep the exact-name query even when context is supplied: a public
        # profile may omit the city/college while exposing useful account links.
        queries = [f'"{name}"'] + [f'"{name}" "{hint.replace(chr(34), " ")}"' for hint in hints[:3]]
        ordered=list(dict.fromkeys(queries))
        if self.review_only:
            anchor=next((self.subject['context'].get(key,'').strip() for key in ('college','employer','city') if self.subject['context'].get(key,'').strip()),'')
            occupation=self.subject['context'].get('occupation','').strip()
            if anchor and occupation:
                anchor=anchor.replace('"',' ');occupation=occupation.replace('"',' ')
                ordered=[f'"{name}" "{anchor}" "{occupation}"',f'"{name}" "{anchor}"']
            else:
                ordered=ordered[:2]
        for index, query in enumerate(ordered):
            await self.async_search(query, self.root, "seed", 0)
            if index == 0 and not self.review_only:
                # Verify the best published lead before optional context
                # searches consume the provider's available quota.
                await self.async_read_evidence_pages(limit=1)

    async def async_identifier_seed(self):
        """Probe a supplied identifier without pretending it came from a public profile."""
        from types import SimpleNamespace
        from .net import Response
        from .providers import Page
        handle,email=self.identifier_seed
        if email:
            from .email_discovery import registration_observations
            task=asyncio.create_task(registration_observations(self,email,self._email_hibp_key))
            try:
                await self.async_public_email_sources(email)
                self.email_channels.append(await task)
            finally:
                if not task.done():task.cancel()
                await asyncio.gather(task,return_exceptions=True)
            self.emit_progress()
            return  # A bare email local part is not a discovered social handle.
        source=Response(self.root,0,json.dumps({'identifier':email or handle}),{},now(),'operator_input',
                        note='Operator-supplied search input; mailbox ownership is unverified')
        anchor=SimpleNamespace(url=self.root,platform='username',handle=handle,hop=-1,provided_seed=True)
        self.pages[self.root]=Page(self.root,source)
        try:await self.async_probe_handle(anchor)
        finally:self.pages.pop(self.root,None)
        for node in self.nodes.values():
            if self.review_only:node.operator_decision='needs_review'
        self.notes.append('Email/username seed probes establish public account observations only; matching usernames do not verify identity or Gmail ownership.')

    async def async_public_email_sources(self,address,*,source_node=None,source_response=None,quotation='',include_mentions=True):
        from .public_email_sources import PublicEmailSources
        from .platform_registry import identify_profile
        key=address.casefold()
        if key in self.public_email_addresses_checked:return
        self.public_email_addresses_checked.add(key)
        if self.email_privacy and source_node is None:
            from .email_discovery import EmailDiscoverySources
            channels=EmailDiscoverySources(address,self.net,self.providers,include_mentions=include_mentions,
                expansion_ready=lambda:bool(self.wave_probe_queue or self.nodes))
        else:
            channels=PublicEmailSources(address,self.net,self.providers,include_mentions=include_mentions)
        origin=source_node.url if source_node else self.root
        hop=source_node.hop+1 if source_node else 1 if self.email_privacy else 0
        discovery=(dict(source_url=source_response.url,source_hash=source_response.body_hash,
                        fetched_at=source_response.fetched_at,quote=quotation,parent=origin)
                   if source_response else dict(parent=self.root,type='operator_input'))
        self.stage='Checking public email sources';self.emit_progress()
        async for observation in channels.run():
            observation.update(email=address,discovery_source=discovery)
            self.email_channels.append(observation)
            if observation.get('query'):self.queries.add(observation['query'])
            gravatar_root=next((r.get('profile_url') for r in observation['rows'] if r.get('evidence_class')=='public profile'),None)
            for row in observation['rows']:
                response=channels.responses.get((row['source_url'],row['source_hash']))
                if response is None:continue
                target=row.get('profile_url');kind=row.get('evidence_class')
                if not target:continue
                if self.email_privacy and row.get('type')=='email_in_public_page':
                    self.record_email_public_page(row,response,origin,hop)
                    continue
                if source_node and canonical(target)==source_node.url:
                    continue  # Retain the channel receipt without inventing a self-discovery edge.
                parent=gravatar_root if kind=='published cross-link' and gravatar_root in self.nodes else origin
                if kind=='public mention' and not identify_profile(target):
                    self.evidence_pages[target]=dict(url=target,title=target,kind='public_email_mention',parent=origin,
                        quote=row['quote'],observation_source_url=row['source_url'],source_hash=row['source_hash'],
                        fetched_at=row['fetched_at'],reader_state='ok',interpretation=row.get('interpretation',''),published_links=[],queries=[])
                    continue
                mechanism='email' if kind in ('public profile','public commit') else 'crosslink' if kind=='published cross-link' else 'seed'
                target_hop=self.nodes[parent].hop+1 if parent==gravatar_root and parent in self.nodes else hop
                node=self.add(target,parent,mechanism,response,row['quote'],target_hop,
                    detail=row.get('interpretation','Public email discovery observation; identity remains unverified'),
                    group=gravatar_root or (target if kind=='public commit' else response.url),observation_type='public_email_record')
                if node:
                    if self.email_privacy:
                        for evidence in node.evidence:
                            if evidence.source_hash==row['source_hash']:
                                evidence.connection['email_seed_sha256']=self.email_privacy.sha256
                        if kind in ('published cross-link','public commit') and node.platform!='web':
                            self.queue_email_handle(node.handle,parent,response,row['quote'],kind,profile_url=node.url)
                    for evidence in node.evidence:
                        if evidence.source_hash==row['source_hash']:
                            evidence.strength_tier='platform_field' if kind in ('public profile','published cross-link') else 'name_match_alone'
            source=channels.responses.get((observation.get('source_url'),observation.get('source_hash')))
            if source:
                handle=address.split('@',1)[0]
                for hit in observation.get('proposals',[]):
                    if handle_search_match(handle,hit):
                        self.add(hit['url'],origin,'email',source,hit.get('description') or hit.get('title') or hit['url'],hop,
                            detail='Exact-email search proposal; destination and identity remain unverified',observation_type='search_provider_record')
            self.emit_progress()

    def queue_email_handle(self,handle,parent,response,quotation,evidence_type,profile_url=None):
        """Add an email-derived handle to the existing persisted wave-probe queue."""
        if not handle or any(q['handle']==handle and q.get('email_evidence_type') for q in self.wave_probe_queue):return
        url='urn:email-handle:'+digest((self.email_privacy.sha256+'\n'+handle).encode())[:24]
        from .platform_registry import identify_profile
        identified=identify_profile(profile_url) if profile_url else None
        if identified and (identified[0].options.get('identifier_kind','handle') not in ('handle','profile_slug')
                           or identified[0].id=='steam' and handle.isdigit()):
            self.platform_probes.append(dict(platform=identified[0].id,handle=handle,parent=parent,
                state='skipped-by-kind',note='Published identifier is not a transferable handle',requested=False,identity_claim=False))
            return
        source_hop=self.nodes[parent].hop if parent in self.nodes else 0
        entry=dict(handle=handle,parent=url,wave=2,source=parent if parent!=self.root else evidence_type,email_evidence_type=evidence_type,
                   evidence_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
                   quote=quotation,source_parent=parent,source_hop=source_hop,
                   handle_hop=source_hop+1)
        self.wave_probe_queue.append(entry)
        self.restore_email_handle(entry,response)

    def restore_email_handle(self,entry,response=None):
        from types import SimpleNamespace
        from .providers import Page
        if entry['parent'] in self.email_handle_nodes:return self.email_handle_nodes[entry['parent']]
        response=response or self.net.cached(entry['evidence_url'])
        if response is None or response.state!='ok':return None
        evidence=Evidence(entry['source_parent'],entry['parent'],'email',entry['evidence_url'],entry['quote'],
                          entry['source_hash'],entry.get('handle_hop',entry.get('source_hop',0)+1),
                          'Handle extracted from a public email observation; ownership is unverified.',
                          False,entry['evidence_url'],entry['fetched_at'],
                          connection={'email_seed_sha256':self.email_privacy.sha256},
                          observation_type='email_handle_extraction')
        anchor=SimpleNamespace(url=entry['parent'],handle=entry['handle'],platform='email_handle',
            hop=evidence.hop,provided_seed=False,evidence=[evidence],operator_decision='',
            namesake_status='email_evidence_chain',state='ok',expanded=False,name='',labels=[],
            text=entry['quote'],facts=[],score=0.,tier='unverified',fetch_url='')
        self.email_handle_nodes[anchor.url]=anchor
        self.pages[anchor.url]=Page(anchor.url,response,text=entry['quote'],raw={'context_is_biographical':False})
        return anchor

    def record_email_public_page(self,row,response,parent,hop):
        from .providers import Page
        connection={'email_seed_sha256':self.email_privacy.sha256}
        node=self.add(row['page_url'],parent,'email',response,row['quote'],hop,
                      observation_type='email_in_public_page',connection=connection,document=True,
                      detail=row['interpretation'])
        if node:
            node.state='ok'
            self.pages[node.url]=Page(node.url,response,text=row['quote'],raw={'context_is_biographical':False})
        origin=node.url if node else parent
        self.email_discovery_evidence.append(deepcopy(row))
        for extracted in row['extracted_profiles']:
            if extracted.get('profile_url'):
                self.add(extracted['profile_url'],origin,'crosslink',response,row['quote'],hop+1,
                    observation_type='email_handle_extraction',connection=connection,
                    detail='A fetched page contains the email and this outbound profile URL; ownership is unverified.')
            self.queue_email_handle(extracted['handle'],origin,response,row['quote'],'email_in_public_page',
                                    profile_url=extracted.get('profile_url'))

    def email_evidence_chain(self,node,trail=()):
        if node.url in trail:return False
        for evidence in node.evidence:
            if evidence.observation_type in ('operator_input','search_provider_record','native_platform_search'):
                continue  # A query or snippet is not a fetched email-to-account link.
            if evidence.connection.get('email_seed_sha256')==self.email_privacy.sha256:
                return True
            parent=self.nodes.get(evidence.parent) or self.email_handle_nodes.get(evidence.parent)
            if parent and evidence.mechanism in ('email','crosslink','domain','proof'):
                if self.email_evidence_chain(parent,(*trail,node.url)):return True
        return False

    def append_email_handle_graph(self,graph):
        for entry in self.wave_probe_queue:
            if not entry.get('email_evidence_type'):continue
            if len(graph['nodes'])>=self.max_nodes:break
            graph['nodes'].append(dict(url=entry['parent'],kind='discovered_handle',platform='username',
                handle=entry['handle'],name=entry['handle'],hop=entry.get('handle_hop',entry.get('source_hop',0)+1),
                state='observed',tier='unverified',score=None,provided_seed=False,operator_decision='',
                namesake_status='email_evidence_chain',calculation={'identity_probability':None},facts=[],evidence=[],
                explanation='A handle observed on a public page; it is not a confirmed account.'))
            anchor=self.email_handle_nodes.get(entry['parent'])
            if anchor:
                for evidence in anchor.evidence:
                    graph['edges'].append(dict(id=evidence.id,**asdict(evidence),confidence=None,
                                              explanation='Observed handle; no identity probability.'))

    async def async_public_identifier_expansion(self):
        """Breadth-first public lead expansion; readability never implies identity."""
        if self.email_privacy:
            def remember_expansion():
                indexed={item['url']:item for item in self.expansion_queue}
                for node in self.nodes.values():
                    entry=indexed.get(node.url)
                    if entry is None:
                        entry=dict(url=node.url,handle=node.handle,wave=min(self.max_waves,node.hop+1),state='queued')
                        self.expansion_queue.append(entry)
                    if node.expanded:entry['state']='expanded'
                    elif node.hop>=self.max_hops:entry.update(state='unattempted',reason='Three-wave expansion cap')
                    elif self.net.exhaustion_reason():entry.update(state='unattempted',reason=self.net.exhaustion_reason())
                    elif node.namesake_status in ('possible_namesake','excluded'):
                        entry.update(state=node.namesake_status,reason=node.namesake_reason)
            remember_expansion()
            # Bind the source profiles before reuse probes. Deeper readers and
            # secondary email searches run after the registry wave, so they
            # cannot consume the budget reserved for the discovered handles.
            for node in list(self.nodes.values()):
                if self.net.exhaustion_reason():break
                page=await self.async_inspect(node)
                if await self.async_context_gate(node,page):self.add_page_links(node,page)
            await self.async_handle_waves()
            self.handle_waves_complete=True
            await self.async_process_queue(anchored_only=True,defer_handle_probes=True)
            remember_expansion()
            return
        processed=set()
        for wave in range(1,self.max_waves+1):
            pending=[n for n in self.nodes.values() if n.url not in processed and n.hop<self.max_hops and n.operator_decision!='excluded']
            if not pending:break
            entries=[dict(url=n.url,handle=n.handle,wave=wave,state='queued') for n in pending]
            self.expansion_queue.extend(entries)
            handles=[];seen=set()
            for n in pending:
                if 'handle' not in self.disabled and n.platform!='web' and n.handle and n.handle not in self.handles and n.handle not in seen:
                    seen.add(n.handle);handles.append(dict(handle=n.handle,distance=handle_distance(n.handle,self.identifier_seed[0]),tier='public_lead',source=n.url))
                    if not any(q['handle']==n.handle and q['parent']==n.url for q in self.wave_probe_queue):self.wave_probe_queue.append(dict(handle=n.handle,parent=n.url,wave=wave))
            if wave==2:self.wave2_queue_ordered=handles
            if wave==3:self.wave3_queue_ordered=handles
            self.emit_progress()
            for node,entry in zip(pending,entries):
                if self.net.exhaustion_reason():
                    self.wave_stop_reason=self.net.exhaustion_reason()
                    for row in self.expansion_queue:
                        if row['state']=='queued':row.update(state='unattempted',reason=self.wave_stop_reason)
                    return
                processed.add(node.url);entry['state']='loading'
                page=await self.async_inspect(node)
                if page.response.state!='ok':entry.update(state=page.response.state,reason=page.response.note);continue
                node.operator_decision='';node.labels=list(set(node.labels+['unverified_public_lead']))
                address=self.identifier_seed[1]
                published=next((value for value in page.emails if address and value.casefold()==address.casefold()),None)
                if published:
                    fact=next((f for f in page.facts if str(f.get('value','')).casefold()==address.casefold()),None)
                    quotation=fact.get('quote') if fact else published if published in page.response.body else None
                    if quotation:
                        self.add(node.url,self.root,'email',page.response,quotation,node.hop,
                            detail='Exact email in account-scoped public profile fields; mailbox control and human identity remain unverified',
                            group=node.url,observation_type='public_email_record')
                # Optional context checks annotate contradictions; this policy expands readable leads regardless.
                if any(self.subject['context'].get(k) for k in ('city','college','employer','occupation')):
                    await self.async_context_gate(node,page)
                    if node.namesake_status=='excluded':node.namesake_status='possible_namesake'
                await self.async_hub_first(seeds=[node])
                self.add_page_links(node,page)
                if 'handle' not in self.disabled and node.platform!='web' and node.handle not in self.handles:
                    await self.async_probe_handle(node,probes_only=True)
                node.expanded=True;entry['state']='expanded'
                self.emit_progress()
        for node in self.nodes.values():
            if node.url not in processed and node.operator_decision!='excluded':
                self.expansion_queue.append(dict(url=node.url,handle=node.handle,wave=self.max_waves+1,state='unattempted',reason='Three-wave expansion cap'))
        self.wave3_reason=self.wave_stop_reason or 'Three-wave expansion complete; remaining leads are recorded'

    async def async_read_evidence_pages(self, limit=3, anchored_only=False):
        """Read a bounded set of posts attributable to an already discovered profile."""
        if 'crosslink' in self.disabled:
            return
        self.stage = 'Reading published evidence pages'
        self.emit_progress()
        posts = [p for p in self.evidence_pages.values() if p['kind'] == 'indexed_post' and p['url'] not in self.reader_attempts]
        if self._prior_linked_sources is None:
            self._prior_linked_sources=(self.store.prior_linked_sources(
                self.subject_id,self.subject['consent_sha256'],self.mode) if self.use_prior_hints else set())
        owners={n.handle.casefold():n for n in self.nodes.values() if n.platform=='linkedin'}
        def priority(post):
            slug=urlsplit(post['url']).path.removeprefix('/posts/').split('_',1)[0].casefold()
            owner=owners.get(slug)
            known=bool(owner and (post['url'],owner.url) in self._prior_linked_sources)
            explicit=bool(re.search(r'\b(blog|published|read|article|links)\b',post.get('quote',''),re.I))
            return not known,not explicit
        # Past links guide ordering only: these posts were rediscovered in the
        # current run and still need a fresh read, attribution and context gate.
        posts.sort(key=priority)
        attempted=0
        for post in posts:
            if attempted>=limit or len(self.reader_attempts)>=6 or self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:
                break
            slug = urlsplit(post['url']).path.removeprefix('/posts/').split('_', 1)[0].casefold()
            owner = next((n for n in self.nodes.values() if n.platform == 'linkedin' and n.handle == slug), None)
            if owner is None:
                continue
            if owner.operator_decision=='excluded' or ((self.review_flow or anchored_only) and not self.anchored_reader_path(owner)):
                continue
            attempted+=1
            response, records = await self.read_public_page(post['url'])
            if not records:
                post['reader_state'] = response.state if response else 'not_configured'
                continue
            post['reader_state'] = records[0].get('state','ok')
            self.record_post_author_context(owner,response,records[0])
            self.consume_public_records(owner,response,records,post['queries'])
            await self.async_follow_published_documents(owner,response,records,post['queries'])

    async def async_follow_published_documents(self,owner,response,records,queries):
        """Read actual published article/shortener references, never guessed URLs."""
        if not self.anchored_reader_path(owner):
            return
        pending=[(record,link,response) for record in records if record.get('state','ok')=='ok' for link in record['links']]
        attempts=0
        while pending and attempts<2 and len(self.reader_attempts)<6:
            parent,link,source=pending.pop(0)
            target=link['url']
            host=(urlsplit(target).hostname or '').removeprefix('www.')
            if target in self.reader_attempts or self.evidence_pages.get(target,{}).get('kind') in ('provider_page_record','provider_access_error') or not (host=='lnkd.in' or
                (host=='medium.com' and len(urlsplit(target).path.strip('/').split('/'))>1) or
                re.search(r'\b(read (?:here|my|the)|my (?:article|blog)|published (?:article|blog))\b',link['quote'],re.I)):
                continue
            attempts+=1
            fetched,followed=await self.read_public_page(target)
            if not followed:
                self.notes.append('Published document could not be read: '+target+' · '+(fetched.state if fetched else 'reader budget/configuration'))
                continue
            bound=[dict(record,parent_url=parent['url']) if record['url']==target and record.get('parent_url') is None
                   else record for record in followed]
            self.record_labelled_reference_chains(owner,fetched,[parent,*bound],upstream_response=source)
            self.consume_public_records(owner,fetched,followed,queries)
            reference=dict(parent=parent['url'],source_url=parent['url'],source_hash=source.body_hash,
                           fetched_at=source.fetched_at,quote=link['quote'])
            for record in followed:
                page=self.evidence_pages[record['url']]
                page.setdefault('published_references',[])
                if reference not in page['published_references']:
                    page['published_references'].append(reference)
                if record.get('state','ok')!='ok':continue
                parsed=urlsplit(record['url'])
                parts=parsed.path.strip('/').split('/')
                byline=medium_byline(record['text']) if parsed.hostname in ('medium.com','www.medium.com') else None
                if byline and len(parts)>1 and parts[0].startswith('@') and words(byline['name'])==words(self.subject['name']):
                    existing=next((n for n in self.nodes.values() if n.platform=='medium' and
                        n.handle.casefold()==parts[0][1:].casefold() and n.observed_urls),None)
                    if existing:
                        self.add(existing.fetch_url,owner.url,'crosslink',replace(fetched,url=record['url']),byline['quote'],
                            owner.hop+1,hard=False,group=owner.url,observation_type='provider_rendered_page',
                            detail='Article author byline matches the subject and an already observed Medium handle; published reference from '+parent['url']+'; upstream receipt '+source.body_hash+'; ownership remains unproven')
                        existing.name=byline['name']
                pending.extend((record,outgoing,fetched) for outgoing in record['links'])

    def record_post_author_context(self, owner, response, record):
        """Bind contextual claims to the post's explicit author header, not its body."""
        if record.get('state','ok')!='ok':return
        parsed=urlsplit(record['url'])
        if parsed.hostname not in ('linkedin.com','www.linkedin.com') or not parsed.path.startswith('/posts/'):
            return
        slug=parsed.path.removeprefix('/posts/').split('_',1)[0].casefold()
        if owner.platform!='linkedin' or owner.handle!=slug:
            return
        header=record['text'].split('\n---',1)[0]
        match=re.search(r'(?m)^\*\*([^*\n]+)\*\*:\s*(.+(?:\n(?!\n|#|\*\*|---).+)*)',header)
        if not match or words(match[1])!=words(self.subject['name']):
            return
        quotation=match[0][:1500]
        matched={key:value for key,value in self.subject['context'].items()
                 if key in ('college','city','employer','graduation_year') and value and contains(match[2],value)}
        if not matched:
            return
        owner.name=match[1].strip()
        self.add(owner.fetch_url or owner.url,self.root,'context',replace(response,url=record['url']),
                 quotation,0,hard=False,group=owner.url,
                 detail='Name and supplied context appear in the post author header: '+', '.join(matched)+
                        '; public provider rendering; direct profile accessibility remains separate',
                 observation_type='provider_rendered_page')
        for key,value in matched.items():
            fact=dict(field=key,value=value,source_url=record['url'],source_hash=response.body_hash,
                      fetched_at=response.fetched_at,quote=quotation,quote_format='public post author header',
                      observation_type='provider_rendered_page',identity_probability=None)
            if fact not in owner.facts:
                owner.facts.append(fact)

    def record_labelled_reference_chains(self,owner,response,records,upstream_response=None):
        """Record explicit self-labelled links displayed by a bound interstitial."""
        from .platform_registry import identify_profile
        from .self_declaration import labelled_platform
        if not self.anchored_reader_path(owner):return
        by_url={r['url']:r for r in records}
        for intermediate in records:
            parent=by_url.get(intermediate.get('parent_url'))
            if not parent or parent.get('parent_url') is not None:continue
            parsed_parent=urlsplit(parent['url'])
            parsed_owner=urlsplit(owner.url)
            same_host=(parsed_parent.hostname or '').removeprefix('www.')==(parsed_owner.hostname or '').removeprefix('www.')
            own_path=parsed_owner.path.rstrip('/')
            bound_source=(same_host and (canonical(parent['url'])==owner.url or
                          own_path and parsed_parent.path.startswith(own_path+'/') or owner.platform=='web' and not own_path))
            if owner.platform=='linkedin' and (parsed_parent.hostname or '').removeprefix('www.')=='linkedin.com':
                bound_source=bound_source or (parsed_parent.path.startswith('/posts/') and
                    parsed_parent.path.removeprefix('/posts/').split('_',1)[0].casefold()==owner.handle.casefold())
            if not bound_source:continue
            if parent.get('state','ok')!='ok' or intermediate.get('state','ok')!='ok':continue
            if (urlsplit(intermediate['url']).hostname or '').lower()!='lnkd.in':continue
            if 'unable to verify it for safety' not in intermediate.get('text','').casefold():continue
            refs=[link for link in parent.get('links',[]) if link.get('url')==intermediate['url']]
            if len(refs)!=1:continue
            declared_platform=labelled_platform(refs[0].get('quote',''))
            if not declared_platform:continue
            destinations={link['url'] for link in intermediate.get('links',[]) if link.get('url')}
            if len(destinations)!=1:continue
            target=next(iter(destinations));registered=identify_profile(target)
            if not registered or registered[0].id!=declared_platform:continue
            if canonical(target)==owner.url:continue
            destination=next(link for link in intermediate['links'] if link['url']==target)
            source=upstream_response or response
            split_receipts=source.body_hash!=response.body_hash
            quotation=refs[0]['quote'] if split_receipts else refs[0]['quote']+'\n'+destination['quote']
            resolution=dict(type='published_link_resolution',source_url=intermediate['url'],source_hash=response.body_hash,
                            fetched_at=response.fetched_at,quote=destination['quote'],destination_url=target,
                            interpretation='Provider-rendered destination; not an HTTP redirect') if split_receipts else None
            child=self.add(target,owner.url,'crosslink',replace(source,url=parent['url']),quotation,owner.hop+1,
                     hard=False,group=owner.url,observation_type='provider_rendered_page',
                     connection=resolution,
                     detail='Provider rendering shows a self-labelled link and an interstitial displaying the destination via '+intermediate['url']+'; not an HTTP redirect; ownership unproven')
            if child:
                declaration=dict(type='self_declaration',field='self_declaration',quote=refs[0]['quote'],
                    declared_platform=declared_platform,declared_handle=registered[1],source_url=parent['url'],
                    source_hash=source.body_hash,fetched_at=source.fetched_at,source_profile=owner.url,
                    target_url=child.url,extraction='explicit_account_label',resolution=resolution or dict(
                        source_url=intermediate['url'],source_hash=response.body_hash,fetched_at=response.fetched_at,
                        quote=destination['quote'],destination_url=target))
                if declaration not in child.facts:child.facts.append(declaration)
                for evidence in child.evidence:
                    if (evidence.parent==owner.url and evidence.source_hash==source.body_hash and evidence.quote==quotation
                            and evidence.strength_tier!='self_declaration_plus_fetch_confirmation'):
                        evidence.type=evidence.strength_tier='self_declaration_plus_handle_match'

    def consume_public_records(self, owner, response, records, queries, profile_authorized=False, expand=True):
        # Retain URL-bound browser observations independently of account nodes.
        by_url = {r['url']: r for r in records}
        if expand:self.record_labelled_reference_chains(owner,response,records)
        for record in records:
            available=record.get('state','ok')=='ok'
            previous=self.evidence_pages.get(record['url'],{})
            history=list(previous.get('previous_observations',[]))
            if previous.get('kind') in ('provider_page_record','provider_access_error'):
                snapshot={key:deepcopy(previous.get(key)) for key in ('kind','quote','source_hash','fetched_at','observation_source_url','reader_state','interpretation','published_links','published_references') if key in previous}
                if snapshot and snapshot not in history:history.append(snapshot)
            indexed=list(previous.get('indexed_observations',[]))
            if previous.get('kind','').startswith('indexed_'):
                observation=dict(quote=previous.get('quote',''),source_url=previous.get('observation_source_url',''),source_hash=previous.get('source_hash',''),fetched_at=previous.get('fetched_at',''))
                if observation not in indexed:indexed.append(observation)
            self.evidence_pages[record['url']] = dict(
                url=record['url'], title=record['url'], quote='\n'.join(record['text'].splitlines()[:12])[:700],
                kind='provider_page_record' if available else 'provider_access_error', parent=owner.url, parent_page_url=record['parent_url'],
                observation_source_url=response.url, source_hash=response.body_hash,
                fetched_at=response.fetched_at, destination_fetched=False,
                reader_state=record.get('state','ok'),content_available=available,
                interpretation=('Public page rendering returned by executed provider browser.open; not a direct platform response' if available else
                                'Provider returned an access-denied document; page content was not obtained. Provider HTTP status is not the destination status.'),
                published_links=record['links'] if available else [], queries=sorted(set(previous.get('queries',[])+queries)),
                indexed_observations=indexed,previous_observations=history,
                published_references=deepcopy(previous.get('published_references',[])))
            if not expand or not available:
                continue
            if profile_authorized and record['parent_url'] is not None:
                # A page mentioned by a profile can belong to somebody else.
                # Its outgoing claims need their own owner/context verification.
                continue
            for link in record['links']:
                try:
                    platform, _ = identity(link['url'])
                except (ValueError, TypeError):
                    continue
                if canonical(link['url']) == owner.url:
                    continue
                destination = by_url.get(link['url'], {})
                medium_resource=urlsplit(link['url']).hostname in ('medium.com','www.medium.com')
                byline=medium_byline(destination.get('text','')) if medium_resource and destination.get('state','ok')=='ok' else None
                matching_byline=bool(byline and words(byline['name'])==words(self.subject['name']))
                self_link = bool(re.search(r'\b(my (?:profile|account|blog|channel|github|linkedin|youtube|reddit|website|portfolio)|follow me|find me|connect with me)\b', link['quote'], re.I))
                labelled_profile = profile_authorized and record['parent_url'] is None and bool(re.match(r'^\s*[-*]?\s*(?:my\s+)?(?:github|linkedin|youtube|reddit|wattpad|medium|instagram|website|portfolio|twitter|x|twitch|spotify)\s*[:|—-]\s*https?://',link['quote'],re.I))
                if not (matching_byline or self_link or labelled_profile):
                    self.notes.append('Retained a published document link without treating it as the subject account: ' + link['url'])
                    continue
                if platform == 'web' and not (matching_byline or (profile_authorized and (self_link or labelled_profile))):
                    continue
                # An article URL is not an observed profile URL. It can add
                # context to an existing profile lead, but cannot manufacture one.
                target_url = link['url']
                if urlsplit(target_url).hostname in ('medium.com','www.medium.com') and len(urlsplit(target_url).path.strip('/').split('/')) > 1:
                    author=urlsplit(target_url).path.strip('/').split('/')[0].removeprefix('@')
                    existing = next((n for n in self.nodes.values() if n.platform=='medium' and n.handle.casefold()==author.casefold()),None)
                    if existing is None or not existing.observed_urls:
                        self.notes.append('Retained article linkage without inventing a profile URL: ' + target_url)
                        continue
                    target_url = existing.fetch_url
                # Retain the complete public chain, including shorteners. A
                # published article URL is linkage, not verified human identity.
                path, cursor = [], record
                while cursor:
                    path.append(cursor['url'])
                    cursor = by_url.get(cursor['parent_url'])
                path.reverse()
                detail = 'Published public-page link via ' + ' -> '.join(path + [link['url']])
                detail += '; provider receipt ' + response.body_hash + '; ownership unproven'
                child=self.add(target_url, owner.url, 'crosslink', replace(response, url=record['url']),
                         link['quote'], owner.hop + 1, hard=False, group=owner.url, detail=detail,
                         observation_type='provider_rendered_page')
                if child and matching_byline:
                    child.name=byline['name']
                    fact=dict(field='name',value=byline['name'],quote=byline['quote'],
                              source_url=destination['url'],source_hash=response.body_hash,fetched_at=response.fetched_at,
                              quote_format='rendered article byline',observation_type='provider_rendered_page',identity_probability=None)
                    if fact not in child.facts:
                        child.facts.append(fact)
    async def read_public_page(self, url):
        if (url in self.reader_attempts or len(self.reader_attempts)>=6 or
            self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit):
            return None,[]
        self.reader_attempts.add(url)
        self.stage='Reading a published public source'
        self.emit_progress()
        return await self.providers.async_read_public_page(url)

    def anchored_reader_path(self, node, visited=None):
        visited=set() if visited is None else visited
        if node.url in visited:
            return False
        if node.operator_decision=='excluded':
            return False
        if node.provided_seed:
            return True
        if node.operator_decision=='needs_review':
            return False
        if node.operator_decision=='approved':
            return True  # Traversal permission only; no scoring evidence is added.
        if self.email_privacy and node.namesake_status!='excluded' and self.email_evidence_chain(node):
            return True  # Public traversal permission; no ownership claim or score upgrade.
        if any(e.mechanism=='context' and e.parent==self.root for e in node.evidence):
            return True
        return any(e.mechanism in ('crosslink','proof','domain') and
                   (e.hard or e.observation_type=='provider_rendered_page') and
                   e.parent in self.nodes and self.anchored_reader_path(self.nodes[e.parent],visited|{node.url})
                   for e in node.evidence)

    async def async_read_profile_evidence(self, node, allow_expansion=True):
        if 'crosslink' in self.disabled or not node.observed_urls:
            return None,[]
        # Open a published URL to verify context; do not open guessed probes.
        anchored=self.anchored_reader_path(node)
        if not anchored and not any(e.parent==self.root and e.mechanism=='seed' for e in node.evidence):
            return None,[]
        response,records=await self.read_public_page(node.fetch_url)
        if not records:
            return response,records
        focal=records[0]
        if not response or response.state != 'ok' or not focal_profile_record(node,focal):
            self.notes.append('Discarded an unbound public profile rendering for '+node.fetch_url)
            return response,[]
        if focal.get('state','ok')!='ok':
            self.consume_public_records(node,response,records,[],expand=False)
            return response,records
        text=focal['text']
        matched=[key for key,value in self.subject['context'].items()
                 if key in ('college','city','employer','graduation_year') and value and contains(text,value)]
        contextual=contains(text,self.subject['name']) and bool(matched)
        if contextual:
            relevant=[line for line in text.splitlines() if contains(line,self.subject['name']) or any(
                      contains(line,self.subject['context'][key]) for key in matched)]
            self.add(node.fetch_url,self.root,'context',replace(response,url=focal['url']),
                     '\n'.join(relevant)[:1500],0,hard=False,group=node.url,
                     detail='Public provider rendering matches name and context: '+', '.join(matched)+'; direct accessibility remains unresolved',
                     observation_type='provider_rendered_page')
        self.consume_public_records(node,response,records,[],profile_authorized=anchored or contextual,expand=allow_expansion and (anchored or contextual))
        if not (anchored or contextual):
            self.notes.append('Public profile rendering retained without account expansion: ownership/context remains uncorroborated for '+node.fetch_url)
        return response,records

    async def async_record_archive(self, profile_url, response):
        """Retain historical fallback separately, without changing the live observation."""
        if response.status not in (403, 429):
            return None
        if profile_url in self.archive_observations:
            return self.archive_observations[profile_url]
        task = self._archive_tasks.get(profile_url)
        if task is None:
            task = asyncio.create_task(archive_fallback(self.providers, profile_url, response))
            self._archive_tasks[profile_url] = task
        try:
            observation = await task
            observation['original_source_url'] = response.url
            self.archive_observations[profile_url] = observation
            return observation
        finally:
            if self._archive_tasks.get(profile_url) is task:
                self._archive_tasks.pop(profile_url, None)

    def add_historical_links(self, node, page):
        """Add source-bound archived links as discounted, unverified leads."""
        if not (node.provided_seed or node.namesake_status == 'context_match'):
            return
        if page.response.status not in (403,429):
            return
        requested=node.fetch_url or node.url
        archived=self.archive_observations.get(requested)
        if (not archived or archived.get('state')!='historical' or
            archived.get('original_url')!=requested or
            archived.get('original_status')!=page.response.status or
            archived.get('original_source_hash')!=page.response.body_hash):
            return
        archive_url=archived.get('archive_url')
        if not isinstance(archive_url,str):return
        receipt=self.net.cached(archive_url)
        if (not receipt or receipt.state!='ok' or receipt.status!=200 or
            receipt.resolved_url!=archive_url or receipt.body_hash!=archived.get('archive_hash') or
            receipt.fetched_at!=archived.get('archive_fetched_at')):
            self.notes.append('Historical profile receipt unavailable or changed; links not expanded: '+requested)
            return
        for link in archived.get('links',[]):
            if not isinstance(link,dict):continue
            target,quote=link.get('url'),link.get('quote')
            if not isinstance(target,str) or not isinstance(quote,str) or not quote or quote not in receipt.body:
                continue
            try:
                if canonical(target)==node.url:continue
            except (TypeError,ValueError):continue
            if self.record_published_document(target,node.url,receipt,quote):
                continue
            self.add(target,node.url,'crosslink',receipt,quote,node.hop+1,hard=False,group=node.url,
                     observation_type='historical_archive',
                     detail='Historical archived profile link from capture '+str(archived.get('capture_timestamp'))+
                            '; current source access and target ownership are unverified')

    def record_email_destination(self,node,page):
        """Update existing search provenance when its destination is inspected later."""
        comparisons=[]
        for evidence in node.evidence:
            connection=evidence.connection
            if evidence.mechanism!='email' or not isinstance(connection,dict):continue
            source=connection.get('pivot_source') or {}
            email=source.get('email')
            if not isinstance(email,str):continue
            matched=(email.casefold() in (value.casefold() for value in page.emails)
                     if page.response.state=='ok' and page.raw.get('profile_fetch_confirmed',True) else None)
            comparisons.append(matched)
            connection.update(destination_email_match=matched,destination_check=dict(
                state=page.response.state,http_status=page.response.status,source_url=page.response.url,
                source_hash=page.response.body_hash,fetched_at=page.response.fetched_at,
                interpretation='Published destination email comparison; not mailbox ownership or human identity proof'))
            origin=self.nodes.get(evidence.parent)
            for fact in origin.facts if origin else ():
                if (fact.get('type')!='public_email_pivot' or fact.get('email','').casefold()!=email.casefold()
                        or fact.get('source_hash')!=source.get('source_hash')):continue
                for lead in fact.get('leads',[]):
                    if lead.get('url')==node.url:
                        lead.update(destination_state=page.response.state,email_published_by_destination=matched,
                            destination_source_url=page.response.url,destination_source_hash=page.response.body_hash,
                            destination_fetched_at=page.response.fetched_at)
        if comparisons:
            if any(value is True for value in comparisons):self.unconfirmed_email_targets.discard(node.url)
            else:self.unconfirmed_email_targets.add(node.url)

    async def async_inspect(self, node):
        self.stage = 'Inspecting account sources'
        self.emit_progress()
        page = self.pages.get(node.url) or await self.providers.async_profile(node.fetch_url or node.url)
        await self.async_record_archive(node.fetch_url or node.url, page.response)
        node.state = page.response.state
        node.name, node.text = page.name or node.name, page.text
        node.facts = list({json.dumps(f,sort_keys=True):f for f in [*node.facts,*page.facts]}.values())
        if node.state not in ("ok", "absent"):
            node.state = "unknown"
        self.pages[node.url] = page
        self.record_email_destination(node,page)
        if page.response.state=='ok' and page.raw.get('content_kind')=='medium_rss_profile':
            for resource in page.raw['published_resources']:
                reference=dict(parent=node.url,source_url=page.response.url,source_hash=page.response.body_hash,
                               fetched_at=page.response.fetched_at,quote=resource['quote'])
                previous=self.evidence_pages.get(resource['url'])
                if previous:
                    references=previous.setdefault('published_references',[])
                    if reference not in references:references.append(reference)
                elif len(self.evidence_pages)>=100:
                    self.notes.append('Public evidence page budget reached');break
                else:
                    self.evidence_pages[resource['url']]=dict(url=resource['url'],title=resource['title'],
                        kind='published_article_metadata',parent=node.url,quote=resource['quote'],
                        observation_source_url=page.response.url,source_hash=page.response.body_hash,
                        fetched_at=page.response.fetched_at,destination_fetched=False,retrieval='Medium public RSS',
                        interpretation='Article metadata published in the candidate profile feed; destination was not fetched and account ownership remains unverified')
                if 'embedded_text' in resource:
                    document=self.evidence_pages[resource['url']]
                    contents=document.setdefault('embedded_contents',[])
                    content=dict(text=resource['embedded_text'],source_url=page.response.url,source_hash=page.response.body_hash,
                                 fetched_at=page.response.fetched_at,content_hash=resource['embedded_content_hash'],
                                 truncated=resource['embedded_content_truncated'],creator_matches_channel=resource['creator_matches_channel'],
                                 published_links=resource['published_links'],interpretation='Embedded article content; not profile biography or ownership proof')
                    if content not in contents:contents.append(content)
                    if resource['embedded_content_truncated']:self.notes.append('Embedded article parser capped at 500000 characters: '+resource['url'])
                    from .platform_registry import identify_profile
                    for link in resource['published_links']:
                        try:registered=identify_profile(link['url'])
                        except (ValueError,TypeError):continue
                        if not registered or canonical(link['url'])==node.url:continue
                        child=self.add(link['url'],node.url,'crosslink',page.response,link['quote'],node.hop+1,
                            hard=False,group=node.url,observation_type='external_document_reference',
                            detail='Profile URL published in embedded RSS article content; not an ownership claim')
                        if child:
                            child.labels=list(dict.fromkeys([*child.labels,'external_document_reference']))
                            for evidence in child.evidence:
                                if evidence.source_hash==page.response.body_hash and evidence.quote==link['quote'] and not evidence.hard:
                                    evidence.type='external_document_reference'
        for record in page.connections:
            self.connections[(node.url, record['service'], record['account_id'])] = record
        if page.response.state == "ok" and page.raw.get('context_is_biographical',True):
            text = page.name + " " + page.text
            matched = [k for k, v in self.subject["context"].items()
                       if k in ("college", "employer", "city", "graduation_year") and contains(text, v)]
            if contains(text, self.subject["name"]) and matched:
                self.add(node.url, self.root, "context", page.response, page.text or page.name,
                         0, detail="Name and contextual fields match: " + ", ".join(matched), group=node.url)
        return page

    async def async_skipped_platform_searches(self,node,entries):
        """Search skipped public profile routes once per subject and platform."""
        from .native_search import scoped_profile_query,scoped_profile_search
        pending=[]
        for platform in entries:
            previous=self.platform_searches.get(platform.id)
            if previous and (self.site_search_pause or not previous.get('query') or previous['query'] in self.queries):continue
            try:query=scoped_profile_query(platform,self.subject)
            except ValueError as exc:
                self.platform_searches[platform.id]=dict(platform=platform.id,state='not_applicable',reason=str(exc),lead_urls=[])
                continue
            history=deepcopy(previous.get('previous_attempts',[])) if previous else []
            if previous:history.append({key:deepcopy(value) for key,value in previous.items() if key!='previous_attempts'})
            entry=dict(platform=platform.id,query=query,state='queued',reason='',lead_urls=[],identity_claim=False,
                       previous_attempts=history)
            self.platform_searches[platform.id]=entry
            pending.append((platform,entry))
        # All planned sites are persisted before the first call, including any
        # which will later remain unexecuted because the shared cap is reached.
        if pending:self.emit_progress(force=True)
        def defer_after_limit(entries):
            for _,entry in entries:
                entry.update(state='rate_limited',http_status=0,provider_call=False,
                    reason='Site search deferred after provider rate limit; this query was not sent',
                    blocking_response=deepcopy(self.site_search_pause))
        if self.site_search_pause:
            defer_after_limit(pending);return
        for index,(platform,entry) in enumerate(pending):
            stopped=self.net.exhaustion_reason()
            if stopped or len(self.queries)>=max(0,self.search_limit-7):
                entry.update(state='deadline_exhausted' if 'deadline' in stopped.lower() else 'budget_exhausted' if stopped else 'search_limit',
                             reason=stopped or 'Search query cap reached; seven subject-context queries reserved')
                continue
            if entry['query'] in self.queries:
                entry.update(state='already_queried',reason='Exact subject/site query already issued; no duplicate request')
                continue
            self.queries.add(entry['query']);entry.update(state='loading',provider_call=True)
            _,response,hits=await scoped_profile_search(self.providers,platform,self.subject)
            entry.update(state=response.state,http_status=response.status,source_url=response.url,
                         source_hash=response.body_hash,fetched_at=response.fetched_at,reason=response.note,
                         lead_urls=[item['url'] for item in hits])
            if response.state=='rate_limited':
                self.site_search_pause=dict(query=entry['query'],source_url=response.url,
                    source_hash=response.body_hash,fetched_at=response.fetched_at,http_status=response.status)
                defer_after_limit(pending[index+1:]);break
            for item in hits:
                quotation='\n'.join(str(item.get(key) or '') for key in ('title','description')).strip() or item['url']
                child=self.add(item['url'],self.root,'seed',response,quotation,1,hard=False,
                    group=response.url,observation_type='search_provider_record',
                    detail='Site-scoped subject/context search after unavailable probe kind; profile and ownership unverified. '+response.note)
                if child:
                    child.labels=list(dict.fromkeys([*child.labels,'unverified_lead_from_search']))
                    if (not child.provided_seed and child.operator_decision not in ('approved','excluded') and
                            child.namesake_status!='excluded' and not self.anchored_reader_path(child)):
                        child.operator_decision='needs_review'
                    for evidence in child.evidence:
                        if evidence.source_hash==response.body_hash and evidence.quote==quotation and not evidence.hard:
                            evidence.type='unverified_lead_from_search'
            self.emit_progress()

    async def async_probe_handle(self, node, probes_only=False, platform_filter=None, resume=False):
        from .platform_registry import identify_profile
        registered=identify_profile(node.url)
        identifier_kind=registered[0].options.get('identifier_kind','handle') if registered else 'handle'
        if identifier_kind not in ('handle','profile_slug'):
            self.notes.append('Did not reuse '+node.url+': this registry entry requires '+identifier_kind+', not a transferable username')
            return
        if node.platform in ('discord', 'spotify', 'stackoverflow') or (node.platform == 'steam' and node.handle.isdigit()):
            return  # Stable service IDs are not transferable usernames.
        if "handle" in self.disabled or node.platform == "web" or (node.handle in self.handles and not resume):
            return
        if getattr(node,'operator_decision','')=='needs_review':
            from .platform_registry import platforms
            for platform in platforms():
                self.platform_probes.append(dict(platform=platform.id,handle=node.handle,parent=node.url,
                    state='unattempted',note='Awaiting operator review; no handle probe sent',
                    requested=False,identity_claim=False))
            return
        self.handles.add(node.handle)
        if node.provided_seed and not any(item['parent']==node.url for item in self.wave_probe_queue):
            self.wave_probe_queue.append(dict(handle=node.handle,parent=node.url,wave=1))
        handle = node.handle
        # Unconditional with respect to name similarity: no lexical seed filter.
        query = f'"{handle}"'
        response, hits = None, []
        if not probes_only and query not in self.queries and len(self.queries) < max(0,self.search_limit-7):
            self.queries.add(query)
            response, hits = await self.providers.async_search(query)
        # Search hits are leads from recorded search output, never ownership proof.
        # Keep them even when the destination is outside our exact-probe services.
        for item in hits:
            if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                continue
            match_kind=handle_search_match(handle,item)
            if not match_kind:
                self.notes.append('Discarded handle-search hit without the exact handle: ' + item['url'])
                continue
            if self.record_indexed_page(item, query, response, node.url):
                continue
            quotation='\n'.join(str(item.get(k) or '') for k in ('title','description')).strip() or item['url']
            self.add(item["url"], node.url, "seed", response,
                     quotation,
                     node.hop + 1, detail=(f"Web search lead for {'exact handle' if match_kind == 'exact' else 'separator-delimited handle variant of'} {handle!r}; ownership unverified"),
                     group=response.url,observation_type='search_provider_record')
        if len(hits) >= 10:
            self.notes.append(f"Search window saturated for {handle!r}; exact profile probes still run, without rarity credit")
        from .platform_registry import platforms
        targets=[];fallback_platforms=[]
        completed_targets={canonical(p['profile_url']) for p in self.platform_probes[:self._carried_probe_count]
            if self.expansion is None and p.get('handle')==handle and p.get('profile_url')
            and p.get('state') not in ('queued','loading','interrupted','unattempted')
            and (p.get('requested') or p.get('http_status',0)>0)}
        for platform in platforms():
            if platform_filter is not None and platform.id not in platform_filter:continue
            restricted_kind=platform.auth_required != 'none' or platform.options.get('identifier_kind','handle') != 'handle'
            if restricted_kind:fallback_platforms.append(platform)
            if probes_only and restricted_kind:
                reason=('auth-required' if platform.auth_required!='none' else
                        'identifier-kind:'+platform.options.get('identifier_kind','handle'))
                self.platform_probes.append(dict(platform=platform.id,handle=handle,parent=node.url,
                    state='skipped-by-kind',note=reason,requested=False,identity_claim=False))
                continue
            routes=platform.targets(handle)
            if not routes:
                self.platform_probes.append(dict(platform=platform.id,handle=handle,parent=node.url,
                    state='unsupported-handle' if probes_only else 'not_applicable',note='Handle syntax is not accepted; no URL was invented',
                    requested=False,identity_claim=False))
            for route in routes:
                target=canonical(route)
                if target!=node.url and target not in completed_targets and all(existing!=target for existing,_ in targets):
                    targets.append((target,platform.id))
        async def scoped_searches():
            # Execute searches while probes are in flight, but apply their
            # results in query order after the probe wave has been recorded.
            # Transport still owns provider pacing, request limits and logs.
            observations=[]
            await self.async_skipped_platform_searches(node,fallback_platforms)
            if probes_only:return observations
            for host in ('reddit.com','x.com','wattpad.com','instagram.com','tiktok.com',
                         'archiveofourown.org','deviantart.com','tumblr.com'):
                if (len(self.queries)>=max(0,self.search_limit-7) or self.net.used>=self.net.budget or
                        time.monotonic()-self.started>=self.time_limit):break
                scoped=f'"{handle}" site:{host}'
                if scoped in self.queries:continue
                self.queries.add(scoped)
                result,leads=await self.providers.async_search(scoped)
                observations.append((scoped,host,result,leads))
            return observations
        async def native_soundcloud_search():
            # One native people query per deduplicated expanded handle. The
            # transport enforces the shared request/time budget and pacing.
            if probes_only or self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:
                return None
            from .native_search import soundcloud_people_search
            return await soundcloud_people_search(self.providers,handle)
        semaphore=asyncio.Semaphore(6)
        attempt_offset=len(self.net.http_attempts)
        async def fetch_target(target,platform_id):
            probe_id=digest((node.url+'\n'+target).encode())[:20]
            attempt=dict(probe_id=probe_id,platform=platform_id,handle=handle,parent=node.url,
                profile_url=target,state='queued',requested=False,identity_claim=False,queued_at=now())
            self.platform_probes.append(attempt)
            async with semaphore:
                attempt.update(state='loading',attempted_at=now())
                token=self.net.request_context.set(dict(probe_id=probe_id,platform=attempt['platform'],parent=node.url))
                try:
                    page=self.pages.get(target) or await self.providers.async_profile(target)
                    archive=await self.async_record_archive(target,page.response)
                    if archive is not None:
                        attempt['archive_fallback']=deepcopy(archive)
                    return target,page,attempt
                finally:
                    self.net.request_context.reset(token)
                    count=sum(item.get('probe_id')==probe_id for item in self.net.http_attempts[attempt_offset:])
                    attempt.update(network_requests=count,requested=count>0)
        self.emit_progress(force=True)
        tasks=[asyncio.create_task(fetch_target(target,platform_id)) for target,platform_id in targets]
        scoped_task=asyncio.create_task(scoped_searches())
        native_task=asyncio.create_task(native_soundcloud_search())
        checked=[];published_profile=False
        try:
            for completed in asyncio.as_completed(tasks):
                await asyncio.sleep(0)  # Let the scan deadline cancel a cached-response burst too.
                target,page,attempt=await completed
                checked.append((target,page))
                observation=deepcopy(page.raw.get('registry_observation') or dict(
                    platform=attempt['platform'],handle=handle,profile_url=target,
                    source_url=page.response.url,state=page.response.state,http_status=page.response.status,
                    quote=page.response.body[:1200],fetched_at=page.response.fetched_at,
                    body_hash=page.response.body_hash,note=page.response.note,identity_claim=False))
                attempt.update(observation,finished_at=now())
                child=self.nodes.get(target)
                if page.response.state!='ok':
                    if child:
                        child.state='absent' if page.response.state=='absent' else 'unknown';self.pages[target]=page
                else:
                    origin_page=self.pages[node.url]
                    child=self.add(target,node.url,'handle',origin_page.response,handle,node.hop+1,hard=False,
                        detail='Exact-handle reuse; ownership remains unverified. Rarity credit requires the completed probe window; '
                            f'target existence receipt {page.response.body_hash}. Independent contextual corroboration is still needed.',group=node.url,
                        observation_type='operator_input' if origin_page.response.state=='operator_input' else None)
                    if child:
                        self.pages[target]=page;child.state='ok';child.name,child.text=page.name,page.text;child.facts=page.facts
                if child or len(checked)%8==0:
                    self.stage='Deep dive: platform results arriving' if self.expansion else 'Checking platform handles'
                    self.emit_progress(force=bool(child) and not published_profile)
                    if child:published_profile=True
            scoped_results=await scoped_task
            native_result=await native_task
        finally:
            for task in tasks:
                if not task.done():task.cancel()
            if not scoped_task.done():scoped_task.cancel()
            if not native_task.done():native_task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await asyncio.gather(scoped_task,return_exceptions=True)
            await asyncio.gather(native_task,return_exceptions=True)
            for attempt in self.platform_probes:
                if attempt.get('state') in ('queued','loading'):
                    attempt.update(state='interrupted',finished_at=now(),note='Probe did not finish; no absence inference')
            self.emit_progress(force=True)
        successes=sum(page.response.state=='ok' for _,page in checked)
        if successes>=10:
            self.notes.append(f"Handle {handle!r} appears on at least ten alternative probes; retain observations but suppress handle-only fan-out")
        distinctive=len(handle)>=6 and len(set(handle.casefold()))>=4
        rare=bool(response and response.state=='ok' and 'rewritten' not in response.note and 1<=len(hits)<=3 and successes<=1
            and all(page.response.state in ('ok','absent') for _,page in checked))
        for target,page in checked:
            child=self.nodes.get(target)
            if not child or page.response.state!='ok':continue
            if successes>=10:self.suppressed_handle_targets.add(target)
            if distinctive and rare and self.pages[node.url].response.state=='ok':
                for evidence in child.evidence:
                    if evidence.parent==node.url and evidence.mechanism=='handle' and evidence.quote==handle:
                        evidence.hard=True
                        evidence.detail+=' Completed window: <=3 search hits, <=1 positive alternative and definitive responses from all eligible alternatives; this is bounded rarity, not a global rarity claim.'
        # These discovery results do not assert that a profile exists. Each
        # keeps its actual search receipt and is applied in query order.
        for scoped,host,result,leads in scoped_results:
            outside_scope=0
            for item in leads:
                if not isinstance(item,dict) or not isinstance(item.get('url'),str):continue
                # Search backends can return off-site results even when the
                # recorded query contains a site: operator. Never present such
                # a result as having been found on the requested platform.
                try:
                    parsed=urlsplit(item['url'])
                    result_host=(parsed.hostname or '').rstrip('.').casefold()
                    within_scope=(parsed.scheme in ('http','https') and not parsed.username and
                                  not parsed.password and parsed.port in (None,80,443) and
                                  (result_host==host or result_host.endswith('.'+host)))
                except ValueError:
                    within_scope=False
                if not within_scope:
                    outside_scope+=1
                    continue
                match_kind=handle_search_match(handle,item)
                if not match_kind:continue
                if self.record_indexed_page(item,scoped,result,node.url):continue
                quotation='\n'.join(str(item.get(k) or '') for k in ('title','description')).strip() or item['url']
                self.add(item['url'],node.url,'seed',result,quotation,node.hop+1,hard=False,
                         detail=('Site-scoped search lead for '+scoped+'; '+('separator-delimited handle variant; ' if match_kind=='variant' else '')+'destination and ownership unverified. '+result.note),
                         group=result.url,observation_type='search_provider_record')
            if outside_scope:
                self.notes.append('Site-scoped search '+scoped+' returned '+str(outside_scope)+
                                  ' off-site result(s); excluded from this scoped search. Search may be incomplete.')
        if native_result is not None:
            native_response,native_hits=native_result
            if native_response.state!='ok':
                self.notes.append('SoundCloud native people search for '+repr(handle)+': '+native_response.state+
                                  ' (HTTP '+str(native_response.status)+'); no absence conclusion. '+native_response.note)
            else:
                for item in native_hits:
                    if not isinstance(item,dict) or not isinstance(item.get('url'),str):continue
                    if not handle_search_match(handle,item):continue
                    quotation=item.get('quote')
                    if not isinstance(quotation,str) or not quotation or quotation not in native_response.body:continue
                    self.add(item['url'],node.url,'seed',native_response,quotation,node.hop+1,hard=False,
                             detail='Native SoundCloud people-search result for '+repr(handle)+
                                    '; destination and ownership unverified',group=native_response.url,
                             observation_type='native_platform_search')
        self.emit_progress()

    async def async_pivot_email(self, email, node, response, quotation):
        if "email" in self.disabled:
            return
        pivot=dict(type='public_email_pivot',field='public_email_pivot',value=email,email=email,source_url=response.url,
            source_hash=response.body_hash,fetched_at=response.fetched_at,quote=quotation,
            query=f'"{email}"',search_state='already_queried' if email.casefold() in self.emails else 'queued',
            interpretation='Published email metadata is a search hypothesis; it does not establish mailbox ownership or ownership of returned accounts.',leads=[])
        prior=next((fact for fact in node.facts if fact.get('type')=='public_email_pivot'
                    and fact.get('email','').casefold()==email.casefold()
                    and fact.get('source_hash')==response.body_hash),None)
        if prior is None:node.facts.append(pivot)
        else:pivot=prior
        if email.casefold() in self.emails:return
        reason=self.net.exhaustion_reason()
        if reason:
            pivot.update(search_state='deferred',deferred_reason=reason)
            return
        pivot['search_state']='queued';pivot.pop('deferred_reason',None)
        self.emails.add(email.casefold())
        if self.mode=='live':
            self.notes.append('Public email search is a discovery lead; appearance in a commit or profile does not prove mailbox ownership. Verified-mailbox channels remain separate.')
        matches = await self.async_search(f'"{email}"', node.url, "email", node.hop + 1,pivot=pivot)
        # Check the published address before fetching a search result fan-out.
        # All channels still use this investigation's transport and remaining caps.
        await self.async_public_email_sources(email,source_node=node,source_response=response,
            quotation=quotation,include_mentions=False)
        for child in matches:
            lead=dict(url=child.url,destination_state=child.state,email_published_by_destination=None)
            pivot['leads'].append(lead)
            if self.review_flow and not self.anchored_reader_path(child):
                if child.operator_decision!='excluded':
                    child.operator_decision='needs_review'
                continue
            page = await self.async_inspect(child)
            matching_email=(email.casefold() in (x.casefold() for x in page.emails)
                            if page.response.state=='ok' and page.raw.get('profile_fetch_confirmed',True) else None)
            lead.update(destination_state=page.response.state,email_published_by_destination=matching_email,
                destination_source_url=page.response.url,destination_source_hash=page.response.body_hash,
                destination_fetched_at=page.response.fetched_at)
            for evidence in child.evidence:
                if (evidence.parent==node.url and evidence.mechanism=='email' and
                    evidence.connection.get('query')==pivot['query']):
                    evidence.connection['destination_email_match']=matching_email
            if matching_email:
                # Bind both endpoints with two receipts; original commit remains a source, not proof.
                self.add(child.url, node.url, "email", response, quotation, node.hop + 1,
                         hard=True, detail="Public email exactly matches target profile; unsigned author metadata can be forged", group=node.url)
                self.add(child.url, node.url, "email", page.response, email, node.hop + 1,
                         hard=False, detail="Target publishes the same email; corroborates but does not authenticate commit authorship", group=child.url)
            else:
                self.unconfirmed_email_targets.add(child.url)

    async def async_keybase_reverse(self, node):
        if "proof" in self.disabled or node.platform not in ("github", "web"):
            return
        field = "github" if node.platform == "github" else "domain"
        value = node.handle if field == "github" else urlsplit(node.url).hostname
        r = await self.net.async_get(keybase_url(field, value), api=True)
        d = r.json()
        if not isinstance(d, dict) or d.get("status", {}).get("code") != 0:
            return
        for user in (d.get("them") or [])[:3]:
            if isinstance(user, dict) and user.get("basics", {}).get("username"):
                handle = user["basics"]["username"]
                self.add("https://keybase.io/" + handle, node.url, "proof", r,
                         json.dumps(user.get("basics")), node.hop + 1, hard=False,
                         detail="Keybase reverse lookup is a discovery claim; signatures still require verification")

    async def async_keybase_proofs(self, node, page):
        if "proof" in self.disabled or node.platform != "keybase":
            return
        proofs = (page.raw.get("proofs_summary") or {}).get("all", [])
        for claim in proofs[:5]:
            if not isinstance(claim, dict) or claim.get("proof_type") != 3:
                continue
            handle = claim.get("nametag")
            sig_id = claim.get("sig_id")
            if not handle or not sig_id or not re.fullmatch(r"[a-fA-F0-9]{40,80}", sig_id):
                continue
            sr = await self.net.async_get("https://keybase.io/_/api/1.0/sig/get.json?" + urlencode({"sig_id": sig_id}), api=True)
            data = sr.json()
            if not isinstance(data, dict) or not data.get("sigs"):
                continue
            entry = data["sigs"][0]
            try:
                signed = verify_binding(entry, node.handle, "github", handle,
                                        active_kids(page.raw.get("public_keys") or {}))
                human_url = claim.get("human_url") or entry.get("human_url") or ""
                match = re.fullmatch(r"https://gist\.github\.com/([^/]+)/([a-fA-F0-9]+)(?:/)?", human_url)
                if not match or match[1].casefold() != handle.casefold():
                    raise ValueError("Proof is not an attributable public GitHub gist")
                gr = await self.net.async_get("https://api.github.com/gists/" + match[2], api=True)
                gist = gr.json()
                if not isinstance(gist, dict) or (gist.get("owner") or {}).get("login", "").casefold() != handle.casefold():
                    raise ValueError("Proof gist owner mismatch or inaccessible")
                contents = "\n".join(f.get("content", "") for f in gist.get("files", {}).values() if not f.get("truncated"))
                if re.sub(r"\s+", "", entry["sig"]) not in re.sub(r"\s+", "", contents):
                    raise ValueError("Attributable gist does not contain this signature")
                target=self.add("https://github.com/" + handle, node.url, "proof", sr, signed,
                         node.hop + 1, hard=True, group=node.url,
                         detail=f"Locally verified Ed25519 binding and matching signature on owner-checked {human_url}; "
                                f"gist receipt {gr.body_hash}; active-key/revocation view trusted from Keybase HTTPS, not full Merkle verification")
                if target:
                    for evidence in target.evidence:
                        if (evidence.parent==node.url and evidence.mechanism=='proof' and
                                evidence.source_hash==sr.body_hash and evidence.quote==signed):
                            evidence.type=evidence.strength_tier='verified_cryptographic_proof'
            except (ValueError, TypeError, KeyError) as exc:
                self.failures.append(dict(mechanism="proof", source_url=sr.url, reason=str(exc)))

    async def async_domain_records(self, node):
        if "domain" in self.disabled or node.platform != "web":
            return
        from .model import registrable_domain
        from .providers import EMAIL_RE
        try:host=registrable_domain(node.url)
        except (ValueError,UnicodeError):return
        if host in self.domains or host in {"linktr.ee", "about.me", "beacons.ai"}:
            return
        self.domains.add(host)
        page=await self.providers.async_domain_registration(node.url)
        r=page.response
        fact=dict(type='domain_registration',domain=host,published_host=urlsplit(node.url).hostname,
                  state=r.state,http_status=r.status,source_url=r.url,source_hash=r.body_hash,
                  fetched_at=r.fetched_at,quote=page.raw.get('account_quote',''),reason=r.note,
                  identity_claim=False,interpretation='Registration metadata; not proof of the profile owner')
        if fact not in node.facts:node.facts.append(fact)
        if r.state!='ok':return
        data = r.json()
        if not isinstance(data, dict):
            return
        entities=data.get('entities',[])
        if not isinstance(entities,list):return
        if len(entities)>100:self.notes.append('RDAP registrant entity scan capped at 100 for '+host)
        for entity in entities[:100]:
            if not isinstance(entity,dict) or not isinstance(entity.get('roles'),list) or "registrant" not in entity['roles']:
                continue
            vcard = entity.get("vcardArray", [])
            if not isinstance(vcard,list) or len(vcard) != 2 or not isinstance(vcard[1],list):
                continue
            for field in vcard[1]:
                if isinstance(field,list) and len(field) == 4 and field[0] == "email" and isinstance(field[3], str) and EMAIL_RE.fullmatch(field[3]):
                    # Public registration contacts are uncertain search leads;
                    # never unlock mailbox, breach or registration-enumeration features.
                    email = field[3]
                    if not any(token in email.casefold() for token in ('redact','privacy','proxy')):
                        matches = await self.async_search(f'"{email}"', node.url, "domain", node.hop + 1)
                        for child in matches:
                            self.add(child.url, node.url, "domain", r, json.dumps(field,ensure_ascii=False), node.hop + 1, hard=False,
                                     detail="Public registrant email pivot; domain registration alone does not prove account ownership")

    def record_reference_document(self,target,owner,response,quotation,schedule=True):
        target=public_url(target)
        if not target:return None
        key=canonical(target)
        source_document=self.document_queue.get(canonical(response.url),{})
        resource_depth=source_document.get('resource_depth',0)+1
        source_path=urlsplit(owner.url).path.rstrip('/')
        owned_about=(urlsplit(target).hostname==urlsplit(owner.url).hostname and
                     urlsplit(target).path.rstrip('/') in tuple(source_path+suffix for suffix in ('/about','/contact','/links')))
        eligible=schedule and owner.hop<self.max_hops and resource_depth<=self.max_waves
        reference=dict(parent=owner.url,source_url=response.url,source_hash=response.body_hash,
                       fetched_at=response.fetched_at,quote=quotation)
        document=self.evidence_pages.setdefault(key,dict(url=target,title=target,kind='linked_document',parent=owner.url,
            quote=quotation,observation_source_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
            destination_fetched=False,published_links=[],published_references=[],queries=[],
            interpretation='Published document reference; not an account or an ownership claim'))
        references=document.setdefault('published_references',[])
        if reference not in references:references.append(reference)
        if key not in self.document_queue:
            self.document_queue[key]=dict(url=target,parent=owner.url,hop=owner.hop+1,
                resource_depth=resource_depth,owned_about_page=owned_about,
                state='queued' if eligible else 'hop_limit' if schedule else 'reference_only',
                reason='' if eligible else 'No authorized profile expansion' if not schedule else 'Maximum hop or document depth reached')
        elif eligible and self.document_queue[key]['state'] in ('reference_only','hop_limit'):
            self.document_queue[key].update(state='queued',reason='')
        return self.document_queue[key]

    async def async_fetch_document(self,entry):
        if entry['state']!='queued':return
        if entry.get('resource_depth',1)>self.max_waves or entry['hop']>self.max_hops:
            entry.update(state='hop_limit',reason='Maximum hop or document depth reached');return
        stopped=self.net.exhaustion_reason()
        if stopped:
            entry.update(state='deadline_exhausted' if 'deadline' in stopped.lower() else 'budget_exhausted',reason=stopped)
            return
        owner=self.nodes.get(entry['parent'])
        if not owner or owner.operator_decision=='excluded' or owner.namesake_status=='excluded':
            entry.update(state='excluded',reason='Source profile was excluded');return
        entry['state']='loading';self.stage='Reading linked documents';self.emit_progress()
        page=await self.providers.async_profile(entry['url'])
        response=page.response;entry.update(state=response.state,reason=response.note,source_hash=response.body_hash,
            fetched_at=response.fetched_at,http_status=response.status,source_url=response.url)
        document=self.evidence_pages[canonical(entry['url'])]
        document.update(kind='linked_document',quote=page.text[:1500] or response.note or page.name,
            observation_source_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
            reader_state=response.state,destination_fetched=bool(response.status),
            interpretation='Linked document fetched once for outbound references; its links are not attributed to the subject')
        document['published_links']=[dict(url=link[0],quote=link[1],ownership_claim=False) for link in page.links]
        if response.state!='ok':return
        if entry.get('owned_about_page'):
            self.add_page_links(owner,page)
            return
        from .platform_registry import identify_profile
        for target,quotation,*_ in page.links:
            try:registered=identify_profile(target)
            except (ValueError,TypeError):continue
            if not registered or canonical(target)==owner.url:continue
            child=self.add(target,owner.url,'crosslink',response,quotation,owner.hop+1,hard=False,group=entry['url'],
                observation_type='external_document_reference',
                detail='Profile URL referenced by an external document; no ownership claim or subject attribution')
            if child:
                child.labels=list(dict.fromkeys([*child.labels,'external_document_reference']))
                for evidence in child.evidence:
                    if evidence.source_hash==response.body_hash and evidence.quote==quotation and not evidence.hard:
                        evidence.type='external_document_reference'

    async def async_process_documents(self):
        while True:
            pending=[entry for entry in self.document_queue.values() if entry['state']=='queued']
            if not pending:break
            pending.sort(key=lambda entry:(not entry.get('owned_about_page'),entry.get('resource_depth',1),entry['url']))
            entry=pending[0]
            await asyncio.sleep(0)
            await self.async_fetch_document(entry)
            self.emit_progress()

    def add_page_links(self, node, page):
        """Follow ownership claims, not unrelated directory neighbors or site navigation."""
        for link in page.links:
            target, quotation, ownership = link[:3]
            connection = link[3] if len(link) > 3 else None
            if self.record_published_document(target,node.url,page.response,quotation):
                continue
            try:
                platform, _ = identity(target)
                if canonical(target) == node.url:
                    continue
                if public_url(target)==public_url(page.url):continue
                source_path = urlsplit(node.url).path.rstrip("/")
                target_path = urlsplit(target).path.rstrip("/")
                same_host = urlsplit(target).hostname == urlsplit(node.url).hostname
                personal_page = same_host and not source_path and target_path in ("/about", "/contact", "/links")
                profile_page = same_host and bool(source_path) and target_path in (
                    source_path + "/about", source_path + "/contact", source_path + "/links")
            except (ValueError, TypeError):
                continue
            mechanism = "domain" if node.platform == "web" else "crosslink"
            if platform=='web' and not ownership:
                self.record_reference_document(target,node,page.response,quotation,
                    schedule=node.provided_seed or node.operator_decision=='approved' or node.namesake_status in ('context_match','self_declared_link') or self.anchored_reader_path(node))
                continue
            if node.platform == 'web' and source_path and not ownership and not self.anchored_reader_path(node) and node.namesake_status!='context_match':
                self.notes.append('Uncorroborated web page: omitted an outbound account pivot without an explicit personal ownership claim: '+target)
                continue
            if ownership and not connection:
                connection = dict(provider=node.platform, source_account=node.url, source_url=page.response.url,
                                  source_hash=page.response.body_hash, fetched_at=page.response.fetched_at,
                                  service=platform, account_id=canonical(target), identifier_kind='profile_url',
                                  display_name=identity(target)[1], target_url=target,
                                  provider_verified=None, relation='published_ownership_claim', quote=quotation,
                                  resolution='Published profile URL; not an immutable account ID', identity_probability=None)
            if connection:
                connection = dict(connection, target_url=target, source_account_url=node.fetch_url or node.url)
            if connection and mechanism not in self.disabled:
                key = (node.url, connection['service'], connection['account_id'])
                previous = self.connections.get(key)
                if not previous or previous.get('provider_verified') is not True or connection.get('provider_verified') is True:
                    self.connections[key] = connection
            self.add(target, node.url, mechanism, page.response, quotation, node.hop + 1,
                     hard=ownership, group=('https://steamcommunity.com/profiles/' + page.raw['account_id']
                         if node.platform == 'steam' and page.raw.get('account_id') else node.url), connection=connection,
                     detail=("Provider-reported connection; verification flag is not a human-identity probability" if connection else
                             "Explicit profile ownership link" if ownership else "Outbound link; ownership is unproven"))

    async def async_expand(self, node, page, *, defer_handle_probes=False):
        if node.hop >= self.max_hops:
            return
        self.add_historical_links(node,page)
        root_only = all(e.parent == self.root for e in node.evidence)
        seed_reference = page.name + " " + page.text + " " + node.url.replace("-", " ") + " " + " ".join(
            e.quote for e in node.evidence if e.parent == self.root)
        compact_name = "".join(words(self.subject["name"]))
        named_handle = len(compact_name) >= 6 and compact_name in "".join(words(node.handle))
        if root_only and not node.provided_seed and node.namesake_status!='context_match' and node.operator_decision!='approved' and not named_handle and not contains(seed_reference, self.subject["name"]) and not (self.email_privacy and self.email_evidence_chain(node)):
            self.notes.append(f"Did not expand {node.url}: the search hit has no target-name or linked-account evidence")
            return
        if page.response.state != "ok":
            # A readable handle from a discovered URL is still an exact-probe
            # hypothesis. An inaccessible source cannot establish hard linkage.
            await self.async_read_profile_evidence(node)
            if not defer_handle_probes and not self.handle_waves_complete and (self.anchored_reader_path(node) or named_handle or node.namesake_status=='context_match'):
                await self.async_probe_handle(node)
            return
        if node.url in self.suppressed_handle_targets and all(
            e.mechanism in ("handle", "context") for e in node.evidence
        ):
            self.notes.append(f"Suppressed handle-only fan-out from {node.url}; independent linkage is required")
            return
        extras = []
        if node.platform == "github" and ("crosslink" not in self.disabled or "email" not in self.disabled):
            # Read the account's own published fields before deciding whether
            # its evidence justifies further identity pivots.
            extras = self.hub_profile_content.get(node.url)
            if extras is None:extras = await self.providers.async_profile_content(node.handle)
            if 'crosslink' not in self.disabled and (node.provided_seed or node.operator_decision=='approved'):
                extras+=await self.providers.async_repository_content(node.handle)
            for extra in extras:
                for fact in extra.facts:
                    if fact.get('type')=='self_declaration' and fact not in node.facts:
                        node.facts.append(fact)
                if extra.raw.get('content_kind','').startswith('repository_'):
                    document_url=extra.raw['document_url']
                    self.evidence_pages[document_url]=dict(url=document_url,title=extra.raw.get('repository','Public repository inventory'),
                        kind=extra.raw['content_kind'],parent=node.url,quote=extra.text[:1500],
                        observation_source_url=extra.response.url,source_hash=extra.response.body_hash,fetched_at=extra.response.fetched_at,
                        destination_fetched=False,retrieval='GitHub public API',published_links=extra.raw.get('published_links',[]),
                        interpretation='Public repository content owned by the source account; project references are not personal-identity proof')
                if extra.raw.get('context_is_biographical',True) and contains(node.name + " " + extra.text, self.subject["name"]) and any(
                    contains(extra.text, value) for key, value in self.subject["context"].items()
                    if key in ("college", "city", "employer", "graduation_year")):
                    self.add(node.url, self.root, "context", extra.response, extra.text, 0,
                             detail="Profile README matches the seed name and context", group=node.url)
                self.add_page_links(node, extra)
        if not self.anchored_reader_path(node) and node.namesake_status!='context_match':
            # Existence/name similarity alone does not authorize treating a
            # search hit's other usernames or commit authors as this subject.
            # Preserve its explicitly published links as an uncertain branch.
            self.add_page_links(node,page)
            if node.url in self.unconfirmed_email_targets:
                self.notes.append('Email-search proposal has no published email match or independent linkage; public profile fields retained without email/commit pivots: ' + node.url)
            self.notes.append('Uncorroborated search lead: followed published links only; skipped guessed-handle and commit/email pivots for '+node.url)
            return
        self.recalculate()
        if node.score < 0.28 and node.operator_decision!='approved' and node.namesake_status not in ('context_match','self_declared_link') and not (self.email_privacy and self.email_evidence_chain(node)):
            self.notes.append(f"Did not expand {node.url}: insufficient support ({node.score:.2f})")
            return
        self.add_page_links(node, page)
        if "email" not in self.disabled:
            for extra in extras:
                for email in extra.emails:
                    await self.async_pivot_email(email, node, extra.response, email)
        if "email" not in self.disabled:
            for email in page.emails:
                await self.async_pivot_email(email, node, page.response, page.raw.get('email_quotes',{}).get(email,email))
            if node.platform == "github":
                for email, response, quotation in await self.providers.async_commits(node.handle):
                    await self.async_pivot_email(email, node, response, quotation)
        await self.async_keybase_reverse(node)
        await self.async_keybase_proofs(node, page)
        await self.async_domain_records(node)
        if not defer_handle_probes and not self.handle_waves_complete:await self.async_probe_handle(node)
        node.expanded = True

    def coverage_matrix(self):
        """One honest row per queued handle and registered platform."""
        from .platform_registry import platforms
        result=[]
        records_by_source={}
        for probe in self.platform_probes:
            records_by_source.setdefault((probe.get('parent'),probe.get('handle'),probe.get('platform')),[]).append(probe)
        queued_sources={(q['handle'],q['parent']):q for q in self.wave_probe_queue}
        # Continuations can probe an approved profile outside the original
        # seeded wave scheduler. Those attempts still need coverage cells.
        for probe in self.platform_probes[self._carried_probe_count:]:
            if probe.get('handle') and probe.get('parent'):
                queued_sources.setdefault((probe['handle'],probe['parent']),probe)
        for queued in queued_sources.values():
            handle,parent=queued['handle'],queued['parent']
            for platform in platforms():
                records=records_by_source.get((parent,handle,platform.id),[])
                matches_source=(parent in self.nodes and self.nodes[parent].handle==handle and self.nodes[parent].platform==platform.id)
                source=self.pages.get(parent) if matches_source else None
                if source and source.response.state=='ok':
                    response=source.response
                    result.append(dict(handle=handle,platform=platform.id,result=response.state,http_status=response.status,
                                       url=parent,fetched_at=response.fetched_at,reason='Source profile observation'))
                elif records:
                    p=next((p for p in records if p.get('state')=='ok'),records[-1])
                    state=p.get('state','unknown');reason=p.get('note','');status=p.get('http_status',0)
                    if state in ('queued','loading','interrupted') and self.wave_stop_reason:
                        state='deadline_exhausted' if 'deadline' in self.wave_stop_reason.lower() else 'budget_exhausted';reason=self.wave_stop_reason
                    elif 'budget exhausted' in str(reason).lower():state='budget_exhausted'
                    elif 'deadline exhausted' in str(reason).lower():state='deadline_exhausted'
                    elif state=='blocked' and 'robots.txt disallows' in str(reason).lower():state='blocked_by_robots'
                    row=dict(handle=handle,platform=platform.id,result=state,http_status=status,
                             url=p.get('profile_url',''),fetched_at=p.get('fetched_at',''),reason=reason)
                    fallback=self.platform_searches.get(platform.id)
                    if fallback:
                        row['search_fallback']=deepcopy(fallback)
                        if state=='skipped-by-kind' and (reason=='auth-required' or reason.startswith('identifier-kind:')):
                            row['probe_state']=state
                            row['result']=('unverified_lead_from_search' if fallback.get('lead_urls') else 'search_no_profile_lead') if fallback['state']=='ok' else fallback['state']
                            row['http_status']=fallback.get('http_status',0)
                            row['reason']=reason+'; site search: '+(fallback.get('reason') or row['result'])
                    result.append(row)
                elif matches_source and parent in self.pages:
                    response=self.pages[parent].response
                    result.append(dict(handle=handle,platform=platform.id,result=response.state,http_status=response.status,
                                       url=parent,fetched_at=response.fetched_at,reason='Source profile observation'))
                else:
                    result.append(dict(handle=handle,platform=platform.id,
                        result=('deadline_exhausted' if 'deadline' in self.wave_stop_reason.lower() else 'budget_exhausted') if self.wave_stop_reason else 'pending',http_status=0,url='',fetched_at='',
                        reason=self.wave_stop_reason or 'Not yet attempted'))
        carried={(row['handle'],row['platform']):deepcopy(row) for row in self.carried_coverage}
        fresh={(p.get('handle'),p.get('platform')) for p in self.platform_probes[self._carried_probe_count:]}
        fresh.update((self.nodes[url].handle,self.nodes[url].platform) for url in self.pages if url in self.nodes)
        for row in result:
            key=(row['handle'],row['platform'])
            if key not in carried or key in fresh:carried[key]=row
        return list(carried.values())

    def result(self, final=False):
        return self.net.redact_credentials(self._result(final))

    def _result(self, final=False):
        if self.public_web_state is not None:
            from .public_pipeline import public_result
            return public_result(self, final)
        self.recalculate()
        connections = audit_connections(self.connections.values())
        graph = graph_dict(self.nodes)
        if 'crosslink' not in self.disabled:
            graph = add_identifier_nodes(graph,connections,self.max_nodes,self.max_hops)
        unresolved = [e for e in self.net.events if e["state"] not in ("ok", "absent") or "incomplete" in e["note"].lower()]
        pending_connections = any(c.get('resolution_status') not in (None,'resolved') for c in self.connections.values())
        supported = [n for n in self.nodes.values() if n.tier in ("high", "probable")]
        if not final:
            state = "loading"
        elif not self.nodes:
            # A newly accepted email seed has a real root, but no discovery
            # wave has run yet. Missing offline receipts are not a scan
            # failure; keep this state resumable and distinguish it from a
            # live channel that actually attempted and failed.
            seed_only = (self.email_privacy and self.mode == 'offline' and
                         self.net.used == 0 and not self.evidence_pages and
                         not self.wave_probe_queue and
                         not any(channel.get('rows') for channel in self.email_channels))
            state = ('pending' if seed_only else
                     'partial' if self.email_privacy and any(c.get('rows') for c in self.email_channels)
                     else "error" if unresolved else "empty")
        elif not supported:
            state = "insufficient-evidence"
        else:
            state = "partial" if unresolved or pending_connections or graph.get('identifier_nodes_omitted') else "complete"
        review_pending=sum(n.operator_decision=='needs_review' for n in self.nodes.values())
        if final and review_pending:
            state='awaiting-review'
        if final and state=='complete' and (self.wave_stop_reason or self.deferred_leads or any(r.get('state')=='unattempted' for r in self.expansion_queue) or any(c['state'] not in ('ok','no_match') for c in self.email_channels) or any(d['state'] not in ('ok','absent','reference_only','excluded','not_selected_for_expansion') for d in self.document_queue.values())):
            state='partial'
        expansion_history=deepcopy(self.expansion_history)
        expansion_ledger=None
        expansion=None
        if self.expansion:
            findings=[edge for edge in graph['edges'] if edge['id'] not in self._expansion_baseline_evidence]
            new_urls=sorted(set(self.nodes)-self._expansion_baseline_urls)
            new_facts=[dict(profile_url=item.url,fact=deepcopy(fact)) for item in self.nodes.values()
                       for fact in item.facts if json.dumps(fact,sort_keys=True) not in self._expansion_baseline_facts]
            if final and not self.expansion.get('completed_at'):self.expansion['completed_at']=now()
            expansion=dict(self.expansion,run_id=self.expansion['id'],state=state,requests=self.net.used,
                new_profile_urls=new_urls,new_evidence_ids=[edge['id'] for edge in findings],new_fact_count=len(new_facts),
                seed_expanded=self.nodes[self.expansion['seed_url']].expanded)
            expansion_history.append(expansion)
            expansion_ledger=dict(self.expansion_ledger,findings=findings,profile_facts=new_facts,
                probe_records=deepcopy(self.platform_probes[self._expansion_probe_offset:]),
                events=deepcopy(self.net.events[self._expansion_event_offset:]))
        for item in graph['nodes']:
            history=[entry for entry in expansion_history if entry.get('seed_url')==item['url']]
            item['deep_dive_ids']=[entry['id'] for entry in history]
            item['deep_dive_state']=history[-1].get('state') if history else 'unexpanded'
        result = dict(subject_id=self.subject_id, subject_name=self.subject["name"], mode=self.mode,
                    subject_context=self.subject['context'],review_of=self.review_of,review_required=self.review_flow or bool(review_pending),
                    review_pending=review_pending,reader_attempts=sorted(self.reader_attempts),
                    stage=('Waiting for your profile selection' if state=='awaiting-review' else self.wave_stop_reason or 'Finished') if final else self.stage,
                    elapsed_seconds=round(time.monotonic()-self.started, 2),
                    synthetic=self.subject.get("synthetic", False), state=state, created_at=now(),
                    search_provider=self.providers.search_provider,
                    engine_version=__version__, engine_source_sha256=self.code_hash,
                    platform_registry_sha256=self.registry_hash,
                    expansion=expansion,expansion_history=expansion_history,expansion_ledger=expansion_ledger,
                    consent_method=self.subject.get("consent_method", "document-hash"),
                    consent_sha256=self.subject["consent_sha256"], consent_at=self.subject["consent_at"],
                    operator_confirmations=deepcopy(self.operator_confirmations),
                    disabled=sorted(self.disabled),use_prior_hints=self.use_prior_hints, graph=graph,
                    events=self.net.events, http_attempts=deepcopy(self.net.http_attempts), notes=sorted(set(self.notes)), proof_failures=self.failures,
                    connections=connections,
                    evidence_pages=list(self.evidence_pages.values()),
                    document_queue=deepcopy(list(self.document_queue.values())),
                    archive_observations=list(self.archive_observations.values()),
                    platform_probes=self.platform_probes,
                    platform_searches=self.platform_searches,
                    site_search_pause=self.site_search_pause,
                    self_declarations=[dict(fact,source_profile=node.url) for node in self.nodes.values()
                                       for fact in node.facts if fact.get('type')=='self_declaration'],
                    wave2_queue_ordered=deepcopy(self.wave2_queue_ordered),
                    wave3_queue_ordered=deepcopy(self.wave3_queue_ordered),
                    wave_probe_queue=deepcopy(self.wave_probe_queue),
                    wave_stop_reason=self.wave_stop_reason,
                    wave3_reason=self.wave3_reason,
                    handled_handles=sorted(self.handles),
                    coverage_matrix=self.coverage_matrix(),email_channels=deepcopy(self.email_channels),
                    public_email_addresses_checked=sorted(self.public_email_addresses_checked),
                    scan_profile=self.scan_profile,expansion_policy='email_evidence_or_context' if self.email_privacy else 'all_readable' if self.expand_readable else 'context_review',
                    expansion_queue=deepcopy(self.expansion_queue),deferred_leads=deepcopy(self.deferred_leads),
                    requests=self.prior_requests+self.net.used,phase_requests=self.net.used, queries=sorted(self.queries),
                    limits=dict(requests=self.request_limit,seconds=self.time_limit,waves=self.max_waves, nodes=self.max_nodes, hops=self.max_hops, searches=self.search_limit),
                    warning=(str(review_pending)+' profiles need your confirmation; no deeper requests will run for them' if state=='awaiting-review' else
                    'Seed accepted; no discovery waves run yet' if state=='pending' else
                    'Pending profiles were skipped by the operator; no further scanning requests ran' if self.operator_selection_count==0 and self.net.used==0 else
                    "Insufficient evidence to identify accounts confidently" if not supported else
                    "Support scores are uncalibrated; review source evidence before accepting identity"))
        if self.email_privacy:
            from .email_discovery import registration_table
            result['email_registration_table']=registration_table(self.email_channels)
            result['email_discovery_evidence']=deepcopy(self.email_discovery_evidence)
            result['email_search_coverage']=[deepcopy(item) for channel in self.email_channels
                for item in channel.get('query_coverage',[])]
            result['coverage_matrix'].extend(dict(kind='email_search',handle=self.email_privacy.sha256,
                platform='web_search',result=item['state'],http_status=item.get('http_status',0),url=item.get('source_url',''),
                fetched_at=item.get('fetched_at',''),query=item['query'],reason=item.get('reason',item['state']))
                for item in result['email_search_coverage'])
            result['email_wave2_queue']=[dict(handle=q['handle'],source=q.get('source','public_page'),
                evidence_type=q['email_evidence_type'],evidence_url=q['evidence_url'])
                for q in self.wave_probe_queue if q.get('email_evidence_type')]
            public_pages={row['page_url'] for row in self.email_discovery_evidence}
            for node in result['graph']['nodes']:
                if node['url'] in public_pages and node['platform']=='web':
                    node['kind']='public_page'
                    node.setdefault('calculation',{})['identity_probability']=None
            self.append_email_handle_graph(result['graph'])
            result=self.email_privacy.export(result,self.root)
        return result

    def run(self):
        return run_sync(self.async_run())

    def probe_handle(self, node):
        return run_sync(self.async_probe_handle(node))

    def expand(self, node, page):
        return run_sync(self.async_expand(node, page))

    def anchored_self_declaration(self,node,fetched_only=True):
        return next((e for e in node.evidence
                          if (e.strength_tier=='self_declaration_plus_fetch_confirmation' and e.hard or
                              not fetched_only and e.strength_tier=='self_declaration_plus_handle_match')
                          and e.target==node.url and e.parent in self.nodes
                          and self.nodes[e.parent].namesake_status!='excluded'
                          and self.anchored_reader_path(self.nodes[e.parent])),None)

    def anchored_profile_claim(self,node):
        return next((e for e in node.evidence if e.hard and e.mechanism in ('crosslink','domain')
            and e.connection.get('relation')=='published_ownership_claim' and e.parent in self.nodes
            and self.nodes[e.parent].operator_decision!='excluded' and self.nodes[e.parent].namesake_status!='excluded'
            and self.anchored_reader_path(self.nodes[e.parent])),None)

    @staticmethod
    def unattributed_profile_reference(node):
        """A mention or ordinary link is not an account-ownership declaration."""
        return (node.operator_decision!='approved' and
                any(e.type=='external_document_reference' or
                    (e.mechanism in ('crosslink','domain') and not e.hard) for e in node.evidence) and
                not any(e.hard and e.mechanism in ('crosslink','domain','proof') for e in node.evidence))

    def explicit_context_mismatches(self,values):
        """Missing fields are unknown; compare only published structured fields."""
        from .namesake import context_mismatches
        return context_mismatches(values, self.subject.get('context', {}))

    async def async_context_gate(self,node,page):
        if self.email_privacy and getattr(node,'platform','')=='email_handle':
            return self.email_evidence_chain(node)
        if (self.email_privacy and page.response.state=='ok' and page.raw.get('context_is_biographical',True)
                and not self.email_evidence_chain(node)):
            published=next((value for value in page.emails if value.casefold()==self.email_privacy.address.casefold()),None)
            if published:
                quotation=page.raw.get('email_quotes',{}).get(published) or published
                self.add(node.url,self.root,'email',page.response,quotation,node.hop,
                    connection={'email_seed_sha256':self.email_privacy.sha256},observation_type='public_email_record',
                    detail='The fetched account-scoped profile publishes the seed email; human identity remains unverified.')
        accepted=await self.async_profile_context_gate(node,page)
        if not self.email_privacy or node.provided_seed or node.namesake_status=='excluded':return accepted
        if page.response.state=='ok' and self.email_evidence_chain(node):
            node.namesake_status='email_evidence_chain'
            node.namesake_reason='A fetched public observation links this lead to the email seed; identity remains unverified.'
            return True
        if not accepted:
            node.namesake_status='possible_namesake'
            node.namesake_reason='No matching context or fetched email-evidence chain; expansion withheld.'
        return accepted

    async def async_profile_context_gate(self,node,page):
        """Check fetched profile context before non-seed expansion; not an identity claim."""
        if node.operator_decision=='excluded':
            return False
        if node.provided_seed:
            node.namesake_status='seed_exempt'
            node.namesake_reason='Operator-supplied starting profile.'
            return True
        declaration=self.anchored_self_declaration(node,fetched_only=False)
        if (declaration and page.response.state=='ok' and
                page.raw.get('profile_fetch_confirmed',True)):
            declaration.type=declaration.strength_tier='self_declaration_plus_fetch_confirmation'
            declaration.hard=True
            if 'destination fetch confirmed' not in declaration.detail:
                declaration.detail+='; destination fetch confirmed by '+page.response.url+' SHA-256 '+page.response.body_hash
            node.namesake_status='self_declared_link'
            node.namesake_reason=('A quoted self-declaration from '+declaration.parent+
                                  ' links to this fetched account; expansion is allowed, '
                                  'human identity remains unverified.')
            return True
        claim=self.anchored_profile_claim(node)
        if claim and page.response.state=='ok' and page.raw.get('profile_fetch_confirmed',True):
            node.namesake_status='self_declared_link'
            node.namesake_reason=('A published account-ownership field from '+claim.parent+
                ' links to this fetched profile; expansion is allowed, human identity remains unverified.')
            if not claim.strength_tier:
                try:structured=isinstance(json.loads(claim.quote),dict)
                except (ValueError,TypeError):structured=False
                claim.type=claim.strength_tier='platform_field' if structured else 'bio_link_plus_fetch_confirmation'
            return True
        if node.platform=='github':
            def github_fields(candidate):
                response=candidate.response
                raw=candidate.raw
                parsed=urlsplit(response.url)
                if (response.state!='ok' or parsed.hostname!='api.github.com' or
                    unquote(parsed.path).casefold()!=('/users/'+node.handle).casefold() or
                    not isinstance(raw,dict) or raw.get('type')!='User' or
                    not isinstance(raw.get('login'),str) or raw['login'].casefold()!=node.handle.casefold()):
                    return None
                fields={key:raw.get(key) for key in ('name','bio','company','location','blog')}
                return fields if all(value is None or isinstance(value,str) for value in fields.values()) else None
            checked=github_fields(page)
            if checked is None:
                page=await self.providers.async_profile(node.fetch_url or node.url)
                checked=github_fields(page)
                if checked is not None:
                    self.pages[node.url]=page
                    self.record_email_destination(node,page)
                    node.state=page.response.state
                    node.name,node.text=page.name or node.name,page.text
            if checked is None:
                node.namesake_status='context_unavailable'
                node.namesake_reason='The bound full GitHub profile was unavailable; identity remains unresolved.'
                return False
            tokens={token for value in self.subject.get('context',{}).values()
                    if isinstance(value,str) for token in words(value) if len(token)>=3 or token.isdigit()}
            matched=sorted({token for key,value in checked.items() if key!='name' and value
                            for token in words(value) if token in tokens})
            expected=words(self.subject.get('name',''));observed=words(checked.get('name') or '')
            name_match=bool(expected and observed and (set(expected)<=set(observed) or
                            handle_distance(''.join(expected),''.join(observed))<0.3))
            unbound_reference=self.unattributed_profile_reference(node) and not name_match
            conflicts=self.explicit_context_mismatches(checked)
            hard_conflict={'city','employer'}<={item['subject_field'] for item in conflicts}
            decision='excluded' if hard_conflict else 'context_unavailable' if unbound_reference else 'context_match' if matched else 'possible_namesake'
            fact=dict(field='github_context_fields',value=checked,source_url=page.response.url,
                      source_hash=page.response.body_hash,fetched_at=page.response.fetched_at,
                      quote=json.dumps(checked,ensure_ascii=False),quote_format='parsed GitHub profile fields',
                      matched_context_tokens=matched,identity_probability=None)
            if fact not in node.facts:node.facts.append(fact)
            check=dict(type='namesake_check',field='namesake_check',fields_checked=list(checked),fields_values=checked,
                        tokens_found=matched,context_mismatches=conflicts,tokens_conflicting=conflicts,
                        fields_missing=[key for key,value in checked.items() if not value],
                        at=page.response.fetched_at,decision=decision,source_url=page.response.url,
                       source_hash=page.response.body_hash,fetched_at=page.response.fetched_at,
                       quote=json.dumps(checked,ensure_ascii=False),identity_probability=None)
            if check not in node.facts:node.facts.append(check)
            if hard_conflict or not matched or unbound_reference:
                node.namesake_status=decision
                node.namesake_reason=('Published structured context conflicts with the subject: '+json.dumps(conflicts,ensure_ascii=False) if conflicts else
                                     'An external document or unclaimed outbound link references this profile, but its name does not match the subject; shared context terms do not attribute the reference to the person.' if unbound_reference else
                                     'Name matches but no supplied context token appeared in the checked GitHub bio, company, location or blog; further expansion stopped.'
                                     if name_match else 'Neither the supplied name nor a context token matched the checked GitHub profile; further expansion stopped.')
                return False
            node.namesake_status='context_match'
            node.namesake_reason='GitHub profile contains token(s): '+', '.join(matched)+'; ownership remains unverified. Source: '+page.response.url
            return True
        tokens={token for key,value in self.subject.get('context',{}).items()
                if key in ('occupation','city','college','employer','graduation_year','age_band') and isinstance(value,str)
                for token in words(value) if len(token)>=3 or token.isdigit()}
        if not tokens:
            node.namesake_status='context_unavailable'
            node.namesake_reason='No usable subject context was supplied; profile identity remains unresolved.'
            return False
        text='';source=''
        if page.response.state=='ok' and page.raw.get('context_is_biographical',True):
            text=' '.join((page.name or '',page.text or ''))
            source=page.response.url
        response=None;records=[]
        if not text.strip() and node.observed_urls:
            response,records=await self.async_read_profile_evidence(node,allow_expansion=False)
            if (response and response.state=='ok' and records and focal_profile_record(node,records[0])
                    and records[0].get('state','ok')=='ok'):
                text=records[0].get('text','');source=records[0].get('url','')
        if not text.strip():
            node.namesake_status='context_unavailable'
            node.namesake_reason='Profile content was inaccessible or empty; no absence or identity conclusion.'
            return False
        matching=sorted(tokens.intersection(words(text)))
        expected=words(self.subject.get('name',''))
        observed=words(page.name) if page.response.state=='ok' and page.name else []
        name_match=bool(expected and (set(expected)<=set(observed) if observed else contains(text,self.subject.get('name',''))))
        unbound_reference=self.unattributed_profile_reference(node) and not name_match
        values=dict(name=page.name if observed else '',bio=text,company=page.raw.get('company'),
                    location=page.raw.get('location'),blog=page.raw.get('blog'))
        if isinstance(page.raw.get('college'),str):values['college']=page.raw['college']
        conflicts=self.explicit_context_mismatches(values)
        hard_conflict={'city','employer'}<={item['subject_field'] for item in conflicts}
        decision='excluded' if hard_conflict else 'context_unavailable' if unbound_reference else 'context_match' if matching else 'possible_namesake'
        provenance=response if response and records else page.response
        check=dict(type='namesake_check',field='namesake_check',fields_checked=list(values),fields_values=values,
                    tokens_found=matching,context_mismatches=conflicts,tokens_conflicting=conflicts,
                    fields_missing=[key for key,value in values.items() if not value],
                    at=provenance.fetched_at,decision=decision,source_url=source,source_hash=provenance.body_hash,
                   fetched_at=provenance.fetched_at,quote=json.dumps(values,ensure_ascii=False),identity_probability=None)
        if check not in node.facts:node.facts.append(check)
        if hard_conflict or not matching or unbound_reference:
            node.namesake_status=decision
            node.namesake_reason=('Published structured context conflicts with the subject: '+json.dumps(conflicts,ensure_ascii=False) if conflicts else
                                 'An external document or unclaimed outbound link references this profile, but its name does not match the subject; shared context terms do not attribute the reference to the person.' if unbound_reference else
                                 'Name matches but no supplied context token was found in the retrieved profile; further expansion stopped.'
                                 if name_match else 'Neither the supplied name nor a context token matched the retrieved profile; further expansion stopped.')
            return False
        node.namesake_status='context_match'
        node.namesake_reason='Retrieved profile contains context token(s): '+', '.join(matching)+'; ownership remains unverified. Source: '+source
        if response and records:
            self.consume_public_records(node,response,records,[],profile_authorized=True,
                expand=node.operator_decision!='needs_review')
        return True

    async def async_process_queue(self, anchored_only=False, seed_only=False, declarations_only=False, *, defer_handle_probes=False):
        deferred=[]
        while self.queue and time.monotonic() - self.started < self.time_limit:
            if self.email_privacy and self.net.exhaustion_reason():
                self.wave_stop_reason=self.net.exhaustion_reason()
                break
            await asyncio.sleep(0)
            self.store.authorize(self.subject_id, self.mode)
            entry=heapq.heappop(self.queue)
            _, _, url = entry
            if seed_only and not self.nodes[url].provided_seed:
                deferred.append(entry)
                continue
            if declarations_only and not self.anchored_self_declaration(self.nodes[url],fetched_only=False):
                deferred.append(entry)
                continue
            self.queued.discard(url)
            node = self.nodes[url]
            if node.expanded:
                continue
            if node.operator_decision=='excluded' or node.namesake_status=='excluded':
                continue
            page = await self.async_inspect(node)
            if not await self.async_context_gate(node,page):
                self.emit_progress()
                continue
            if node.operator_decision=='needs_review':
                if node.namesake_status!='self_declared_link':
                    deferred.append(entry);self.queued.add(url);self.emit_progress()
                    continue
                node.operator_decision=''
            if declarations_only or defer_handle_probes:
                await self.async_expand(node, page, defer_handle_probes=True)
            else:
                await self.async_expand(node, page)
            self.emit_progress()
        queued_urls={entry[2] for entry in self.queue}
        for entry in deferred:
            if entry[2] not in queued_urls:
                heapq.heappush(self.queue,entry);queued_urls.add(entry[2])
        if self.queue and time.monotonic()-self.started>=self.time_limit:
            if not seed_only:self.notes.append("Investigation stopped at wall-clock budget; queued candidates remain visible")

    async def async_handle_waves(self):
        """Probe newly observed handles in waves two and three without claiming ownership."""
        from .platform_registry import platforms
        seeds=[n.handle for n in self.nodes.values() if n.provided_seed and n.handle]
        wave2_handles=set()
        def entries(nodes):
            ordered=[]
            for node in nodes:
                distance=min((handle_distance(node.handle,s) for s in seeds),default=1.0)
                ordered.append(dict(handle=node.handle,distance=distance,
                    tier='front' if distance>0.5 else 'back' if distance<0.3 else 'middle',source=wave_source(node,self.nodes)[1]))
            return ordered
        checked_web=set()
        async def register_host(url,parent):
            if 'domain' in self.disabled:return
            registration=await self.providers.async_domain_registration(url)
            response=registration.response
            self.evidence_pages[response.url]=dict(url=response.url,title='Public domain registration',
                kind='domain_registration',parent=parent,quote=registration.text or response.note or 'No public registration details returned',
                observation_source_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
                reader_state=response.state,interpretation='Host-provider registration; does not establish subject ownership',published_links=[],queries=[])
        hints=(self.store.prior_observed_web_urls(self.subject_id,self.subject['consent_sha256'],self.mode)
               if self.use_prior_hints and 'domain' not in self.disabled else [])
        for hint in hints[:1]:
            url=hint['url']
            if canonical(url) in self.nodes or self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:continue
            page=await self.providers.async_profile(url)
            response=page.response
            self.evidence_pages[url]=dict(url=url,title='Previously observed personal-page URL',kind='personal_domain_access',
                parent=self.root,quote=page.text or response.note or ('HTTP '+str(response.status)),
                observation_source_url=response.url,source_hash=response.body_hash,fetched_at=response.fetched_at,
                reader_state=response.state,interpretation='Current access observation; prior URL is only a scheduling hint',published_links=[],queries=[])
            await register_host(url,self.root)
            checked_web.add(canonical(url))
            if response.state=='ok':
                node=self.add(url,self.root,'seed',response,page.text or page.name or url,0,hard=False,
                    detail='Current personal-page response; subject ownership unverified',group=response.url)
                if node:
                    self.pages[node.url]=page
                    if await self.async_context_gate(node,page):self.add_page_links(node,page)
        # Hosted personal-page URLs are observations, not reusable usernames or
        # proof that the subject owns the hosting provider's domain.
        for node in list(self.nodes.values()):
            if node.platform!='web' or not node.observed_urls or node.operator_decision=='excluded':continue
            if node.url in checked_web:continue
            if self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:break
            page=self.pages.get(node.url)
            if page is None:
                page=await self.providers.async_profile(node.fetch_url or node.url)
                self.pages[node.url]=page
                node.state=page.response.state if page.response.state in ('ok','absent') else 'unknown'
            if page.response.state=='ok' and await self.async_context_gate(node,page):
                self.add_page_links(node,page)
            await register_host(node.fetch_url or node.url,node.url)
        if 'handle' in self.disabled:
            self.wave3_reason='Handle reuse disabled for this run; waves 2 and 3 not scheduled'
            return
        continuing=self.resuming_review and self.expansion is None
        planned={q['handle']:q['wave'] for q in self.wave_probe_queue if q.get('wave') in (1,2,3)}
        for wave,queue in ((2,self.wave2_queue_ordered),(3,self.wave3_queue_ordered)):
            for q in queue:planned.setdefault(q['handle'],wave)
        def review_wave(node,trail=()):
            if node.handle in planned:return planned[node.handle]
            if node.provided_seed:return 1
            if node.url in trail:return 2
            if any(e.parent==self.root and e.mechanism in ('seed','native_search') for e in node.evidence):return 2
            parents=[self.nodes[e.parent] for e in node.evidence
                     if e.parent in self.nodes and self.nodes[e.parent].handle!=node.handle
                     and e.mechanism!='context']
            return min((review_wave(parent,(*trail,node.url))+1 for parent in parents),default=2)
        def remember_wave(wave,nodes):
            key='wave2_queue_ordered' if wave==2 else 'wave3_queue_ordered'
            queue=list(getattr(self,key)) if continuing else []
            seen={q['handle'] for q in queue}
            queue.extend(q for q in entries(nodes) if q['handle'] not in seen)
            setattr(self,key,queue)
            existing={(q['handle'],q['parent'],q['wave']) for q in self.wave_probe_queue}
            for node in nodes:
                planned[node.handle]=wave
                if (node.handle,node.url,wave) not in existing:
                    self.wave_probe_queue.append(dict(handle=node.handle,parent=node.url,wave=wave))
        if continuing:self.wave3_reason=''
        for wave in range(2,self.max_waves+1):
            candidates=[n for n in self.nodes.values() if n.handle and n.handle not in self.handles
                        and n.platform!='web' and not n.provided_seed and n.operator_decision!='excluded' and n.namesake_status!='excluded']
            if self.email_privacy:
                for entry in list(self.wave_probe_queue):
                    if entry.get('email_evidence_type') and entry.get('wave')==wave and entry['handle'] not in self.handles:
                        anchor=self.restore_email_handle(entry)
                        if anchor:candidates.append(anchor)
            if continuing:candidates=[n for n in candidates if review_wave(n)==wave]
            by_handle={}
            for node in candidates:
                if node.handle not in by_handle or wave_source(node,self.nodes)<wave_source(by_handle[node.handle],self.nodes):
                    by_handle[node.handle]=node
            def order(node):
                distance=min((handle_distance(node.handle,s) for s in seeds),default=1.0)
                tier=0 if distance>0.5 else 2 if distance<0.3 else 1
                observed_email_handle=self.email_privacy and any(q.get('email_evidence_type') and q['handle']==node.handle for q in self.wave_probe_queue)
                return (0 if observed_email_handle else 1 if self.email_privacy else 0),tier,wave_source(node,self.nodes)[0],node.handle
            pending=sorted(by_handle.values(),key=order)
            remember_wave(wave,pending)
            if wave==2:wave2_handles={n.handle for n in pending}
            if not pending:
                if continuing:continue
                self.wave3_reason=('No handles available for wave 2' if wave==2 else 'No new handles discovered in wave 2')
                deferred=sum(item.get('reason')=='Node budget exhausted' for item in self.deferred_leads)
                if deferred:
                    self.wave3_reason+=f'; node limit {self.max_nodes} deferred {deferred} proposals, so deeper discovery remains untested'
                break
            self.emit_progress(force=True)
            for node in pending:
                if self.net.exhaustion_reason() or time.monotonic()-self.started>=self.time_limit:
                    self.wave_stop_reason=self.net.exhaustion_reason() or 'Scan deadline exhausted'
                    self.notes.append(self.wave_stop_reason)
                    if wave==2:
                        remaining={n.handle:n for n in self.nodes.values() if n.handle and n.handle not in self.handles
                                   and n.handle not in wave2_handles and n.platform!='web' and not n.provided_seed
                                   and n.operator_decision!='excluded' and n.namesake_status!='excluded'
                                   and (not continuing or review_wave(n)==3)}
                        wave3=sorted(remaining.values(),key=order)
                        remember_wave(3,wave3)
                        self.wave3_reason=self.wave_stop_reason
                    elif wave==3:self.wave3_reason=self.wave_stop_reason
                    return
                if node.handle in self.handles:continue
                if node.url not in self.pages:
                    await self.async_inspect(node)
                page=self.pages[node.url]
                if not await self.async_context_gate(node,page):
                    self.handles.add(node.handle)
                    for platform in platforms():
                        self.platform_probes.append(dict(platform=platform.id,handle=node.handle,parent=node.url,
                            state='skipped-by-kind',note='Namesake/context check did not authorize expansion',
                            requested=False,identity_claim=False))
                    self.emit_progress()
                    continue
                page=self.pages.get(node.url,page)
                if node.operator_decision=='needs_review':
                    if node.namesake_status=='self_declared_link':node.operator_decision=''
                    else:
                        await self.async_probe_handle(node,probes_only=True)
                        self.handles.add(node.handle);self.emit_progress()
                        continue
                await self.async_probe_handle(node,probes_only=True)
                if (page.response.state=='ok' and self.net.used<self.net.budget and
                    time.monotonic()-self.started<self.time_limit):
                    self.add_page_links(node,page)
                self.emit_progress()

            if continuing or self.email_privacy:
                # Read newly fetched accounts before collecting the next wave.
                # Direct ownership links may extend the graph; reusable handles
                # still follow the saved wave number and shared limits.
                await self.async_process_queue(anchored_only=True,defer_handle_probes=True)

        if continuing:
            later=[n for n in self.nodes.values() if n.handle and n.handle not in self.handles
                   and n.platform!='web' and n.operator_decision!='excluded' and n.namesake_status!='excluded'
                   and review_wave(n)>self.max_waves]
            for node in later:
                if not any(d.get('type')=='handle_probe' and d.get('url')==node.url for d in self.deferred_leads):
                    self.deferred_leads.append(dict(type='handle_probe',url=node.url,handle=node.handle,
                        next_wave=review_wave(node),reason=f'{self.max_waves}-wave cap reached; handle requires wave {review_wave(node)}'))
            self.wave3_reason=(f'Review continuation checked eligible handles through wave {self.max_waves}; '
                               f'{len(later)} handles deferred beyond the saved wave cap')
        elif not self.wave3_reason:
            self.wave3_reason=(f'Wave 3 checked {len(pending)} distinct handles; three-wave cap reached. '
                               'Candidate depth does not establish subject ownership; inspect the recorded attribution evidence.')

    async def async_hub_first(self,seeds=None):
        """Fetch observed hub links directly before guessing any handles."""
        if 'crosslink' in self.disabled:return
        from .platform_registry import identify_profile, platforms
        registered_hosts={h.casefold().removeprefix('www.') for p in platforms() for h in p.hosts}
        visited=set()
        for seed in (seeds if seeds is not None else [node for node in self.nodes.values() if node.provided_seed]):
            page=self.pages.get(seed.url)
            if not page or page.response.state!='ok':continue
            sources=[]
            for link in page.links:
                target=link[0]
                try:host=(urlsplit(target).hostname or '').casefold().removeprefix('www.')
                except (TypeError,ValueError):continue
                if len(link)>2 and link[2] and host and not any(host==h or host.endswith('.'+h) for h in registered_hosts):
                    hub=self.add(target,seed.url,'crosslink',page.response,link[1],seed.hop+1,hard=False,
                                 detail='Published personal-site field; ownership unverified',group=page.response.url)
                    if hub:
                        hub_page=self.pages.get(hub.url) or await self.providers.async_profile(target)
                        self.pages[hub.url]=hub_page;hub.state=hub_page.response.state
                        visited.add(canonical(target));sources.append((hub,hub_page))
                    break
            if seed.platform=='github':
                extras=await self.providers.async_profile_content(seed.handle)
                self.hub_profile_content[seed.url]=extras
                sources.extend((seed,extra) for extra in extras)
            sources.append((seed,page))
            profile_links=[];other_links=[]
            for owner,source in sources:
                if source.response.state!='ok':continue
                for link in source.links:
                    try:
                        target=link[0];normalized=canonical(target)
                        if normalized==seed.url or normalized in visited:continue
                        registered=identify_profile(target)
                    except (TypeError,ValueError):continue
                    (profile_links if registered else other_links).append((owner,source,link,normalized))
            # Directly linked profiles take priority over unrelated documents.
            def declaration_for(source,target):
                registered=identify_profile(target)
                if not registered:return None
                platform,handle=registered
                return next((fact for fact in source.facts if fact.get('type')=='self_declaration'
                             and fact.get('declared_platform')==platform.id
                             and isinstance(fact.get('declared_handle'),str)
                             and fact['declared_handle'].casefold()==handle.casefold()),None)
            profile_links.sort(key=lambda item:declaration_for(item[1],item[2][0]) is None)
            pending=profile_links+other_links
            while pending:
                owner,source,link,normalized=pending.pop(0)
                if normalized in visited:continue
                if self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:break
                visited.add(normalized);target=link[0]
                registered=identify_profile(target)
                if registered:
                    declaration=declaration_for(source,target)
                    quotation=declaration['quote'] if declaration else link[1]
                    node=self.add(target,owner.url,'crosslink',source.response,quotation,owner.hop+1,hard=False,
                                  detail='Directly linked public profile; ownership unverified',group=source.response.url)
                    if not node:continue
                    result=self.pages.get(node.url) or await self.providers.async_profile(target)
                    self.pages[node.url]=result;node.state=result.response.state
                    node.name,node.text=result.name,result.text;node.facts.extend(result.facts)
                    if declaration:
                        evidence=next((e for e in node.evidence if e.parent==owner.url and e.source_url==source.response.url
                                       and e.mechanism=='crosslink' and e.quote==quotation),None)
                        if evidence:
                            tier=('self_declaration_plus_fetch_confirmation' if result.response.state=='ok' and result.raw.get('profile_fetch_confirmed',True)
                                  else 'self_declaration_plus_handle_match')
                            evidence.type=evidence.strength_tier=tier
                            evidence.hard=result.response.state=='ok' and result.raw.get('profile_fetch_confirmed',True)
                            evidence.detail+='; self-declaration; '+('destination '+result.response.state if result.raw.get('profile_fetch_confirmed',True) else 'registry maintainer record; profile page not fetched')+'; human identity unverified'
                    elif result.response.state=='ok' and result.raw.get('profile_fetch_confirmed',True) and isinstance(source.raw.get('bio'),str) and target in source.raw['bio']:
                        evidence=next((e for e in node.evidence if e.parent==owner.url and e.source_url==source.response.url
                                       and e.mechanism=='crosslink' and e.quote==quotation),None)
                        if evidence:
                            evidence.type=evidence.strength_tier='bio_link_plus_fetch_confirmation'
                            evidence.detail+='; linked URL appeared in the source profile bio'
                else:
                    # Linked documents are fetched once, but are not converted
                    # into account identities solely because they are linked.
                    entry=self.record_reference_document(target,owner,source.response,link[1])
                    if entry:await self.async_fetch_document(entry)
                self.emit_progress()

    async def async_recheck_namesake_hints(self):
        """Re-fetch previously observed namesakes; old rows are scheduling hints only."""
        hints=(self.store.prior_namesake_profile_urls(self.subject_id,self.subject['consent_sha256'],self.mode)
               if self.use_prior_hints else [])
        for url in hints:
            if self.net.used>=self.net.budget or time.monotonic()-self.started>=self.time_limit:break
            normalized=canonical(url);node=self.nodes.get(normalized)
            if node and (node.operator_decision=='excluded' or node.namesake_status=='excluded'):continue
            page=self.pages.get(normalized)
            if page is None:
                page=await self.providers.async_profile(url)
            if page.response.state!='ok':
                self.notes.append('Prior namesake profile could not be re-fetched: '+url+' · '+page.response.state)
                continue
            if node is None:
                node=self.add(url,self.root,'seed',page.response,page.name or page.text or url,0,hard=False,
                    detail='Previously observed namesake re-fetched in this run; subject ownership unverified',group=page.response.url)
            if node is None:continue
            self.pages[node.url]=page;node.state=page.response.state;node.name=page.name or node.name;node.text=page.text
            node.facts=list({json.dumps(f,sort_keys=True):f for f in [*node.facts,*page.facts]}.values())
            await self.async_context_gate(node,page)
            self.emit_progress()

    async def async_run(self):
        async with self.net:
            deadline=asyncio.timeout(max(0,self.time_limit-(time.monotonic()-self.started)))
            try:
                async with deadline:
                    return await self.async_run_phases()
            except TimeoutError:
                if not deadline.expired():raise
                self.wave_stop_reason='Scan deadline exhausted'
                self.wave3_reason=self.wave_stop_reason
                for document in self.document_queue.values():
                    if document['state'] in ('queued','loading'):
                        document.update(state='deadline_exhausted',reason=self.wave_stop_reason)
                for search in self.platform_searches.values():
                    if search['state'] in ('queued','loading'):
                        search.update(state='deadline_exhausted',reason=self.wave_stop_reason)
                self.notes.append('Scan deadline exhausted; unfinished profile and platform queues are retained, with no absence inference')
                return self.result(final=True)

    async def async_run_phases(self):
        from .public_pipeline import run_public_scan
        self.net.minimum_intervals["*"] = 3
        return await run_public_scan(self)

    async def _async_legacy_run_phases(self):
        if self.resuming_review and self.operator_selection_count==0:
            return self.result(final=True)
        if not self.resuming_review:
            await self.async_seed()
            if self.identifier_seed and not self.subject.get('seed_profiles') and self.expansion is None:
                if not self.review_only:await self.async_public_identifier_expansion()
                return self.result(final=True)
        if self.review_only:
            for node in self.nodes.values():
                node.operator_decision='needs_review'
            return self.result(final=True)
        if not self.resuming_review and self.expansion is None:
            await self.async_hub_first()
            await self.async_recheck_namesake_hints()
        if self.expansion is None:await self.async_read_evidence_pages()
        self.emit_progress()
        seeded=bool(self.subject.get('seed_profiles')) and not self.resuming_review and self.expansion is None
        continuing=self.resuming_review and self.expansion is None
        await self.async_process_queue(seed_only=seeded,defer_handle_probes=seeded or continuing)
        if seeded:
            await self.async_process_queue(declarations_only=True)
        await self.async_process_documents()
        await self.async_seed_name_search()
        if self.expansion is None:
            # Use the remaining reader budget for eligible posts found by
            # late searches. The shared six-attempt cap still includes any
            # profile and linked-document reads already performed.
            await self.async_read_evidence_pages(limit=5,anchored_only=True)
            if seeded or continuing:
                # Read discovered accounts' published metadata before broad
                # handle guesses can consume the shared wire budget.
                await self.async_process_queue(anchored_only=True,defer_handle_probes=True)
                for seed in [node for node in self.nodes.values() if node.provided_seed
                             and (not continuing or node.operator_decision=='approved')]:
                    await self.async_probe_handle(seed,probes_only=True)
                await self.async_handle_waves()
                self.handle_waves_complete=True
            await self.async_process_queue(anchored_only=True)
            await self.async_process_documents()
            await self.async_process_queue(anchored_only=True)
        return self.result(final=True)

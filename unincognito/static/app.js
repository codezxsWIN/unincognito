'use strict';
const graphLogic=(()=>{
 function accountURL(run,url){return run?.account_view?.aliases?.[url]||url;}
 function isProbeRecord(node){
  if(node.state!=='absent'&&['possible_namesake','context_unavailable'].includes(node.namesake_status))return false;
  return node.state==='absent'||(!node.provided_seed&&node.state!=='ok'&&node.evidence?.length>0&&node.evidence.every(e=>e.mechanism==='handle'));
 }
 function reviewFor(run,node){
  if(!run||!node)return null;
   const latest=(run.operator_confirmations||[]).filter(item=>
   item.type==='operator_account_confirmation'&&item.subject_id===run.subject_id&&accountURL(run,item.account_url)===accountURL(run,node.url)&&
    (item.consent_sha256?item.consent_sha256===run.consent_sha256:Boolean(item.run_id)&&item.run_id===run.run_id)).at(-1);
   return latest||null;
 }
 function confirmationFor(run,node){
   const latest=reviewFor(run,node);
   return latest&&latest.confirmed!==false&&(!latest.decision||latest.decision==='confirmed')?latest:null;
 }
 function disconnected(run){
   const nodes=run?.graph?.nodes||[],edges=run?.graph?.edges||[],rejected=new Set(nodes.filter(n=>reviewFor(run,n)?.decision==='rejected').map(n=>n.url));
   const roots=new Set(['subject:'+run?.subject_id,run?.graph?.seed_url,...nodes.filter(n=>n.provided_seed||confirmationFor(run,n)).map(n=>n.url)]);
   const adjacency=new Map();for(const edge of edges){const p=edge.parent||edge.source;if(!adjacency.has(p))adjacency.set(p,[]);adjacency.get(p).push(edge.target);}
   const reach=blocked=>{const found=new Set([...roots].filter(url=>url&&!blocked.has(url))),queue=[...found];for(let i=0;i<queue.length;i++)for(const target of adjacency.get(queue[i])||[])if(!found.has(target)&&!blocked.has(target)){found.add(target);queue.push(target);}return found;};
   const before=reach(new Set()),after=reach(rejected);return new Set([...rejected,...[...before].filter(url=>!after.has(url))]);
 }
 function isPublished(edge){
  if(['page_contains_email','profile_publishes_url','page_mentions_handle','profile_declares_account','page_publishes_contact'].includes(edge.type))return true;
  if(['email_in_public_page','email_handle_extraction','public_email_record'].includes(edge.observation_type)&&edge.connection?.email_seed_sha256)return true;
  return ['crosslink','domain','proof'].includes(edge.mechanism)&&
   !['operator_input','search_provider_record','native_platform_search'].includes(edge.observation_type)&&
   Boolean(edge.hard||edge.observation_type==='provider_rendered_page'||
    ['self_declaration_plus_fetch_confirmation','self_declaration_plus_handle_match','bio_link_plus_fetch_confirmation'].includes(edge.strength_tier));
 }
 function project(run,mode='published',selectedURL=null,query=''){
  const all=(run?.graph?.nodes||[]).filter(n=>accountURL(run,n.url)===n.url&&!run?.account_view?.resource_urls?.includes(n.url)&&!run?.account_view?.not_admitted_urls?.includes(n.url)&&n.kind!=='email_seed'&&
   (!run?.public_web_mode||n.url!==run.graph.seed_url)&&(!isProbeRecord(n)||confirmationFor(run,n)));
  const removed=disconnected(run);
  const eligible=all.filter(n=>!removed.has(n.url)&&(confirmationFor(run,n)||(n.operator_decision!=='excluded'&&n.namesake_status!=='excluded')));
  const edges=(run?.graph?.edges||[]).map(edge=>({...edge,parent:accountURL(run,edge.parent),target:accountURL(run,edge.target)})),byURL=new Map(all.map(n=>[n.url,n]));
  for(const node of all){const review=confirmationFor(run,node);if(!review)continue;
   edges.push({id:'operator-review:'+node.url,parent:run?.graph?.seed_url||'subject:'+run?.subject_id,target:node.url,
    type:'operator_reviewed',observation_type:'operator_account_confirmation',quote:review.statement||'Operator approved this account connection.',
    reason:'Operator-approved connection; machine evidence and scores are unchanged.',fetched_at:review.confirmed_at,
    method:'operator_review',confidence:'operator_statement',hash_basis:'operator_statement'});
  }
  const included=new Set(),root='subject:'+run?.subject_id;
  const representedHandles=new Set((run?.graph?.nodes||[]).filter(n=>n.kind==='public_profile').flatMap(n=>{
   try{return [new URL(n.url).pathname.split('/').filter(Boolean).at(-1)?.replace(/^@/,'').toLocaleLowerCase()];}catch{return [];}
  }));
  let fallback=false;
  const text=String(query).trim().toLocaleLowerCase();
  if(text){
   (mode==='all'?all:eligible).filter(n=>[n.platform,n.handle,n.name,n.url].join(' ').toLocaleLowerCase().includes(text)).forEach(n=>included.add(n.url));
  }else if(mode==='discovery'){
   eligible.filter(n=>n.kind!=='handle_lead'||!representedHandles.has(String(n.handle).toLocaleLowerCase())).forEach(n=>included.add(n.url));
  }else if(mode==='all'){
   all.forEach(n=>included.add(n.url));
  }else if(mode==='approved'){
   eligible.filter(n=>n.provided_seed||confirmationFor(run,n)).forEach(n=>included.add(n.url));
  }else{
   included.add(root);
   if(run?.graph?.seed_url)included.add(accountURL(run,run.graph.seed_url));
   for(const node of eligible){
    if(node.provided_seed||confirmationFor(run,node)||node.operator_decision==='approved'||
     (node.namesake_status==='context_match'&&edges.some(e=>e.target===node.url&&e.parent===root&&e.mechanism==='seed'))||
     (['high','probable'].includes(node.tier)&&edges.some(e=>e.target===node.url&&isPublished(e))))included.add(node.url);
   }
   let changed=true;
   while(changed){
    changed=false;
    for(const edge of edges){
     const target=byURL.get(edge.target);
     if(target&&eligible.includes(target)&&
      included.has(edge.parent)&&!included.has(edge.target)&&(isPublished(edge)||target.kind==='linked_identifier')){
      included.add(edge.target);changed=true;
     }
    }
   }
   if(!eligible.some(n=>included.has(n.url))&&eligible.length<=12){eligible.forEach(n=>included.add(n.url));fallback=eligible.length>0;}
  }
  if(selectedURL&&byURL.has(selectedURL)&&!removed.has(selectedURL)&&mode!=='approved')included.add(selectedURL);
  if(mode==='published'){
   for(const start of [...included]){
    let target=start;const seen=new Set([target]);
    for(let hop=0;hop<Math.min(4,run?.limits?.hops||3);hop++){
     const parents=edges.filter(e=>e.target===target&&!seen.has(e.parent)&&!removed.has(e.parent)&&(byURL.has(e.parent)||e.parent===root));
     parents.sort((a,b)=>Number(isPublished(b))-Number(isPublished(a))||Number(included.has(b.parent))-Number(included.has(a.parent))||
      (byURL.get(a.parent)?.hop||0)-(byURL.get(b.parent)?.hop||0));
     if(!parents.length)break;
     target=parents[0].parent;seen.add(target);included.add(target);if(target===root)break;
    }
   }
  }
  return {nodes:all.filter(n=>included.has(n.url)),total:all.length,fallback,search:Boolean(text),removed,edges};
 }
 return {isProbeRecord,reviewFor,confirmationFor,isPublished,project,disconnected,accountURL};
})();
if(typeof module!=='undefined'&&module.exports){module.exports=graphLogic;}else{
const $ = id => document.getElementById(id);
let session = '', subjects = [], current = null, selected = null, view = 'all', busy = false, selectedEvidence = null;
let activeSubjectId='';
let emailSubjectKey='',emailChallenge=null,emailBusy=false;
let emailAudit=null,emailAuditTimer=null,emailAuditStarting=false;
let coverageFilter='all',connectedGmail=null;
let coveragePage=0, coverageHandle='', coverageRunKey='';
let graphView=[0,0,800,520], graphBounds=[0,0,800,520], graphRunKey='',graphViewChanged=false;
const ns = 'http://www.w3.org/2000/svg';
function element(tag, text, cls) { const e = document.createElement(tag); if(text !== undefined) e.textContent = text; if(cls) e.className = cls; return e; }
let sessionRefresh=null;
async function refreshLocalSession(){
 if(!sessionRefresh)sessionRefresh=(async()=>{
  const response=await fetch('/api/session',{cache:'no-store'}),data=await response.json();
  if(!response.ok||typeof data.token!=='string')throw Error('Could not reconnect to the local workspace.');
  session=data.token;return session;
 })().finally(()=>{sessionRefresh=null;});
 return sessionRefresh;
}
async function api(path, options = {}) {
 for(let attempt=0;attempt<2;attempt++){
  const r=await fetch(path,{...options,headers:{'Content-Type':'application/json',...options.headers,'X-Session-Token':session}}),d=await r.json();
  // The server rejects these requests before reading or applying the action.
  // Refresh only an expired local session; never retry arbitrary failures.
  if(attempt===0&&r.status===403&&['Session token required','Local session required'].includes(d.error)){
   await refreshLocalSession();continue;
  }
  if(!r.ok){const error=Error(d.error||'Request failed');error.status=r.status;throw error;}
  return d;
 }
}
function safeLink(url, text) { const a = element('a', text); try {const u = new URL(url); if(!['https:','http:'].includes(u.protocol)) return element('span',text); a.href = u.href; a.target = '_blank'; a.rel = 'noreferrer noopener';} catch {return element('span',text);} return a; }
function selectionChanged() { updateEmailSubject(subjects.find(s=>s.id===activeSubjectId)); }
function svg(tag, attrs={}) { const e = document.createElementNS(ns,tag); for(const [k,v] of Object.entries(attrs)) e.setAttribute(k,v); return e; }
function color(node) { if(graphLogic.confirmationFor(current,node))return '#c1a7f4';if(node.kind==='linked_identifier')return '#b2aad1';if(node.tier==='seed')return '#edf0e9';return node.state !== 'ok' ? '#65777b' : ({high:'#9dccb6',probable:'#87b8c7',possible:'#ecc07f',rejected:'#65777b'}[node.tier] || '#65777b'); }
function isProbeRecord(node) {
 return graphLogic.isProbeRecord(node);
}
function namesakeLabel(node){
 if(node.namesake_status==='confirmed_by_context')return 'context matched · identity unverified';
 return ({excluded:'name/context mismatch · expansion stopped',possible_namesake:'possible namesake · expansion stopped',context_unavailable:'context unavailable · identity unresolved',context_match:'context matched · ownership unverified',self_declared_link:'self-declared link · ownership unverified',seed_exempt:'provided seed'})[node.namesake_status]||'';
}
function accountLabel(node) {
 if(node.kind==='search_lead')return 'Search lead · destination unavailable · identity unverified';
 if(node.operator_decision==='excluded')return 'skipped by operator';
 if(node.labels?.includes('unverified_public_lead'))return 'Public discovery lead · identity unverified';
 if(node.labels?.includes('unverified_lead_from_search'))return 'unverified lead from search';
 if(node.operator_decision==='excluded')return 'skipped by operator';
 if(namesakeLabel(node))return namesakeLabel(node);
 if(node.operator_decision==='needs_review')return 'confirmation required before scanning';
 return node.kind==='discovered_handle'?'observed handle · identity unverified':node.kind==='linked_identifier'?'published account ID':node.provided_seed ? 'provided seed' : node.state === 'absent' ? 'not found' :
  isProbeRecord(node) ? 'unverified URL guess' : node.state !== 'ok' ? 'unverified search/link lead' : 'readable · '+node.tier;
}
function graphNodes() {return graphLogic.project(current,'all').nodes;}
function isExpandableProfile(node){return node&&/^https?:\/\//.test(node.url)&&!current?.account_view?.resource_urls?.includes(node.url)&&!['linked_identifier','email_seed','discovered_handle','handle_lead','public_contact','breach_record','name_seed'].includes(node.kind);}
function reviewButtons(node){
 const wrap=element('div',undefined,'account-review-actions'),review=graphLogic.reviewFor(current,node);
 for(const [label,decision] of [['✓ Correct','confirmed'],['✕ Wrong','rejected'],['Undo','withdrawn']]){
  const button=element('button',label,'review-'+decision);button.type='button';
  button.disabled=busy||!current?.run_id||(decision==='withdrawn'&&(!review||review.decision==='withdrawn'));
  button.setAttribute('aria-label',label+' account '+(node.handle||node.url));
  button.setAttribute('aria-pressed',String(review?.decision===decision));
  button.addEventListener('click',()=>recordAccountDecision(node.url,decision));wrap.append(button);
 }return wrap;
}
function renderAccountReview(node,box){
 if(!isExpandableProfile(node)||node.provided_seed||!current?.run_id)return;
 const section=element('section',undefined,'account-review-controls'),review=graphLogic.reviewFor(current,node);
 section.append(element('h3','Is this your subject’s account?'),
  element('p',review?.decision==='confirmed'?'✓ Approved by operator':review?.decision==='rejected'?'✕ Rejected · disconnected from active graph':'Awaiting your review','review-status'),reviewButtons(node),
  element('p','A wrong connection is hidden with its dependent branches. Undo restores it. Your decision does not change machine scores.','hint'));
 box.append(section);
}
function renderAccountDirectory(){
 let slot=$('account-review-directory');
 if(!slot){
  slot=element('details',undefined,'account-review-directory');slot.id='account-review-directory';slot.open=true;
  const heading=element('summary');heading.id='account-review-count';
  const controls=element('div',undefined,'account-review-filters'),query=element('input');query.id='account-review-search';query.type='search';query.placeholder='Filter accounts by handle, platform or URL';query.setAttribute('aria-label','Filter account review');
  const filter=element('select');filter.id='account-review-filter';filter.setAttribute('aria-label','Account review decisions');
  for(const [value,label] of [['pending','Awaiting review'],['confirmed','Approved'],['rejected','Rejected history'],['all','All qualified accounts']]){const option=element('option',label);option.value=value;filter.append(option);}
  query.addEventListener('input',renderAccountDirectory);filter.addEventListener('change',renderAccountDirectory);
  controls.append(query,filter);const rows=element('div');rows.id='account-review-rows';
  slot.append(heading,element('p','Review the accounts below. Correct keeps the account; Wrong breaks its connections. Expand an approved account from its inspector.','hint'),controls,rows);
  $('graph-node-directory').after(slot);
 }
 slot.hidden=!current;
 if(!current)return;
 const nodes=current.graph.nodes.filter(n=>isExpandableProfile(n)&&!n.provided_seed&&graphLogic.accountURL(current,n.url)===n.url),counts={confirmed:0,rejected:0,pending:0};
 const unqualified=new Set(current.account_view?.not_admitted_urls||[]);
 for(const node of nodes){const decision=graphLogic.reviewFor(current,node)?.decision;if(decision==='confirmed'||decision==='rejected')counts[decision]++;else if(!unqualified.has(node.url))counts.pending++;}
 $('account-review-count').textContent=`Account review · ${counts.confirmed} approved · ${counts.rejected} rejected · ${counts.pending} awaiting review`;
 const query=$('account-review-search').value.toLocaleLowerCase(),filter=$('account-review-filter').value,rows=$('account-review-rows');rows.replaceChildren();
 for(const node of nodes){
  const review=graphLogic.reviewFor(current,node),status=['confirmed','rejected'].includes(review?.decision)?review.decision:'pending';
  if(unqualified.has(node.url)&&!(filter==='rejected'&&status==='rejected'))continue;
  if(filter!=='all'&&filter!==status||![node.platform,node.handle,node.url].join(' ').toLocaleLowerCase().includes(query))continue;
  const row=element('article',undefined,'account-review-row '+status);row.dataset.accountUrl=node.url;
  const text=element('div'),choose=element('button',(node.platform||'Web')+' · '+(node.handle||node.url),'text-button');choose.type='button';choose.addEventListener('click',()=>selectNode(node.url));
  text.append(choose,safeLink(node.url,node.url),element('span',status==='pending'?(node.kind==='search_lead'?'Search lead · destination unavailable · identity unverified':'Unreviewed lead'):status==='confirmed'?'Operator approved':'Rejected · disconnected','hint'));
  row.append(text,reviewButtons(node));rows.append(row);
 }
 if(!rows.children.length)rows.append(element('p','No accounts match this filter.','hint'));
 renderPublicContacts();
}
function renderPublicContacts(){
 let section=$('public-contacts');if(!section){section=element('section',undefined,'public-contacts');section.id='public-contacts';$('account-review-directory').after(section);}
 const rows=[...new Map((current?.public_contacts||[]).map(row=>[row.id,row])).values()];section.hidden=!rows.length;section.replaceChildren();
 if(!rows.length)return;
 section.append(element('h3','Published contact observations'),element('p','These strings were published in public content. A mention does not establish who owns the email or phone number. Search public mentions only after approving its source account.','hint'));
 for(const row of rows){
  const card=element('article',undefined,'public-contact'),node=current.graph.nodes.find(n=>n.url===row.account_url),allowed=node&&(node.provided_seed||graphLogic.confirmationFor(current,node))&&!graphLogic.disconnected(current).has(node.url);
  const search=element('button','Search public mentions','text-button');search.type='button';search.disabled=busy||!allowed;search.addEventListener('click',()=>startDeepDive(row.account_url,row.id));
  card.append(element('strong',row.contact_type+' · '+row.value),element('blockquote',row.quote),safeLink(row.source_url,row.source_url),element('p','Fetched '+row.fetched_at+' · SHA-256 '+row.source_hash,'hint'),search);section.append(card);
 }
}
function evidenceLabel(e) {
 if(['email_in_public_page','email_handle_extraction'].includes(e.observation_type))return 'Fetched public email observation · identity unverified';
 if(e.observation_type==='operator_input')return 'Operator-supplied identifier · ownership unverified';
 if(e.observation_type==='search_provider_record')return (e.mechanism==='email'?'Public email search lead':'Search result')+' · destination evidence unverified';
 if(e.observation_type==='native_platform_search')return 'Platform search result · destination evidence unverified';
 // Older runs recorded SoundCloud people-search responses as direct public
 // responses. Reclassify only the exact native search source and detail.
 if(e.observation_type==='direct_public_response'&&String(e.detail||'').startsWith('Native SoundCloud people-search result for ')){
  try{const u=new URL(e.source_url);if(u.protocol==='https:'&&['soundcloud.com','www.soundcloud.com'].includes(u.hostname)&&!u.username&&!u.password&&(!u.port||u.port==='443')&&u.pathname.replace(/\/$/,'')==='/search/people')return 'Platform search result · destination evidence unverified';}catch{}
 }
 return e.mechanism+' · '+(e.hard?'hard evidence':'supporting evidence');
}
function factValue(f){
 const value=f.value??f.fields_values??(f.declared_platform?f.declared_platform+' · '+(f.declared_handle||'handle not stated'):null);
 return value==null?'Value not recorded; inspect quotation.':typeof value==='object'?JSON.stringify(value,null,2):String(value);
}
function evidencePageLabel(page) {
 if(page.kind==='provider_access_error')return 'Access denied · page content unavailable';
 if(page.kind==='provider_page_record' && !page.reader_state &&
    (page.quote||'').split('\n').map(s=>s.trim()).filter(s=>s && s!=='URL:' && s!==page.url && s!=='```').join(' ')==='You do not have access to this site.')return 'Access denied · historical record reclassified in this view';
 return (page.kind||'source_record').replaceAll('_',' ');
}
function coverageCategory(row){
 const state=String(row.result||'unknown').toLowerCase();
 if(['ok','fetched_with_content'].includes(state))return 'found';
 if(['absent','not_found'].includes(state))return 'not-found';
 if(['blocked','blocked_by_robots','rate_limited','challenge'].includes(state))return 'blocked';
 if(['budget_exhausted','deadline_exhausted','skipped_with_reason','deferred_for_expansion','skipped-by-kind','not_applicable','unsupported-handle','pending','queued'].includes(state))return 'unattempted';
 return 'unresolved';
}
function renderCoverage(){
 const rows=current?.coverage_matrix||[], section=$('coverage-overview'),cards=$('coverage-cards');
 section.hidden=!rows.length;cards.replaceChildren();
 if(!rows.length)return;
 const groups=[['found','Positive response'],['not-found','Not found'],['blocked','Blocked or limited'],['unresolved','Unresolved'],['unattempted','Not checked']];
 for(const [key,label] of groups){
  const count=rows.filter(row=>coverageCategory(row)===key).length;
  const button=element('button',undefined,'coverage-card coverage-'+key);button.type='button';
  button.append(element('span',label),element('strong',String(count)),element('small','View records'));
  button.addEventListener('click',()=>{
   coverageFilter=key;coveragePage=0;coverageHandle='';view='registry';$('filter').value='';
   document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t.dataset.view===view));
   record();$('record').scrollIntoView({behavior:'smooth',block:'start'});
  });cards.append(button);
 }
}
function applyGraphView(){
 $('graph').setAttribute('viewBox',graphView.join(' '));
 $('graph-zoom-level').textContent=Math.round(graphBounds[2]/graphView[2]*100)+'%';
}
function zoomGraph(factor){
 const scale=graphBounds[2]/graphView[2],next=Math.min(5,Math.max(.5,scale*factor)),ratio=scale/next;
 const width=graphView[2]*ratio,height=graphView[3]*ratio;
 graphView=[graphView[0]+(graphView[2]-width)/2,graphView[1]+(graphView[3]-height)/2,width,height];
 graphViewChanged=true;applyGraphView();
}
function fitGraph(){graphView=[...graphBounds];graphViewChanged=false;applyGraphView();}
function renderEmailSiteTable(){
 if(current?.public_web_mode){const old=$('email-site-observations');if(old)old.hidden=true;return;}
 const rows=current?.email_registration_table||[];
 let panel=$('email-site-observations');
 if(!panel){panel=element('details',undefined,'email-site-observations');panel.id='email-site-observations';
  panel.append(element('summary','Email site observations'),element('div',undefined,'email-site-scroll'));
  const before=$('coverage-overview');before.parentNode.insertBefore(panel,before);
 }
 panel.hidden=!rows.length;if(!rows.length)return;
 panel.querySelector('summary').textContent=`Email site observations · ${rows.filter(r=>r.evidence?.length).length} sites with evidence / ${rows.length} recorded`;
 const wrap=panel.querySelector('div');wrap.replaceChildren();
 const table=element('table'),head=element('thead'),header=element('tr');
 for(const label of ['Site','Current registration','Evidence confidence','Evidence / channel outcome'])header.append(element('th',label));
 head.append(header);table.append(head);const body=element('tbody');
 for(const row of rows){const tr=element('tr');
  tr.append(element('td',row.platform||row.site),element('td',row.registration_status),element('td',row.confidence_tier));
  const detail=element('td');for(const evidence of row.evidence||[]){
   detail.append(element('p',evidence.quote||evidence.classification||'Public observation'));
   if(evidence.source_hash)detail.append(sourceControl(evidence));
   else if(evidence.source_url)detail.append(safeLink(evidence.source_url,evidence.source_url));
  }
  if(!row.evidence?.length)detail.textContent=Object.entries(row.channels||{}).map(([name,state])=>name+': '+state).join(' · ');
  tr.append(detail);body.append(tr);
 }table.append(body);wrap.append(table);
}
function drawGraph() {
 renderEmailSiteTable();
 renderAccountDirectory();
 const g = $('graph');g.replaceChildren();
 const scope=$('graph-scope').value,projection=graphLogic.project(current,scope,selected,$('graph-filter').value);
 const nodes=projection.nodes,edges=projection.edges,emailSeed=current?.graph?.nodes.find(n=>n.kind==='email_seed'),populated=Boolean(current&&(projection.total||emailSeed||current.graph.seed_url));
  const nodeList=$('graph-node-list');nodeList.replaceChildren();
  $('graph-node-list-title').textContent=nodes.length+' nodes in this view';
  $('graph-node-directory').hidden=!populated;
  for(const node of nodes){
   const confirmed=Boolean(graphLogic.confirmationFor(current,node));
   const button=element('button',undefined,'graph-node-shortcut');button.type='button';
   button.setAttribute('aria-pressed',String(node.url===selected));
   button.append(element('strong',node.handle||node.name||node.url),
    element('span',node.platform+' · '+(confirmed?'operator confirmed':accountLabel(node)),'hint'));
   button.addEventListener('click',()=>selectNode(node.url));nodeList.append(button);
  }
 $('graph-scope-summary').textContent=current?`${nodes.length} shown / ${projection.total} recorded leads · ${projection.search?'searching all leads':projection.fallback?'unverified leads; no published identity links yet':scope==='discovery'?'discovery leads, including unreviewed matches; rejected connections hidden':scope==='all'?'rejected nodes retained for review; rejected connections hidden':scope==='approved'?'operator-approved accounts only':'published links and operator approvals'}`:'Choose a saved run or start a search.';
 $('empty').hidden=populated;$('empty').style.display=populated?'none':'flex';
 for(const id of ['graph-zoom-out','graph-zoom-in','graph-fit'])$(id).disabled=!populated;
 if(!populated) { graphBounds=[0,0,800,520];fitGraph();$('empty').querySelector('h2').textContent = current?.state === 'loading' ? 'Following public evidence…' : current?.state === 'error' ? 'Investigation needs attention.' : current?.state === 'empty' ? 'No candidates found.' : 'Start with what you know.'; $('empty').querySelector('p').textContent = current?.error || (current ? (current.warning || 'Checking sources. Live requests are paced by domain.') : 'Start a new investigation above. Discovered accounts and their evidence will appear here.'); return; }
 const positions = new Map(), center = {x:400,y:260}; positions.set('subject:'+current.subject_id,center);
 if(current.graph.seed_url)positions.set(current.graph.seed_url,center);
 if(nodes.length<=10){
  const compact=[...nodes].sort((a,b)=>(a.hop||0)-(b.hop||0)||a.platform.localeCompare(b.platform)),radius=nodes.length<=6?175:210;
  compact.forEach((n,i)=>{const angle=2*Math.PI*i/compact.length-Math.PI/2;positions.set(n.url,{x:center.x+radius*Math.cos(angle),y:center.y+radius*Math.sin(angle)});});
 }else{
 const groups = new Map(); nodes.forEach(n => {const h = Math.min(n.hop,3); if(!groups.has(h)) groups.set(h,[]); groups.get(h).push(n);});
 let ring=0;
 for(const [,group] of [...groups].sort((a,b)=>a[0]-b[0])){
  let offset=0;
  while(offset<group.length){
   const radius=180+ring*150,capacity=Math.max(6,Math.floor(2*Math.PI*radius/180)),chunk=group.slice(offset,offset+capacity);
   chunk.forEach((n,i)=>{const angle=2*Math.PI*i/chunk.length-Math.PI/2+ring*.28;positions.set(n.url,{x:400+radius*Math.cos(angle),y:260+radius*Math.sin(angle)});});
   offset+=chunk.length;ring++;
  }
 }
 }
 const points=[...positions.values()],radiusX=Math.max(400,...points.map(p=>Math.abs(p.x-center.x)+105)),radiusY=Math.max(260,...points.map(p=>Math.abs(p.y-center.y)+85));
 graphBounds=[center.x-radiusX,center.y-radiusY,radiusX*2,radiusY*2];
 const key=(current.run_id||current.subject_id)+':'+scope+':'+$('graph-filter').value;
 if(key!==graphRunKey){graphRunKey=key;graphViewChanged=false;}
 if(!graphViewChanged)graphView=[...graphBounds];applyGraphView();
 const links=new Map();
  for(const e of edges){
   if(projection.removed.has(e.parent)||projection.removed.has(e.target))continue;
   const target=nodes.find(n=>n.url===e.target);
   if(!current.public_web_mode&&scope!=='all'&&!projection.search&&!projection.fallback&&!graphLogic.isPublished(e)&&e.type!=='operator_reviewed'&&e.target!==selected&&
    !(e.parent==='subject:'+current.subject_id&&target?.provided_seed))continue;
   const key=e.parent+'\n'+e.target;if(!links.has(key))links.set(key,[]);links.get(key).push(e);
  }
 for(const receipts of links.values()){
  const e=receipts.find(r=>r.hard)||receipts[0],a=positions.get(e.parent),b=positions.get(e.target);
  if(!a||!b||e.parent===e.target)continue;
   const dx=b.x-a.x,dy=b.y-a.y,length=Math.hypot(dx,dy)||1,middle={x:(a.x+b.x)/2,y:(a.y+b.y)/2};
   const bend=e.parent==='subject:'+current.subject_id?0:Math.hypot(middle.x-center.x,middle.y-center.y)<100?120:35;
   const line=svg('path',{d:`M ${a.x} ${a.y} Q ${middle.x-dy/length*bend} ${middle.y+dx/length*bend} ${b.x} ${b.y}`,
    fill:'none',class:'graph-edge'+(!graphLogic.isPublished(e)?' graph-edge-hypothesis':'')+(e.target===selected?' selected':'')});
  const title=svg('title');title.textContent=receipts.length+' evidence records · '+(e.type||e.mechanism)+': '+e.quote;line.append(title);
  line.addEventListener('click',()=>selectEdge(e));g.append(line);
  const hit=svg('rect',{x:middle.x-9,y:middle.y-9,width:18,height:18,fill:'transparent',class:'graph-edge-target',
   tabindex:'0',role:'button','aria-label':receipts.length+' evidence records from '+e.parent+' to '+e.target});
  hit.append(title.cloneNode(true));hit.addEventListener('click',()=>selectEdge(e));
  hit.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();selectEdge(e);}});g.append(hit);
 }
  const root=svg('g',{class:'graph-subject',role:'button',tabindex:'0','aria-label':'Subject: '+(emailSeed?.identifier||current.subject_name||current.subject_id)});root.append(svg('circle',{cx:400,cy:260,r:30,fill:'#ecc07f'}));const label=svg('text',{x:400,y:265,'text-anchor':'middle',fill:'#172326','font-size':'22'});label.textContent=emailSeed?'@':'u·';root.append(label);const name=svg('text',{x:400,y:309,class:'root-label'});name.textContent=emailSeed?.identifier||current.subject_name||current.subject_id;root.append(name);
  const inspectRoot=()=>{if(current.graph.seed_url)selectNode(current.graph.seed_url);};root.addEventListener('click',inspectRoot);root.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();inspectRoot();}});g.append(root);
  nodes.forEach(n=>{
   const p=positions.get(n.url),confirmed=Boolean(graphLogic.confirmationFor(current,n));
   const description=n.kind==='linked_identifier'?`${n.platform} ${n.handle}, ID ${n.account_id}, linked account identifier`:
    `${n.platform} ${n.handle}, ${n.tier}, ${n.state}${confirmed?', operator confirmed':''}${namesakeLabel(n)?', machine assessment: '+namesakeLabel(n):''}${n.namesake_reason?', '+n.namesake_reason:''}`;
   const group=svg('g',{class:'graph-node'+(confirmed?' operator-confirmed':'')+(n.url===selected?' selected':''),
    tabindex:'0',role:'button','aria-label':description,transform:`translate(${p.x},${p.y})`});
   group.append(svg('circle',{r:22,stroke:color(n)}));
   const initial=svg('text',{y:4});initial.textContent=n.platform.slice(0,2);group.append(initial);
   const text=svg('text',{y:40}),nodeName=n.handle||n.name||n.url; text.textContent=nodeName.length>20?nodeName.slice(0,18)+'…':nodeName;group.append(text);
   const sub=svg('text',{y:54,class:'node-sub'});
   sub.textContent=confirmed?'operator confirmed'+(n.state!=='ok'?' · '+n.state:''):n.kind==='linked_identifier'?'ID '+n.account_id.slice(-10):
    n.tier==='seed'?'provided seed':n.namesake_status==='possible_namesake'?'possible namesake':n.namesake_status==='context_unavailable'?'unresolved':
    n.state==='ok'?`${n.tier} · ${Math.round(n.score*100)}`:n.state;
   group.append(sub);const title=svg('title');title.textContent=n.url+' · '+(confirmed?'Operator confirmed; machine assessment: ':'')+accountLabel(n);group.append(title);
   if(graphLogic.reviewFor(current,n)?.decision==='rejected')group.classList.add('operator-rejected');
   group.addEventListener('click',()=>selectNode(n.url));group.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectNode(n.url);}});g.append(group);
  });
  nodes.filter(n=>isExpandableProfile(n)&&!n.provided_seed).forEach(n=>{
   const p=positions.get(n.url);
   for(const [i,symbol,decision] of [[0,'✓','confirmed'],[1,'✕','rejected']]){
    const tick=svg('g',{class:'account-review-mark '+decision,transform:`translate(${p.x+27+i*25},${p.y-24})`,role:'button',tabindex:busy?'-1':'0','aria-disabled':String(busy||!current.run_id),'aria-label':(i?'Reject ':'Approve ')+n.platform+' '+n.handle});
    tick.append(svg('rect',{x:-10,y:-10,width:20,height:20,rx:5}));const text=svg('text',{y:5});text.textContent=symbol;tick.append(text);
    const choose=()=>recordAccountDecision(n.url,decision);
    tick.addEventListener('click',event=>{event.stopPropagation();choose();});tick.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();event.stopPropagation();choose();}});g.append(tick);
   }
 });
}
function selectNode(url) { selected = url; selectedEvidence=null; drawGraph(); inspect(); $('inspector').scrollIntoView({behavior:'smooth',block:'nearest'}); }
function selectEdge(edge){selected=edge.target;selectedEvidence=edge;drawGraph();inspect();$('inspector').scrollIntoView({behavior:'smooth',block:'nearest'});}
$('graph-zoom-in').addEventListener('click',()=>zoomGraph(1.25));
$('graph-zoom-out').addEventListener('click',()=>zoomGraph(.8));
$('graph-scope').addEventListener('change',()=>{graphViewChanged=false;drawGraph();});
$('graph-filter').addEventListener('input',()=>{graphViewChanged=false;drawGraph();});
$('graph-fit').addEventListener('click',fitGraph);
$('graph').addEventListener('keydown',event=>{
 if(event.target!==$('graph'))return;
 if(['+','=','-','0','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))event.preventDefault();
 if(event.key==='+'||event.key==='=')zoomGraph(1.25);
 else if(event.key==='-')zoomGraph(.8);
 else if(event.key==='0')fitGraph();
 else if(event.key.startsWith('Arrow')){const axis=['ArrowLeft','ArrowRight'].includes(event.key)?0:1;graphView[axis]+=graphView[axis+2]*(event.key==='ArrowLeft'||event.key==='ArrowUp'?-.1:.1);graphViewChanged=true;applyGraphView();}
});
let graphDrag=null;
$('graph').addEventListener('pointerdown',event=>{
 if(event.button!==0||!graphNodes().length||event.target.closest('.graph-subject,.graph-node,.graph-edge,.graph-edge-target,.account-review-mark,.deep-dive-tick'))return;
 const point=$('graph').createSVGPoint();point.x=event.clientX;point.y=event.clientY;
 const p=point.matrixTransform($('graph').getScreenCTM().inverse());graphDrag={id:event.pointerId,x:p.x,y:p.y,view:[...graphView]};$('graph').setPointerCapture(event.pointerId);
});
$('graph').addEventListener('pointermove',event=>{
 if(!graphDrag||graphDrag.id!==event.pointerId)return;
 const point=$('graph').createSVGPoint();point.x=event.clientX;point.y=event.clientY;
 const p=point.matrixTransform($('graph').getScreenCTM().inverse());
 graphView=[graphView[0]+graphDrag.x-p.x,graphView[1]+graphDrag.y-p.y,graphView[2],graphView[3]];graphViewChanged=true;applyGraphView();
});
for(const type of ['pointerup','pointercancel','lostpointercapture'])$('graph').addEventListener(type,()=>{graphDrag=null;});
function inspectPublicEvidence(){
 const box=$('inspector'),node=current.graph.nodes.find(item=>item.url===selected);
 box.replaceChildren();
 if(!node){box.append(element('h2','Inspect a source'),element('p','Select a node or connection to see its recorded evidence.'));return;}
 box.append(element('h2',node.handle||node.name||node.identifier||node.url),element('p',node.kind.replaceAll('_',' '),'eyebrow'));
 if(/^https?:\/\//.test(node.url))box.append(safeLink(node.url,node.url));
 renderAccountReview(node,box);
 renderDeepDiveInspector(node,box);
 if(node.namesake_status&&node.kind!=='search_lead')box.append(element('p',namesakeLabel(node)),element('pre',JSON.stringify(node.facts||[],null,2)));
 const edges=selectedEvidence?[selectedEvidence]:current.graph.edges.filter(edge=>graphLogic.accountURL(current,edge.target)===node.url);
 const records=new Map((current.graph.evidence||[]).map(row=>[row.id,row]));
 for(const edge of edges){
  const record=records.get(edge.evidence_id)||edge,card=element('article',undefined,'receipt selected');
  card.dataset.evidenceId=edge.evidence_id;
  card.append(element('strong',edge.reason||edge.type),element('blockquote',record.quote||record.query||'No quotation returned'),
   safeLink(record.source_url||edge.source_url,record.source_url||edge.source_url),
   element('p','Fetched '+(record.fetched_at||edge.fetched_at||'unavailable')),
   element('p',edge.type==='operator_reviewed'?'Operator statement · no HTTP receipt':'SHA-256 '+(record.source_hash||edge.source_hash)),
   element('p','Hash basis '+(record.hash_basis||edge.hash_basis)),
   element('p','Method '+(record.method||edge.method||'public observation')),
   element('p','Evidence confidence '+(record.confidence||'unknown')),
   element('p',record.confidence==='high'?'Two independent published sources support this same lead.':'One recorded observation supports this lead. Identity requires operator review.','arithmetic'));
  box.append(card);
  if(record.quote_basis==='search_index_title_and_snippet'){
   card.append(element('strong','Search-index observation; destination was not readable'),
    element('p','Destination status: '+(record.destination?.state||'unknown')+' · '+(record.destination?.http_status?'HTTP '+record.destination.http_status:'no destination HTTP response')),
    element('p',record.destination?.reason||'No destination content was verified'));
   if(record.indexed_url)card.append(safeLink(record.indexed_url,'Indexed URL: '+record.indexed_url));
  }
  if(record.admission){
   card.append(element('strong','Account admission: '+record.admission.basis.replaceAll('_',' ')),element('p',record.admission.reason));
   for(const [label,items] of [['Seed declaration',record.admission.shared_links||[]],['Fetched profile declaration',record.admission.matching_profile_declarations||[]]]){
    for(const item of items)card.append(element('p',label,'hint'),element('blockquote',item.quote),safeLink(item.source_url,item.source_url),element('p','SHA-256 '+item.source_hash,'hint'));
   }
  }
 }
}
function findingsRows(rows){
 const filter=$('filter').value.toLocaleLowerCase();
 return rows.filter(row=>JSON.stringify(row).toLocaleLowerCase().includes(filter));
}
function exportFindingRows(rows,columns,filename){
 const cell=value=>'"'+String(value??'').replaceAll('"','""')+'"';
 const lines=[columns.map(cell).join(','),...rows.map(row=>columns.map(key=>cell(row[key])).join(','))];
 const url=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/csv;charset=utf-8'}));
 const link=element('a');link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function renderFindingsTable(id,rows,columns){
 const container=$(id);container.replaceChildren();
 const selected=findingsRows(rows),button=element('button','Export filtered CSV','text-button');button.type='button';
 button.disabled=!selected.length;button.addEventListener('click',()=>exportFindingRows(selected,columns,id+'.csv'));container.append(button);
 const table=element('table'),head=element('thead'),header=element('tr');
 columns.forEach(key=>header.append(element('th',key.replaceAll('_',' '))));head.append(header);table.append(head);
 const body=element('tbody');
 for(const row of selected){const tr=element('tr');for(const key of columns){const td=element('td');
  if(key==='source_url'&&row[key])td.append(safeLink(row[key],row[key]));else td.textContent=String(row[key]??'');tr.append(td);
 }body.append(tr);}table.append(body);container.append(table);
 if(!selected.length)container.append(element('p',rows.length?'No rows match the Findings filter.':'No published evidence returned.','hint'));
}
function renderPublicDiscoveryTables(){
 const section=$('public-discovery-tables');if(!section)return;section.hidden=!current?.public_web_mode;if(section.hidden)return;
 const rows=current.email_discovery_evidence||[];
 renderFindingsTable('email-discovery-evidence',rows.map(row=>({...row,quote:row.quote||row.evidence||row.reason||'',method:row.method||row.type})),['method','type','quote','source_url','fetched_at','confidence']);
 renderFindingsTable('discovered-identities',current.discovered_identities||[],['handle','platform_if_known','evidence_quote','source_url']);
 let withheld=$('withheld-search-results');if(!withheld){const heading=element('h3','Search results withheld from accounts');withheld=element('div');withheld.id='withheld-search-results';section.append(heading,withheld);}
 renderFindingsTable('withheld-search-results',current.account_view?.withheld_search_results||[],['url','status','reason','http_status','source_url','fetched_at']);
 const messages=[];
 if(rows.some(row=>row.type==='hibp_key_missing'))messages.push('No HIBP key configured.');
 if(rows.some(row=>row.type==='email_search_no_results'))messages.push('Search returned no results for one or more queries.');
 const pages=rows.filter(row=>row.type==='public_page_fetch_result');
 if(pages.length&&pages.every(row=>['blocked','rate_limited','challenge'].includes(row.state)))messages.push('All page fetches blocked.');
 if((current.coverage_matrix||[]).some(row=>row.result==='budget_exhausted'))messages.push('Budget exhausted before discovery finished.');
 $('public-discovery-empty').textContent=messages.join(' ');
}
function discoveryRecords(node,result){
 const baseline=result?.expansion?.seed_url===node.url?result.expansion_ledger:null;
 return {evidence:baseline?.seed_discovery_evidence||node.evidence||[],facts:baseline?baseline.seed_discovery_facts||[]:node.facts||[]};
}
function renderScoreFamilies(node,box){
 const families=node.calculation?.families;
 if(!Array.isArray(families)||!families.length)return;
 box.append(element('h3','Score by source family'),element('p','These contributions calculate support for the whole node; the selected receipt may not be the one counted for its family. Support is not an identity probability.','hint'));
 const number=value=>Number.isFinite(value)?String(value):'not recorded';
 for(const row of families){
  const card=element('div',undefined,'score-family');
  const historical=Number.isFinite(row.historical_discount)?' × historical discount '+number(row.historical_discount):'';
  card.append(element('strong',row.family||'Family not recorded'),element('p',
   'Weight '+number(row.weight)+historical+' × hop decay '+number(row.hop_decay)+' × parent support '+number(row.parent_support)+' = '+number(row.contribution)),
   element('p','Tier: '+(row.tier||'not recorded')+' · Mechanism: '+(row.mechanism||'not recorded')+' · Hop: '+number(row.hop)+' · Source: '+(row.source_url||'not recorded')));
  box.append(card);
 }
}
function inspect() {
 if(current?.public_web_mode){inspectPublicEvidence();return;}
 const handleNode=current?.graph.nodes.find(node=>node.url===selected&&node.kind==='discovered_handle');
 if(handleNode){const box=$('inspector');box.replaceChildren(element('p','OBSERVED HANDLE','eyebrow'),element('h2',handleNode.handle),element('p',handleNode.explanation));
  for(const evidence of current.graph.edges.filter(edge=>edge.target===handleNode.url)){
   box.append(element('blockquote',evidence.quote),safeLink(evidence.source_url,evidence.source_url),element('p','Receipt SHA-256: '+evidence.source_hash,'hint'));
  }return;
 }
 const n=current?.graph.nodes.find(n=>n.url===selected); const box=$('inspector'); if(!n){box.replaceChildren(element('p','NOTHING ASSUMED','eyebrow'),element('h2','Open a node. Read the reasoning.'),element('p','Select a lead to inspect its sources. Leads are not confirmed identities. Failed guesses are under Probe records.','hint'));return;}box.replaceChildren(element('p',n.platform.toUpperCase()+' / machine assessment: '+accountLabel(n),'eyebrow'),element('h2',n.name||n.handle));const a=safeLink(n.fetch_url||n.url,n.kind==='linked_identifier'?'Account ID: '+n.account_id:(n.fetch_url||n.url));a.className='account-link';box.append(a);const support=element('div',n.kind==='linked_identifier'?'Linked ID':n.tier==='seed'?'Seed':String(Math.round(n.score*100)),'score');support.append(element('small',n.kind==='linked_identifier'?' / no identity score':n.tier==='seed'?' / provided account':' / 100 · '+n.tier));box.append(support,element('p',n.explanation,'arithmetic'));
  const confirmation=graphLogic.confirmationFor(current,n);
  if(confirmation){
   const card=element('section',undefined,'operator-confirmation');card.setAttribute('role','note');card.setAttribute('aria-label','Operator account confirmation');
   card.append(element('p','OPERATOR CONFIRMATION','eyebrow'),element('strong','Confirmed as the subject’s account'),
    element('p',confirmation.statement||'The operator confirmed this account.'),
    element('p','Recorded: '+(confirmation.confirmed_at||'timestamp unavailable')+' · '+(confirmation.channel||'operator review'),'hint'),
    element('p','This statement is separate from the machine support index above.','hint'));
   box.append(card);
  }
  if(n.namesake_status||n.namesake_reason)box.append(element('p','Machine assessment: '+namesakeLabel(n),'eyebrow'),element('p',n.namesake_reason||'','hint'));
  renderAccountReview(n,box);
 const arithmetic=element('details',undefined,'inspector-details');arithmetic.append(element('summary','Score arithmetic and source families'));renderScoreFamilies(n,arithmetic);box.append(arithmetic);
 const dive=element('details',undefined,'inspector-details');dive.append(element('summary','Investigate this account further'));renderDeepDiveInspector(n,dive);box.append(dive);
 box.append(element('h3','Why this node is here'));
 const discovery=discoveryRecords(n,current);
 const facts=element('details',undefined,'inspector-details');facts.append(element('summary',discovery.facts.length+' sourced profile fields'));
 discovery.facts.forEach(f=>{const card=element('article',undefined,'receipt');
 const labels={steamID64:'Steam account ID',steamID:'Display name',memberSince:'Member since',customURL:'Vanity URL',privacyState:'Profile visibility',created_at:'Account created',id:'Account ID',login:'Username',username:'Username',name:'Display name',display_name:'Display name',public_email_pivot:'Published email used for public search',github_context_fields:'Fetched GitHub profile fields',namesake_check:'Namesake and context check'};
 card.append(element('strong',labels[f.field]||f.field||f.type||'Source observation'),element(typeof(f.value??f.fields_values)==='object'?'pre':'p',factValue(f)),element('blockquote',f.quote),sourceControl(f),element('p','Fetched: '+(f.fetched_at||'not recorded')+' · SHA-256: '+(f.source_hash||'not recorded')));
 if(f.type==='namesake_check')card.append(element('p','Decision: '+String(f.decision||'not recorded').replaceAll('_',' ')),element('p','Matched context tokens: '+(Array.isArray(f.tokens_found)?f.tokens_found.join(', ')||'none':'not recorded')));
 if(f.type==='public_email_pivot'){
  card.append(element('p','Public search: '+f.search_state+' · Query: '+f.query),element('p',f.interpretation,'hint'));
  if(f.search_response)card.append(sourceControl(f.search_response));
  for(const lead of f.leads||[])card.append(safeLink(lead.url,lead.url),element('p','Destination: '+lead.destination_state+' · Publishes matching email: '+(lead.email_published_by_destination==null?'not verified':String(lead.email_published_by_destination))));
 }facts.append(card);
 });
 if(discovery.facts.length)box.append(facts);
 const evidence=[...discovery.evidence];
 if(selectedEvidence?.target===n.url&&!evidence.some(e=>sameEvidence(e,selectedEvidence)))evidence.unshift(selectedEvidence);
 evidence.sort((a,b)=>Number(sameEvidence(b,selectedEvidence))-Number(sameEvidence(a,selectedEvidence))).forEach(e=>{const card=element('article',undefined,'receipt'+(sameEvidence(e,selectedEvidence)?' selected':''));const label=evidenceLabel(e);const observation=label==='Platform search result · destination evidence unverified'?'native platform search':(e.observation_type||'historical record; inspect source details').replaceAll('_',' ');card.append(element('strong',label),element('p','Observation: '+observation),element('blockquote',e.quote),element('p','Source: '+(e.source_url||'not recorded')),sourceControl(e),element('p',e.detail||'Source retained for review.'),element('p','Fetched: '+e.fetched_at+'\nSHA-256: '+e.source_hash));if(e.connection?.type==='published_link_resolution'){
   const resolution=e.connection;card.append(element('strong','Linked destination · separate saved response'),
    element('blockquote',resolution.quote),element('p','Source: '+resolution.source_url),sourceControl(resolution),
    element('p',resolution.interpretation,'hint'),element('p','Fetched: '+resolution.fetched_at+'\nSHA-256: '+resolution.source_hash));
  }if(e.connection?.pivot_source){
   const origin=e.connection.pivot_source;card.append(element('strong','Published email metadata behind this search'),
    element('p','Query: '+e.connection.query),element('blockquote',origin.quote),sourceControl(origin),
    element('p','Observed: '+origin.fetched_at+' · SHA-256: '+origin.source_hash),
    element('p',e.connection.destination_email_match===true?'The fetched destination publishes the same address; unsigned metadata remains forgeable.':e.connection.destination_email_match===false?'The fetched destination did not publish a matching email. This remains an unverified search lead.':'The destination’s published email could not be verified.','hint'));
  }box.append(card);});
}
function record() {renderPublicDiscoveryTables();const box=$('record');box.replaceChildren();if(current?.public_web_mode){
 const rows=view==='registry'?(current.coverage_matrix||[]):(current.graph.evidence||[]);
 for(const row of findingsRows(rows)){const card=element('article',undefined,'receipt');
  card.append(element('strong',row.type||row.kind||'Public observation'),element('p',row.quote||row.reason||row.result||row.query||''));
  if(row.source_url||row.url)card.append(safeLink(row.source_url||row.url,row.source_url||row.url));box.append(card);
 }if(!box.children.length)box.append(element('p','No records match this filter.','hint'));return;}
const filter=$('filter').value.toLowerCase();if(view==='gmail'){renderGmailEvidence(box,filter);return;}if(view==='public-email'){renderPublicEmail(box,filter);return;}if(!current){box.append(element('p','The investigation has not started.','hint'));return;}
 if(view==='relationships')renderRelationships(box,filter);
 if(view==='registry'){
  const matrix=current.coverage_matrix||[];
  if(matrix.length){
   const key=current.run_id||current.subject_id;
   if(coverageRunKey!==key){coverageRunKey=key;coveragePage=0;coverageHandle='';}
   const controls=element('div',undefined,'coverage-filter');
   const outcome=element('select');outcome.setAttribute('aria-label','Coverage outcome');
   for(const [value,label] of [['all','All outcomes'],['found','Positive responses'],['not-found','Not found'],['blocked','Blocked or limited'],['unresolved','Unresolved'],['unattempted','Not checked']]){
    const option=element('option',label);option.value=value;outcome.append(option);
   }
   outcome.value=coverageFilter;outcome.addEventListener('change',()=>{coverageFilter=outcome.value;coveragePage=0;record();});
   const handles=element('select');handles.setAttribute('aria-label','Coverage handle');
   handles.append(element('option','All handles'));handles.firstChild.value='';
   for(const handle of [...new Set(matrix.map(row=>row.handle))].filter(Boolean).sort()){
    const option=element('option',handle);option.value=handle;handles.append(option);
   }
   handles.value=coverageHandle;handles.addEventListener('change',()=>{coverageHandle=handles.value;coveragePage=0;record();});
   controls.append(outcome,handles);box.append(controls);
   const rows=matrix.filter(row=>(coverageFilter==='all'||coverageCategory(row)===coverageFilter)&&(!coverageHandle||row.handle===coverageHandle)&&JSON.stringify(row).toLowerCase().includes(filter));
   const pageSize=30;coveragePage=Math.max(0,Math.min(coveragePage,Math.ceil(rows.length/pageSize)-1));
   const start=coveragePage*pageSize;
   box.append(element('p',rows.length?`${start+1}–${Math.min(start+pageSize,rows.length)} of ${rows.length} matching records`:'No coverage records match these filters.','hint'));
   const probes=new Map((current.platform_probes||[]).map(p=>[[p.platform,p.handle,p.profile_url].join('\n'),p]));
   for(const row of rows.slice(start,start+pageSize)){
    const card=element('article',undefined,'coverage-row');
    const probe=probes.get([row.platform,row.handle,row.url].join('\n'));
    card.append(element('strong',(row.platform||'Unknown site')+' · '+(row.handle||'unknown handle')),
     element('span',String(row.result||'unknown').replaceAll('_',' ').replaceAll('-',' '),'coverage-status coverage-status-'+coverageCategory(row)),
     element('p',(row.http_status?'HTTP '+row.http_status+' · ':'')+(row.reason||'No additional detail recorded.')));
    const sources=element('div',undefined,'source-control');
    if(row.url)sources.append(safeLink(row.url,'Profile address'));
    if(probe?.source_url)sources.append(safeLink(probe.source_url,'Response source'));
    card.append(sources);
    if(probe?.quote){card.append(element('blockquote',probe.quote));if(probe.quote_format)card.append(element('p','Evidence format: '+probe.quote_format,'hint'));}
    if(probe?.profile_fetch_confirmed===false)card.append(element('p','Registry observation; profile page was not fetched.','hint'));
    if(probe?.body_hash&&probe.source_url)card.append(sourceControl({source_url:probe.source_url,source_hash:probe.body_hash}));
    if(row.search_fallback){
     const search=row.search_fallback;
     card.append(element('strong','Site-scoped public search'),element('p',search.query||search.reason||'No searchable public profile host','hint'),
      element('p',String(search.state||'unknown').replaceAll('_',' ')+' · '+(search.reason||'Search hits require profile and identity review.')));
     if(search.source_url&&search.source_hash)card.append(sourceControl(search));
     if(search.blocking_response?.source_hash)card.append(element('p','Deferred after the provider response to '+search.blocking_response.query,'hint'),sourceControl(search.blocking_response));
     for(const url of search.lead_urls||[])card.append(safeLink(url,'Unverified search lead: '+url));
     if(search.fetched_at)card.append(element('p','Search observed '+search.fetched_at,'hint'));
    }
    if(row.fetched_at)card.append(element('p','Observed '+row.fetched_at,'hint'));
    box.append(card);
   }
   if(rows.length>pageSize){
    const pager=element('div',undefined,'record-pagination'),previous=element('button','Previous','text-button'),next=element('button','Next','text-button');
    previous.disabled=coveragePage===0;next.disabled=start+pageSize>=rows.length;
    const move=delta=>{coveragePage+=delta;record();$('findings').scrollIntoView({block:'start'});};
    previous.addEventListener('click',()=>move(-1));next.addEventListener('click',()=>move(1));
    pager.append(previous,element('span',`Page ${coveragePage+1} of ${Math.ceil(rows.length/pageSize)}`),next);box.append(pager);
   }
  }else{
  const probes=(current.platform_probes||[]).filter(p=>JSON.stringify(p).toLowerCase().includes(filter));
  probes.forEach(p=>{const card=element('article',undefined,'receipt');
   card.append(element('strong',p.platform+' · '+p.handle),element('p',p.state+' · '+(p.http_status?'response received':p.source_url?'no HTTP response; inspect network activity':'no profile request recorded')),element('p',p.note||'Account existence observation; ownership is unverified.'));
   const sources=element('div',undefined,'source-control');
   if(p.profile_url)sources.append(safeLink(p.profile_url,p.profile_url));
   if(p.source_url)sources.append(safeLink(p.source_url,'Response source ↗'));
   card.append(sources);
   if(p.quote)card.append(element('blockquote',p.quote));
   if(p.fetched_at)card.append(element('p','Observed '+p.fetched_at+' · HTTP '+p.http_status+' · SHA-256 '+p.body_hash));
   box.append(card);
  });
  if(!probes.length)box.append(element('p','No registry probes are recorded for this run. Initial name searches pause for profile confirmation before handle expansion.','hint'));
  }
 }
 if(view==='all')box.append(element('h2','Account leads'));
 if(view==='all'||view==='accounts'||view==='observations'){const nodes=[...current.graph.nodes].sort((a,b)=>(b.score||0)-(a.score||0)).filter(n=>(view==='observations'?isProbeRecord(n):!isProbeRecord(n))&&JSON.stringify([n.url,n.name,n.state,n.tier]).toLowerCase().includes(filter));nodes.forEach(n=>{const row=element('button',undefined,'row');row.append(element('span',n.name||n.handle),element('span',n.platform,'badge'),element('span',accountLabel(n)),element('span',n.kind==='linked_identifier'?'ID: '+n.account_id+' · '+n.state:n.state+' · '+(n.fetch_url||n.url),'secondary'));row.addEventListener('click',()=>selectNode(n.url));box.append(row);});if(!nodes.length)box.append(element('p',view==='observations'?'No failed or unverified guesses match this filter.':'No account leads match this filter.','hint'));}
 if(view==='all'&&current.email_channels?.length)renderPublicEmail(box,filter);
 if(view==='connections'){
  const connections=(current.connections||[]).filter(c=>JSON.stringify(c).toLowerCase().includes(filter));
  connections.forEach(c=>{const card=element('article',undefined,'receipt');
   card.append(element('strong',c.service+' · '+c.display_name),element('p','Account reference: '+c.account_id),
    element('p',c.provider_verified===true?'Provider reports verified connection':c.provider_verified===false?'Provider reports unverified connection':'Published ownership claim · provider verification not supplied'),
    element('p',c.resolution),element('blockquote',c.quote),safeLink(c.source_account_url||c.source_account,'Source account ↗'),sourceControl(c),element('p','Fetched: '+c.fetched_at+' · SHA-256: '+c.source_hash));
   if(c.connection_status)card.append(element('p',c.connection_status==='reciprocal_links_observed'?'Reciprocal published links observed':c.connection_status.replaceAll('_',' ')));
   if(c.reciprocal_evidence)card.append(element('blockquote',c.reciprocal_evidence.quote),sourceControl(c.reciprocal_evidence));
   (c.shared_destination_references||[]).forEach(r=>card.append(element('p','This same destination is also published by the account below. This is a linkage clue; it does not establish a shared owner or increase the score.'),safeLink(r.source_account,'Other source account ↗'),element('blockquote',r.quote),sourceControl(r)));
   if(c.shared_destination_references_omitted)card.append(element('p',c.shared_destination_references_omitted+' further source accounts omitted from this preview.'));
   if(c.verification_timestamp)card.append(element('p','Provider verification timestamp: '+c.verification_timestamp));
   if(c.resolution_status)card.append(element('p','Profile lookup: '+c.resolution_status));
   (c.lookup_facts||[]).forEach(f=>card.append(element('strong',f.field),element('p',String(f.value)),element('blockquote',f.quote),sourceControl(f),element('p','Fetched: '+f.fetched_at+' · SHA-256: '+f.source_hash)));
   if(c.source_account_id)card.append(element('p','Source account ID: '+c.source_account_id));
   if(c.target_url)card.append(safeLink(c.target_url,'Connected profile ↗'));box.append(card);
  });
  if(!connections.length)box.append(element('p','No published connection records were retrieved in this run. This does not establish that the account has no connections.','hint'));
 }
 if(view==='evidence-pages'){
 const pages=(current.evidence_pages||[]).filter(p=>JSON.stringify(p).toLowerCase().includes(filter));
 pages.forEach(p=>{
  const card=element('article',undefined,'receipt');
  card.append(safeLink(p.url,p.title),element('p',evidencePageLabel(p)),element('blockquote',p.quote),element('p',p.interpretation),element('p','Observed: '+p.fetched_at+' · SHA-256: '+p.source_hash));
  if(p.reader_state)card.append(element('p','Public reader: '+p.reader_state));
  (p.previous_observations||[]).forEach(o=>{const prior=element('details'),summary=element('summary','Earlier '+evidencePageLabel(o)+' · '+(o.fetched_at||'time unavailable'));prior.append(summary,element('blockquote',o.quote||''),element('p',o.interpretation||''),element('p','Observed: '+(o.fetched_at||'')+' · SHA-256: '+(o.source_hash||'')));card.append(prior);});
  (p.published_links||[]).forEach(l=>card.append(safeLink(l.url,'Published link ↗'),element('blockquote',l.quote)));
  (p.published_references||[]).forEach(r=>card.append(element('p','Reached through this published reference:'),safeLink(r.parent,'Upstream page ↗'),element('blockquote',r.quote),sourceControl(r)));
  box.append(card);
 });
 if(!pages.length)box.append(element('p','No post/document evidence was retained in this run. Older saved runs may predate this view.','hint'));
 }
 if(view==='activity'){(current.events||[]).filter(e=>JSON.stringify(e).toLowerCase().includes(filter)).forEach(e=>{const row=element('div',undefined,'row');row.append(element('span',e.state),element('span',e.cached?'receipt replay':'live request','badge'),element('span',String(e.status)),element('span',e.url+(e.note?' · '+e.note:''),'secondary'));box.append(row);});}
 if(view==='notes'){[current.warning,...(current.notes||[]),...(current.proof_failures||[]).map(e=>e.source_url+' · '+e.reason)].filter(Boolean).filter(x=>x.toLowerCase().includes(filter)).forEach(text=>box.append(element('p',text,'note')));}
}
function renderBase() {const nodes=graphNodes();$('state').textContent=(current?.state||'empty').toUpperCase();$('state').dataset.state=current?.state||'empty';$('count').textContent=current?nodes.length:'—';$('high-count').textContent=current?nodes.filter(n=>n.tier==='high').length:'—';$('edges-count').textContent=current?(current.graph?.edges.length||0):'—';$('requests-count').textContent=current?(current.phase_requests??current.requests??0):'—';$('graph-caption').textContent=current?`${current.synthetic?'SYNTHETIC · ':''}${current.subject_name||current.subject_id} / ${current.mode||'starting'}`:'No investigation selected';$('export').disabled=!current;$('record-note').textContent=(current?.warning||'All candidates remain auditable')+(current?.evidence_pages?.length?' · '+current.evidence_pages.length+' source records':'');renderCoverage();drawGraph();inspect();record();}
async function history() {const records=await api('/api/runs');$('history').replaceChildren(element('option','Choose a saved run'));$('history').firstChild.value='';records.forEach(r=>{const name=subjects.find(s=>s.id===r.subject_id)?.name||r.subject_id;const o=element('option',name+' · '+new Date(r.created_at).toLocaleString()+' · '+(r.state||'historical')+' · '+(r.mode||'unknown'));o.value=r.id;$('history').append(o);});}
$('filter').addEventListener('input',()=>{coveragePage=0;record();});
$('search-name').addEventListener('input',()=>{$('search-consent').checked=false;if(!busy)$('name-search-message').textContent='';});
document.querySelectorAll('.tab').forEach(tab=>tab.addEventListener('click',()=>{view=tab.dataset.view;if(view==='registry'){coverageFilter='all';coveragePage=0;coverageHandle='';}document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t===tab));record();}));
function setBusy(value) {busy=value;$('name-submit').disabled=value;for(const id of ['history','approve-profiles','skip-profiles'])$(id).disabled=value;selectionChanged();}
async function loadSavedRun(runId,seed=null){
 if(busy||!runId)return false;
 const previous=current;setBusy(true);drawGraph();$('account-graph').setAttribute('aria-busy','true');
 $('message').textContent='Loading saved investigation…';
 try{
  const result=await api('/api/runs/'+encodeURIComponent(runId));
  current=result;activeSubjectId=result.subject_id;selectionChanged();
  selected=seed&&result.graph.nodes.some(node=>node.url===seed)?seed:null;selectedEvidence=null;
  $('filter').value='';$('graph-filter').value='';$('message').textContent='';return true;
 }catch(error){
  if(previous?.run_id)$('history').value=previous.run_id;
  $('message').textContent=error.message;return false;
 }finally{setBusy(false);$('account-graph').removeAttribute('aria-busy');render();}
}
async function recordAccountConfirmation(url,confirmed){
 return recordAccountDecision(url,confirmed?'confirmed':'withdrawn');
}
async function recordAccountDecision(url,decision){
 if(busy||!current?.run_id)return;
 const runId=current.run_id;selected=url;selectedEvidence=null;setBusy(true);render();
 try{
  current=await api('/api/account-confirmation',{method:'POST',body:JSON.stringify({run_id:runId,account_url:url,decision})});
  $('message').textContent=decision==='rejected'?'Connection rejected and removed from the active graph. Undo is available in Account review.':decision==='confirmed'?'Account approved. Select Expand public content to find published links.':'Review decision cleared.';
 }catch(error){$('message').textContent=error.message;}
 finally{setBusy(false);render();}
}
async function refreshSubjects(selectedId) {
 subjects=await api('/api/subjects');
 activeSubjectId=selectedId||activeSubjectId||subjects[0]?.id||'';selectionChanged();
}
let activeRunId=null, pollTimer=null, pollFailures=0, watchGeneration=0;
async function watchInvestigation(runId){
 activeRunId=runId;setBusy(true);$('reconnect-scan').hidden=true;
 const generation=++watchGeneration;
 clearTimeout(pollTimer);
 async function poll(){
  if(generation!==watchGeneration)return;
  try{
   const result=await api('/api/runs/'+runId);
   if(generation!==watchGeneration)return;
   current=result;pollFailures=0;render();
   if(current.state==='loading'){pollTimer=setTimeout(poll,1200);return;}
   activeRunId=null;$('reconnect-scan').hidden=true;setBusy(false);render();
   $('message').textContent=current.error||current.warning||'Investigation complete.';
   $('name-search-message').textContent=$('message').textContent;
   await history().catch(error=>{$('message').textContent+=' History refresh failed: '+error.message;});await refreshReadiness();
  }catch(error){
   if(generation!==watchGeneration)return;
   if(error.status===404){
    activeRunId=null;setBusy(false);$('reconnect-scan').hidden=true;
    if(current){current.state='partial';current.warning='The server no longer has this scan. Retained evidence can be exported; start a new investigation to continue.';render();}
    return;
   }
   // Failed observation is not a stopped job. Preserve its graph and ownership.
   pollFailures+=1;
   const note='Connection interrupted. The scan may still be running. '+error.message;
   $('message').textContent=note;$('run-status').textContent=note;
   if(pollFailures<4){pollTimer=setTimeout(poll,Math.min(1000*2**(pollFailures-1),8000));}
   else{$('reconnect-scan').hidden=false;$('run-status').textContent='Live updates unavailable. Reconnect to check the existing scan; collected evidence is retained.';}
  }
 }
 await poll();
}
async function restoreActiveInvestigation(){
 const active=await api('/api/active-scan');
 if(!active.run_id){
  const interrupted=await api('/api/interrupted-scans');
  if(interrupted.length){current=interrupted[0];selected=null;activeSubjectId=current.subject_id;selectionChanged();render();}
  else{const pending=await api('/api/pending-review');if(pending?.run_id){current=pending;selected=null;activeSubjectId=current.subject_id;selectionChanged();render();}}
  if(!current){const saved=sessionStorage.getItem('unincognito.selectedRun');if(saved&&[...$('history').options].some(option=>option.value===saved)){await loadSavedRun(saved);$('history').value=saved;}}
  return;
 }
 current=active.result;selected=null;
 activeSubjectId=current.subject_id;
 render();pollFailures=0;await watchInvestigation(active.run_id);
}
async function startInvestigation(subjectId,mode,restartOf=null,reviewOf=null,approvedUrls=[]) {
 const previous=current;
 const subject=subjects.find(s=>s.id===subjectId);
 const occupation=(subject?.context?.occupation||current?.subject_context?.occupation||'').trim();
 const identifier=subject?.context?.seed_email||subject?.context?.seed_username;
 if(mode==='live'&&!subject?.seed_profiles?.length&&!identifier&&(!occupation||!['city','college','employer'].some(key=>subject?.context?.[key]?.trim())))throw Error('Before scanning a name, provide their role plus city, college or employer, or use a public profile URL.');
 setBusy(true);selected=null;$('filter').value='';
 current=restartOf&&previous?.expansion?{...previous,state:'loading',stage:'Restarting this profile deep dive with a fresh budget'}:{state:'loading',subject_id:subjectId,subject_name:subjects.find(s=>s.id===subjectId)?.name||subjectId,mode,graph:{nodes:[],edges:[]},events:[]};render();
 $('message').textContent='Starting a bounded investigation…';
 try {
  const job=await api('/api/scans',{method:'POST',body:JSON.stringify({subject_id:subjectId,mode,restart_of:restartOf,occupation,review_of:reviewOf,approved_urls:approvedUrls,scan_profile:$('scan-profile').value==='auto'?undefined:$('scan-profile').value})});
  pollFailures=0;await watchInvestigation(job.run_id);
 }catch(error){
  if(previous){current=previous;activeSubjectId=previous.subject_id;}
  else{current.state='error';current.error=error.message;}
  setBusy(false);render();$('message').textContent=error.message;
  $('run-status').textContent='Could not start the investigation: '+error.message+(previous?' Previous evidence is retained.':'');
  throw error;
 }
}
$('restart-scan').addEventListener('click',async()=>{if(!busy&&current?.state==='interrupted'){const previous=current;try{await startInvestigation(previous.subject_id,previous.mode,previous.run_id);}catch(error){$('message').textContent=error.message;}}});
$('reconnect-scan').addEventListener('click',async()=>{if(activeRunId){pollFailures=0;await watchInvestigation(activeRunId);}});
function occupationReviewNote(node,context){
 const paths=[];
 for(const value of [node.url,node.fetch_url]){
  try{const path=new URL(value).pathname;paths.push(decodeURIComponent(path).replace(/[_/-]/g,' '));}catch{}
 }
 const text=[node.name,node.text,...paths,...(node.evidence||[]).map(e=>e.quote)].join(' ');
 return /\bstudent\b/i.test(context?.occupation||'')&&/\b(doctor|physician|surgeon|dentist|consultant physician)\b/i.test(text)?'Possible role mismatch: your brief says student; this result mentions a doctor or medical role. Verify before selecting it.':'';
}
function reviewEvidenceOrder(node){
 const evidence=Array.isArray(node.evidence)?node.evidence:[];
 const families=Array.isArray(node.calculation?.families)?node.calculation.families:[];
 const items=evidence.map((e,index)=>{
  const calculated=families.find(f=>f.source_url===e.source_url&&f.mechanism===e.mechanism);
  const depth=Number.isFinite(e.hop)?Math.max(0,e.hop):(['crosslink','proof','domain'].includes(e.mechanism)?1:0);
  const family=calculated?.family||e.group||e.source_url||('unrecorded:'+index);
  const confidence=Number.isFinite(calculated?.contribution)?calculated.contribution:(Number.isFinite(e.score)?e.score:0);
  return {e,index,depth,family,confidence,round:0};
 });
 // Within a depth, show one observation from each recorded family before
 // repeats. Contributions only break ties; they do not recalculate a score.
 const ordered=[...items].sort((a,b)=>b.depth-a.depth||b.confidence-a.confidence||a.index-b.index);
 const seen=new Map();
 for(const item of ordered){const key=JSON.stringify([item.depth,item.family]);item.round=seen.get(key)||0;seen.set(key,item.round+1);}
 return ordered.sort((a,b)=>b.depth-a.depth||a.round-b.round||b.confidence-a.confidence||a.index-b.index).map(item=>item.e);
}
function renderProfileReview(){
 const waiting=current?.state==='awaiting-review';$('profile-review').hidden=!waiting;
 if(!waiting)return;
 const context=current.subject_context||{};
 $('review-brief').textContent='Person: '+current.subject_name+' · '+Object.entries(context).filter(([,value])=>value).map(([key,value])=>key+': '+value).join(' · ');
 const box=$('review-candidates');box.replaceChildren();
 for(const node of current.graph.nodes.filter(n=>n.operator_decision==='needs_review')){
  const card=element('article',undefined,'review-choice');
  const label=element('label');const checkbox=element('input');checkbox.type='checkbox';checkbox.value=node.url;checkbox.name='approved-profile';checkbox.setAttribute('aria-label','Approve '+node.platform+' '+(node.fetch_url||node.url));
  label.append(checkbox,element('span',(node.name||node.handle)+' · '+node.platform));
  card.append(label,safeLink(node.fetch_url||node.url,node.fetch_url||node.url));
  const ordered=reviewEvidenceOrder(node);
  const evidenceDetails=element('details',undefined,'review-evidence-details');evidenceDetails.append(element('summary','Review all '+ordered.length+' evidence records'));
  for(const evidence of ordered){const entry=element('div',undefined,'review-evidence');entry.append(element('strong',evidenceLabel(evidence)),element('blockquote',String(evidence.quote||'')),sourceControl(evidence));if(evidence.detail)entry.append(element('p',evidence.detail,'hint'));evidenceDetails.append(entry);}
  const inspectButton=element('button','Inspect account','text-button');inspectButton.type='button';inspectButton.addEventListener('click',()=>selectNode(node.url));
  card.append(inspectButton,evidenceDetails);
  if(node.namesake_status||node.namesake_reason)card.append(element('strong',namesakeLabel(node)),element('p',node.namesake_reason||'','review-warning'));
  const note=occupationReviewNote(node,context);if(note)card.append(element('p',note,'review-warning'));
  box.append(card);
 }
 $('approve-profiles').disabled=busy;$('skip-profiles').disabled=busy;$('review-message').textContent='';
}
async function approveProfiles(skip=false){
 if(busy||current?.state!=='awaiting-review')return;
 const previous=current;
 const chosen=skip?[]:[...$('review-candidates').querySelectorAll('input:checked')].map(input=>input.value);
 if(!skip&&!chosen.length){$('review-message').textContent='Select the profiles you recognize, or choose Skip these profiles. No requests have been started.';return;}
 try{await startInvestigation(previous.subject_id,previous.mode,null,previous.run_id,chosen);}catch(error){$('review-message').textContent=error.message;}
}
$('approve-profiles').addEventListener('click',()=>approveProfiles());
$('skip-profiles').addEventListener('click',()=>approveProfiles(true));
$('name-search-form').addEventListener('submit',async event=>{
 event.preventDefault();if(busy)return;
 try {
  const name=$('search-name').value.trim();if(!name)throw Error('Enter a name, profile, email or username.');
  if(!$('search-consent').checked)throw Error('Confirm adult consent before searching.');
  const context={};for(const key of ['occupation','city','college','employer']){const value=$('search-'+key).value.trim();if(value)context[key]=value;}
  const mode=$('search-mode').value;
  if(mode==='email'||/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(name)){context.seed_email=name.includes('@')?name:name+'@gmail.com';}
  else if(mode==='username'||/^@[\w.-]+$/u.test(name)){context.seed_username=name.replace(/^@/,'');}
  let seedUrl='';
  if(/^https?:\/\//i.test(name))seedUrl=new URL(name).href;
  else if(/^[a-z0-9.-]+\.[a-z]{2,}\/\S+$/i.test(name))seedUrl=new URL('https://'+name).href;
  if(!seedUrl&&!context.seed_email&&!context.seed_username&&(!context.occupation||!['city','college','employer'].some(key=>context[key]))){$('search-context').open=true;$('search-occupation').focus();throw Error('Add a role and a city, college or employer for a name search, or choose email/username mode.');}
  setBusy(true);$('name-search-message').textContent='Recording consent and starting live investigation…';
  const subject=await api('/api/enroll',{method:'POST',body:JSON.stringify({name:seedUrl||name,context,seed_profiles:seedUrl?[seedUrl]:[],consent_confirmed:true,adult:true,self_owned:false,consent_at:new Date().toISOString()})});
  await refreshSubjects(subject.id);
  await startInvestigation(subject.id,'live');
 }catch(error){$('name-search-message').textContent=error.message;setBusy(false);}
});
$('history').addEventListener('change',()=>loadSavedRun($('history').value));
$('export').addEventListener('click',()=>{if(!current)return;const url=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='unincognito-'+current.subject_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
(async()=>{try{await refreshLocalSession();await refreshSubjects();await history();await refreshReadiness();await refreshConnectedGmail();await restoreActiveInvestigation();}catch(e){$('message').textContent=e.message;$('name-submit').disabled=true;}})();

function renderRelationships(box,filter){
 const nodes=new Map(current.graph.nodes.map(n=>[n.url,n]));
 const edges=current.graph.edges.filter(e=>['crosslink','proof','domain'].includes(e.mechanism)&&!isProbeRecord(nodes.get(e.target)||{})&&JSON.stringify(e).toLowerCase().includes(filter));
 const seen=new Set();
 edges.forEach(e=>{const key=[e.parent,e.target,e.source_url,e.quote].join('\n');if(seen.has(key))return;seen.add(key);
 const card=element('article',undefined,'receipt');
 const from=nodes.get(e.parent),to=nodes.get(e.target);
 card.append(element('strong',e.mechanism==='proof'?'Cryptographic proof':e.hard?'Published ownership claim':'Published link · ownership unverified'),element('h2',(from?.handle||e.parent)+' → '+(to?.handle||e.target)),element('blockquote',e.quote),sourceControl(e),element('p',e.detail),element('p','Observed '+e.fetched_at+' · Receipt '+e.source_hash));
 const inspectButton=element('button','Inspect relationship & calculation','text-button');inspectButton.addEventListener('click',()=>selectEdge(e));card.append(inspectButton);box.append(card);
 });
 if(!seen.size)box.append(element('p','No published account links were retrieved in this run. Indexed mentions and name matches appear in their own views.','hint'));
}
function render(){
 if(current?.run_id)sessionStorage.setItem('unincognito.selectedRun',current.run_id);
 document.body.classList.toggle('has-investigation',Boolean(current));
 renderBase();
 renderProfileReview();
 $('restart-scan').hidden=busy||current?.state!=='interrupted';
 const events=current?.events||[],cached=events.filter(e=>e.cached).length;
 const limited=events.filter(e=>!['ok','absent'].includes(e.state));
 $('run-heading').textContent=current?(current.synthetic?'SYNTHETIC FIXTURE · ':'')+(current.state==='loading'?'INVESTIGATION IN PROGRESS':'SAVED INVESTIGATION · '+(current.mode||'unknown').toUpperCase()):'READY TO SEARCH';
 $('run-title').textContent=current?.subject_name||subjects.find(s=>s.id===current?.subject_id)?.name||'Start with a name or public profile.';
 $('run-meta').textContent=current?[current.stage||(current.state==='loading'?'Discovering public sources':current.state.replaceAll('-',' ')),current.search_provider?'Provider: '+current.search_provider:'',current.elapsed_seconds!==undefined?Math.round(current.elapsed_seconds)+' seconds':'',cached+' cached observations',current.expansion?'Deep dive · '+(current.phase_requests??current.requests??0)+' / '+(current.expansion.request_budget||150)+' fresh requests':current.review_of?(current.phase_requests||0)+' requests in this phase; totals include earlier discovery':''].filter(Boolean).join(' · '):'Confirm authorization above, then search the public web.';
 $('run-status').textContent=current?(current.stage||String(current.state||'').replaceAll('-',' ')):'Confirm authorization above, then search the public web.';
 $('run-limit').textContent=current?(current.error||current.warning||'')+(limited.length?' · '+limited.length+' unresolved access/request observations. Inspect Network activity for details.':''):'';
 $('run-limit').parentElement.hidden=!current;
 if(current?.run_id&&[...$('history').options].some(option=>option.value===current.run_id))$('history').value=current.run_id;
 const limits=current?.limits||{};
 $('scan-budget-status').textContent=current&&limits.requests?`${current.scan_profile||'saved'} · ${Math.max(0,limits.requests-(current.phase_requests??current.requests??0))} / ${limits.requests} requests remaining · ${Math.max(0,Math.ceil(((limits.seconds||240)-(current.elapsed_seconds||0))/60))} min remaining · ${limits.waves||3} waves max`:'';
 $('export-report').disabled=!current;
}
$('export-report').addEventListener('click',()=>{
 if(!current)return;
 const lines=['# Public evidence report','',current.subject_name||current.subject_id,'','State: '+current.state,'Provider: '+(current.search_provider||'unknown'),'Fresh HTTP attempts: '+(current.phase_requests??current.requests??0),'Cached observations: '+(current.events||[]).filter(e=>e.cached).length,'',current.warning||'',''];
 for(const edge of current.graph.edges){const node=current.graph.nodes.find(n=>n.url===edge.target);lines.push('## '+edge.mechanism,edge.parent+' → '+edge.target,'','Source: '+edge.source_url,'Observed: '+edge.fetched_at,'Receipt SHA-256: '+edge.source_hash,'',...edge.quote.split('\n').map(line=>'> '+line),'',edge.detail||'',node?.explanation||'','');
  if(edge.connection?.pivot_source){const origin=edge.connection.pivot_source;lines.push('### Published metadata behind this search','Query: '+edge.connection.query,'Source: '+origin.source_url,'Observed: '+origin.fetched_at,'Receipt SHA-256: '+origin.source_hash,...String(origin.quote||'').split('\n').map(line=>'> '+line),'Destination publishes matching email: '+String(edge.connection.destination_email_match??'not checked'),'This search hypothesis does not authenticate mailbox ownership or account identity.','');}
 }
 for(const page of current.evidence_pages||[]){
  lines.push('## Source record',page.url,'','Observation: '+evidencePageLabel(page),'Observed: '+page.fetched_at,'Receipt SHA-256: '+page.source_hash,'',...String(page.quote||'').split('\n').map(line=>'> '+line),'',page.interpretation||'');
  for(const prior of page.previous_observations||[])lines.push('','Earlier observation: '+evidencePageLabel(prior),'Observed: '+(prior.fetched_at||''),'Receipt SHA-256: '+(prior.source_hash||''),...String(prior.quote||'').split('\n').map(line=>'> '+line));
  if(page.parent_page_url)lines.push('Upstream page: '+page.parent_page_url);
  for(const link of page.published_links||[])lines.push('Published destination: '+link.url,...String(link.quote||'').split('\n').map(line=>'> '+line));
  for(const reference of page.published_references||[])lines.push('Reached from: '+reference.parent,'Reference source: '+reference.source_url,'Reference receipt SHA-256: '+reference.source_hash,...String(reference.quote||'').split('\n').map(line=>'> '+line));
  lines.push('');
 }
 for(const node of current.graph.nodes)for(const fact of node.facts||[]){lines.push('## Sourced profile fact',node.url,(fact.field||fact.type||'Source observation')+': '+factValue(fact),'Source: '+fact.source_url,'Observed: '+fact.fetched_at,'Receipt SHA-256: '+fact.source_hash,...String(fact.quote||'').split('\n').map(line=>'> '+line),'');
  if(fact.type==='public_email_pivot')lines.push('Public search: '+fact.search_state,'```json',JSON.stringify({query:fact.query,search_response:fact.search_response,leads:fact.leads},null,2),'```',fact.interpretation,'');
 }
 for(const statement of current.operator_confirmations||[])lines.push('## Operator ownership statement',
  statement.account_url,'Decision: '+(statement.decision||(statement.confirmed===false?'withdrawn':'confirmed')),
  'Recorded: '+statement.confirmed_at,'Source run: '+statement.run_id,
  ...String(statement.statement||'').split('\n').map(line=>'> '+line),
  'Operator statement only; machine evidence and support scores are unchanged.','');
 if(current.connections?.length)lines.push('## Published connection records','These provider claims are separate from human identity confidence.','```json',JSON.stringify(current.connections,null,2),'```','');
 if(current.expansion_history?.length)lines.push('## Deep-dive history','```json',JSON.stringify(current.expansion_history,null,2),'```','');
 if(current.expansion_ledger)lines.push('## This expansion: discovery sources and new findings','```json',JSON.stringify(current.expansion_ledger,null,2),'```','');
 lines.push('## Full platform probe ledger','','Existence/access observations; these do not prove human ownership.','');
 for(const probe of current.platform_probes||[])lines.push('```json',JSON.stringify(probe,null,2),'```','');
 lines.push('## Access limits','',...(current.events||[]).filter(e=>!['ok','absent'].includes(e.state)).map(e=>e.state+' · '+e.url+' · '+e.note));
 const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='unincognito-'+current.subject_id+'-evidence.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

function sameEvidence(a,b){return Boolean(a&&b&&['parent','target','mechanism','source_url','quote'].every(key=>a[key]===b[key]));}

async function startDeepDive(url,contactId=null){
 if(busy)return;
 const previous=current,priorSelection=selected;
 try{
  const node=previous?.graph?.nodes.find(item=>item.url===url);
  if(!previous?.run_id||!isExpandableProfile(node))throw Error('Load a saved investigation and select a discovered profile first.');
  if(!node.provided_seed&&!graphLogic.confirmationFor(previous,node))throw Error('Approve this account with ✓ Correct before expanding its public content.');
  const subject=subjects.find(item=>item.id===previous.subject_id);
  if(node.operator_decision==='excluded')throw Error('This profile was excluded. Correct the shortlist first.');
  selected=url;setBusy(true);
  current={...previous,state:'loading',stage:'Starting a fresh-budget deep dive',expansion:{seed_url:url,state:'loading',request_budget:150},expansion_ledger:null};
  render();$('message').textContent='Deep dive from '+url+' · fresh 150-request budget. Existing evidence remains visible.';
  const job=await api('/api/scans',{method:'POST',body:JSON.stringify({subject_id:previous.subject_id,mode:previous.mode,
   deep_dive_of:previous.run_id,node_url:url,contact_id:contactId,confirm_own_profile:true,occupation:previous.subject_context?.occupation||subject?.context?.occupation||''})});
  pollFailures=0;await watchInvestigation(job.run_id);
 }catch(error){current=previous;selected=priorSelection;setBusy(false);render();$('message').textContent=error.message;}
}

async function replayExpansion(runId,seed){
 if(await loadSavedRun(runId,seed)){
  $('message').textContent='Replaying saved expansion '+runId+'. No external requests were made.';
 }
}

function renderExpansionSummaries(slot,entries,seed){
 slot.replaceChildren();
 if(!entries.length){slot.append(element('p','No operator deep dive has been recorded for this profile.','hint'));return;}
 for(const entry of entries){
  const card=element('article',undefined,'receipt');
  card.append(element('strong',entry.state+' · '+(entry.started_at||'starting')),
   element('p',(entry.requests||0)+' requests / '+(entry.request_budget||150)+' fresh budget · '+(entry.new_profile_urls?.length||0)+' new profiles · '+(entry.new_evidence_ids?.length||0)+' new evidence records'));
  const replay=element('button',entry.run_id===current?.run_id?'Viewing this saved expansion':'Replay saved expansion','text-button');
  replay.disabled=busy||!entry.run_id||entry.run_id===current?.run_id;
  replay.addEventListener('click',()=>replayExpansion(entry.run_id,seed));card.append(replay);slot.append(card);
 }
}

function renderDeepDiveInspector(node,box){
 if(!isExpandableProfile(node))return;
 const section=element('section',undefined,'deep-dive-controls');
 const approved=node.provided_seed||Boolean(graphLogic.confirmationFor(current,node)),expand=element('button','Expand public content','expand-public-content');expand.type='button';
 expand.disabled=busy||!current?.run_id||!approved||graphLogic.disconnected(current).has(node.url);
 expand.addEventListener('click',()=>startDeepDive(node.url));
 const jump=element('a','View account graph');jump.href='#graph';
 section.append(expand,element('p',approved?'Reads public profile fields, the GitHub profile README and up to three recent owned repository READMEs, plus published links. Up to 150 requests and 45 linked pages; blocked and unfinished pages stay visible in coverage.':'Use ✓ Correct to approve this account before expanding it.','hint'),jump,element('h3','Deep-dive history'));
 const slot=element('div');section.append(slot);box.append(section);
 const local=(current.expansion_history||[]).filter(entry=>entry.seed_url===node.url).slice().reverse();
 renderExpansionSummaries(slot,local,node.url);
 const runId=current.run_id,subjectId=current.subject_id;
 if(runId)api('/api/expansions?'+new URLSearchParams({subject_id:subjectId,node_url:node.url})).then(entries=>{
  if(current?.run_id===runId&&selected===node.url&&slot.isConnected)renderExpansionSummaries(slot,entries,node.url);
 }).catch(error=>{if(slot.isConnected)slot.append(element('p','Saved history unavailable: '+error.message,'message'));});
 if(current.expansion?.seed_url===node.url&&current.expansion_ledger){
  const ledger=current.expansion_ledger;
  const findings=element('details'),summary=element('summary','What this deep dive found · '+(ledger.findings?.length||0)+' new evidence records');findings.append(summary);
  for(const edge of ledger.findings||[]){const card=element('article',undefined,'receipt');card.append(safeLink(edge.target,edge.target),element('p',edge.mechanism+' · '+edge.parent),element('blockquote',edge.quote),sourceControl(edge),element('p',edge.explanation));findings.append(card);}
  for(const observation of ledger.profile_facts||[]){const fact=observation.fact,card=element('article',undefined,'receipt');card.append(safeLink(observation.profile_url,observation.profile_url),element('strong',fact.field),element('blockquote',fact.quote),sourceControl(fact));findings.append(card);}
  if(!ledger.findings?.length&&!ledger.profile_facts?.length)findings.append(element('p','No new evidence has been recorded in this expansion yet. Probe outcomes remain in Platform coverage.','hint'));
  section.append(findings);
 }
}

async function refreshReadiness(){
 try{const r=await api('/api/readiness');$('provider-readiness').textContent=r.provider.toUpperCase()+' · '+(r.state==='cooldown'?'Provider cooldown: retry after '+r.retry_after_seconds+' seconds. Cached observations remain available.':r.state==='missing_key'?'API key missing. Configure the provider before a live search.':r.state==='invalid_configuration'?'Invalid provider configuration.':'Key configured. Availability is verified when requests run.');}
 catch(error){$('provider-readiness').textContent='Provider readiness unavailable: '+error.message;}
}

async function refreshEmailReadiness(){
 try{const status=await api('/api/email/readiness');$('email-readiness').textContent=status.message;
  const supported=Array.isArray(status.oracle_supported_sites)&&status.oracle_supported_sites.includes('mozilla');
  $('email-oracle-enabled').disabled=!supported;$('email-oracle-readiness').textContent=supported?'Mozilla account-status adapter available; all oracle options default off.':'This backend does not advertise oracle support. Restart from the updated source to enable it.';
  if(!supported){$('email-oracle-enabled').checked=false;for(const id of ['email-oracle-mozilla','email-oracle-ack']){$(id).checked=false;$(id).disabled=true;}}
 }
 catch(error){$('email-readiness').textContent='Email delivery settings unavailable: '+error.message;}
}
function updateEmailSubject(subject){
 const key=[subject?.id,subject?.consent_at,subject?.ownership_confirmed_at,subject?.revoked_at].join('|');
 if(key===emailSubjectKey)return;
 emailSubjectKey=key;emailChallenge=null;$('email-verify-form').hidden=true;$('email-code').value='';$('email-message').textContent='';
 $('email-oracle-enabled').checked=false;for(const id of ['email-oracle-mozilla','email-oracle-ack']){$(id).checked=false;$(id).disabled=true;}
 clearTimeout(emailAuditTimer);emailAudit=null;renderEmailAudit();
 $('email-audit-address').replaceChildren(element('option','Verify a mailbox first'));$('email-audit-address').firstChild.value='';$('email-audit-address').disabled=true;$('email-audit-start').disabled=true;
 $('email-audit-history').replaceChildren(element('option','No saved audit selected'));$('email-audit-history').firstChild.value='';
 const eligible=subject?.operator_is_subject===true&&!subject?.synthetic&&!subject?.revoked_at;
 $('email-identity').textContent=eligible?'Email ownership for '+subject.name:'Select your own active identity first. Synthetic records cannot send real verification mail.';
 $('email-send-code').disabled=!eligible||emailBusy;$('email-verified-list').replaceChildren();
 refreshEmailReadiness();if(eligible){refreshVerifiedEmails(subject.id,key);refreshEmailAudits();}
}
async function refreshVerifiedEmails(subjectId,key=emailSubjectKey){
 try{
  const records=await api('/api/email/verified?'+new URLSearchParams({subject_id:subjectId}));
  if(key!==emailSubjectKey)return;
  const box=$('email-verified-list');box.replaceChildren();
  for(const record of records)box.append(element('p',record.email+' · ownership verified until '+new Date(record.expires_at_epoch*1000).toLocaleString()));
  const select=$('email-audit-address'),old=select.value;select.replaceChildren();
  for(const record of records){const option=element('option',record.email);option.value=record.email;select.append(option);}
  if(!records.length){const option=element('option','Verify a mailbox first');option.value='';select.append(option);}
  else if(records.some(record=>record.email===old))select.value=old;
  select.disabled=!records.length;updateEmailAuditStart();
 }catch(error){if(key===emailSubjectKey)$('email-message').textContent=error.message;}
}
$('email-code-form').addEventListener('submit',async event=>{
 event.preventDefault();if(emailBusy)return;
 const subject=subjects.find(item=>item.id===activeSubjectId),key=emailSubjectKey;
 try{
  if(!subject?.operator_is_subject||subject.synthetic||subject.revoked_at)throw Error('Select your own active identity before requesting an email code.');
  if(!$('email-own-confirm').checked)throw Error('Confirm that you own this email address.');
  emailBusy=true;$('email-send-code').disabled=true;$('email-message').textContent='Submitting your confirmation code through the configured SMTP sender…';
  const issued=await api('/api/email/request-code',{method:'POST',body:JSON.stringify({subject_id:subject.id,email:$('email-address').value.trim(),confirm_own_email:true})});
  if(key!==emailSubjectKey)return;
  emailChallenge={id:issued.challenge_id,subjectId:subject.id};$('email-verify-form').hidden=false;$('email-message').textContent=issued.message;
 }catch(error){if(key===emailSubjectKey)$('email-message').textContent=error.message;}
 finally{emailBusy=false;const selected=subjects.find(item=>item.id===activeSubjectId);$('email-send-code').disabled=selected?.operator_is_subject!==true||!!selected.synthetic||!!selected.revoked_at;}
});
$('email-verify-form').addEventListener('submit',async event=>{
 event.preventDefault();if(emailBusy||!emailChallenge)return;
 const challenge=emailChallenge,key=emailSubjectKey;
 try{
  emailBusy=true;$('email-submit-code').disabled=true;
  const verified=await api('/api/email/verify-code',{method:'POST',body:JSON.stringify({subject_id:challenge.subjectId,challenge_id:challenge.id,code:$('email-code').value.trim()})});
  if(key!==emailSubjectKey)return;
  emailChallenge=null;$('email-verify-form').hidden=true;$('email-message').textContent='Mailbox ownership verified: '+verified.email+'. Verification alone does not claim an account on any site.';
  await refreshVerifiedEmails(challenge.subjectId,key);
 }catch(error){if(key===emailSubjectKey)$('email-message').textContent=error.message;}
 finally{emailBusy=false;$('email-submit-code').disabled=false;$('email-code').value='';}
});
$('email-address').addEventListener('input',()=>{$('email-own-confirm').checked=false;emailChallenge=null;$('email-verify-form').hidden=true;});

function updateEmailAuditStart(){
 $('email-audit-start').disabled=emailAuditStarting||emailAudit?.state==='loading'||!$('email-audit-address').value;
}
function renderEmailAudit(){
 const body=$('email-audit-rows'),status=$('email-channel-status'),filter=$('email-channel-filter'),selectedChannel=filter.value;
 body.replaceChildren();status.replaceChildren();filter.replaceChildren(element('option','All channels'));filter.firstChild.value='';
 for(const channel of emailAudit?.channels||[]){
  const option=element('option',channel.channel);option.value=channel.channel;filter.append(option);
  status.append(element('p',channel.channel+' · '+channel.state+' · '+channel.rows.length+' observation(s). '+(channel.note||''),'hint'));
 }
 if([...filter.options].some(option=>option.value===selectedChannel))filter.value=selectedChannel;
 const rows=(emailAudit?.rows||[]).filter(row=>!filter.value||(row.channels||[row.channel]).includes(filter.value));
 for(const row of rows){
  const tr=element('tr');
  for(const text of [row.site,(row.channels||[row.channel]).join(', '),row.quote,(row.confidence||'')+' '+(row.interpretation||''),row.timestamp])tr.append(element('td',text||'Not recorded'));
  const link=element('td');link.append(safeLink(row.source_url,row.source_url));tr.append(link);body.append(tr);
 }
 if(!rows.length){const tr=element('tr'),cell=element('td',emailAudit?.state==='loading'?'Audit running; completed channels appear as they finish.':emailAudit?'No evidence rows for this filter. Review channel states above; this does not establish account absence.':'No audit selected.');cell.colSpan=6;tr.append(cell);body.append(tr);}
 $('email-audit-message').textContent=emailAudit?emailAudit.state+' · '+emailAudit.email+' · '+(emailAudit.requests||0)+' network request(s). '+(emailAudit.error||emailAudit.scope||''):'Verify a mailbox to enable an audit.';
 $('email-audit-export').disabled=!emailAudit;updateEmailAuditStart();
}
async function openEmailAudit(id,key=emailSubjectKey){
 clearTimeout(emailAuditTimer);
 const subjectId=activeSubjectId;
 try{
  const record=await api('/api/email/audits/'+encodeURIComponent(id)+'?'+new URLSearchParams({subject_id:subjectId}));
  if(key!==emailSubjectKey||$('email-audit-history').value!==id)return;
  const option=[...$('email-audit-history').options].find(item=>item.value===id);if(option)option.textContent=record.email+' · '+record.state+' · '+new Date(record.started_at).toLocaleString();
  emailAudit=record;renderEmailAudit();
  if(record.state==='loading')emailAuditTimer=setTimeout(()=>openEmailAudit(id,key),1500);
 }catch(error){if(key===emailSubjectKey){emailAudit=null;renderEmailAudit();$('email-audit-message').textContent=error.message;}}
}
async function refreshEmailAudits(preferId=''){
 const key=emailSubjectKey,subjectId=activeSubjectId;if(!subjectId)return;
 try{
  const records=await api('/api/email/audits?'+new URLSearchParams({subject_id:subjectId}));if(key!==emailSubjectKey)return;
  const select=$('email-audit-history'),selectedId=preferId||select.value||records.find(record=>record.state==='loading')?.audit_id||records[0]?.audit_id;
  select.replaceChildren(element('option','Choose a saved audit'));select.firstChild.value='';
  for(const record of records){const option=element('option',record.email+' · '+record.state+' · '+new Date(record.started_at).toLocaleString());option.value=record.audit_id;select.append(option);}
  if(records.some(record=>record.audit_id===selectedId)){select.value=selectedId;await openEmailAudit(selectedId,key);}
 }catch(error){if(key===emailSubjectKey)$('email-audit-message').textContent=error.message;}
}
$('email-audit-form').addEventListener('submit',async event=>{
 event.preventDefault();if(emailAuditStarting)return;const key=emailSubjectKey;
 try{
  emailAuditStarting=true;updateEmailAuditStart();
  const domains=$('email-audit-domains').value.trim().split(/\s+/).filter(Boolean);
  if(domains.length&&!$('email-domain-confirm').checked)throw Error('Confirm ownership of the supplied domains.');
  const oracleEnabled=$('email-oracle-enabled').checked;
  if(oracleEnabled&&(!$('email-oracle-mozilla').checked||!$('email-oracle-ack').checked))throw Error('Select the oracle site and acknowledge its warning.');
  const record=await api('/api/email/audits',{method:'POST',body:JSON.stringify({subject_id:activeSubjectId,email:$('email-audit-address').value,domains,confirm_own_domains:$('email-domain-confirm').checked,
   oracle_enabled:oracleEnabled,oracle_sites:oracleEnabled&&$('email-oracle-mozilla').checked?['mozilla']:[],acknowledge_oracle_warning:oracleEnabled&&$('email-oracle-ack').checked})});
  if(key===emailSubjectKey)await refreshEmailAudits(record.audit_id);
 }catch(error){if(key===emailSubjectKey)$('email-audit-message').textContent=error.message;}
 finally{emailAuditStarting=false;updateEmailAuditStart();}
});
$('email-audit-domains').addEventListener('input',()=>{$('email-domain-confirm').checked=false;});
$('email-oracle-enabled').addEventListener('change',()=>{for(const id of ['email-oracle-mozilla','email-oracle-ack']){$(id).checked=false;$(id).disabled=!$('email-oracle-enabled').checked;}});
$('email-audit-address').addEventListener('change',()=>{$('email-oracle-ack').checked=false;});
$('email-channel-filter').addEventListener('change',renderEmailAudit);
$('email-audit-history').addEventListener('change',()=>{clearTimeout(emailAuditTimer);emailAudit=null;renderEmailAudit();if($('email-audit-history').value)openEmailAudit($('email-audit-history').value);});
$('email-audit-reload').addEventListener('click',()=>refreshEmailAudits());
$('email-audit-export').addEventListener('click',async()=>{
 if(!emailAudit)return;const record=emailAudit,key=emailSubjectKey;
 try{
  const response=await fetch('/api/email/audits/'+encodeURIComponent(record.audit_id)+'/csv?'+new URLSearchParams({subject_id:record.subject_id,channel:$('email-channel-filter').value}),{headers:{'X-Session-Token':session}});
  if(!response.ok)throw Error((await response.json()).error||'Export failed');
  const blob=await response.blob();if(key!==emailSubjectKey)return;
  const url=URL.createObjectURL(blob),link=element('a','Download');link.href=url;link.download='mailbox-audit-'+record.audit_id+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }catch(error){if(key===emailSubjectKey)$('email-audit-message').textContent=error.message;}
});


function sourceControl(e){
 if(e.observation_type==='operator_input'||String(e.source_url||'').startsWith('subject:'))return element('p','Operator-supplied identifier; target responses are recorded under Platform coverage.','hint');
 const box=element('div',undefined,'source-control');
 let authenticatedEndpoint=false;
 try{const u=new URL(e.source_url);authenticatedEndpoint=['api.groq.com','api.search.brave.com','api.tavily.com','profile.xboxlive.com','peoplehub.xboxlive.com','user.auth.xboxlive.com','xsts.auth.xboxlive.com'].includes(u.hostname)||(u.hostname==='discord.com'&&u.pathname.startsWith('/api/'));}catch{}
 const redactedRequest=/email-sha256(?::|%3a)/i.test(String(e.source_url||''));
 if(redactedRequest)box.append(element('p','Request URL (email redacted): '+e.source_url,'hint'));
 else if(!authenticatedEndpoint)box.append(safeLink(e.source_url,'Open published source ↗'));
 const button=element('button','Inspect saved response','text-button');
 button.disabled=!current?.run_id;
 if(button.disabled)button.title='Load this investigation from saved history to inspect its receipt.';
 button.addEventListener('click',async()=>{
  button.disabled=true;button.textContent='Loading saved response…';
  try{
   const r=await api('/api/runs/'+encodeURIComponent(current.run_id)+'/receipts/'+encodeURIComponent(e.source_hash));
   const details=element('details',undefined,'saved-response');
   details.append(element('summary','Saved response · SHA-256 verified'),element('p',r.interpretation),element('p','Source: '+e.source_url),element('p','Full response: '+r.byte_count+' bytes · '+r.body_hash),element('pre',r.body));
   const traced=new Set();
   if(r.observations?.length)details.append(element('p','Run observations sharing this exact response body (different requests can return identical bytes):'));
   for(const observation of r.observations||[]){
    const traceKey=observation.url+'|'+(observation.resolved_url||'');
    if(!traced.has(traceKey)){details.append(element('p','Request: '+observation.url+(observation.resolved_url?' · Response URL: '+observation.resolved_url:' · Final URL was not recorded in this observation')));traced.add(traceKey);}
    for(const step of observation.redirects||[]){details.append(element('p','Redirect '+step.status+': '+step.source_url+' → '+step.target_url+' · '+(step.followed?'followed':'not followed')));}
   }
   if(r.truncated)details.append(element('p','Preview limited to 50,000 characters; integrity was checked against the complete saved body.'));
   details.open=true;box.append(details);button.textContent='Saved response loaded';button.hidden=true;
  }catch(error){button.disabled=false;button.textContent='Retry saved response';box.append(element('p',error.message,'message'));}
 });
 box.append(button);return box;
}

// Set the empty state before the asynchronous workspace restoration finishes.
render();

async function refreshConnectedGmail(){
 try{
  connectedGmail=await api('/api/gmail/source');
  $('gmail-status').textContent=connectedGmail.state==='imported_snapshot'?'Gmail: '+connectedGmail.records.length+' imported account notices':'No Gmail connector evidence imported in this workspace.';
 }catch(error){connectedGmail={state:'error',error:error.message,records:[]};$('gmail-status').textContent='Gmail evidence unavailable: '+error.message;}
 if(view==='gmail')record();
}
function renderGmailEvidence(box,filter){
 box.append(element('h2','Connected Gmail evidence'));
 if(!connectedGmail||connectedGmail.state!=='imported_snapshot'){
  box.append(element('p',connectedGmail?.error||'No connector snapshot is available. Gmail access belongs to the account connected in Codex.','hint'));return;
 }
 box.append(element('p',connectedGmail.display_name+' · '+connectedGmail.mailbox),
  element('p','Connector snapshot imported '+connectedGmail.snapshot_at+'. This mailbox source is separate from the selected public investigation.','hint'),element('p',connectedGmail.scope,'hint'));
 const rows=connectedGmail.records.filter(row=>JSON.stringify(row).toLowerCase().includes(filter));
 for(const row of rows){
  const card=element('article',undefined,'receipt');card.append(element('strong',row.subject),element('p',row.sender),element('blockquote',row.quote),safeLink(row.source_url,'Open source message in Gmail'),element('p','Message date: '+row.observed_at+' · Evidence digest: '+row.source_hash,'hint'));box.append(card);
 }
 if(!rows.length)box.append(element('p','No imported notices match this filter.','hint'));
}
$('gmail-view-source').addEventListener('click',()=>{view='gmail';$('filter').value='';document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t.dataset.view===view));record();$('findings').scrollIntoView({behavior:'smooth',block:'start'});});

$('search-name').addEventListener('input',()=>{$('search-consent').checked=false;document.body.classList.toggle('search-editing',Boolean($('search-name').value.trim()));});

function renderPublicEmail(box,filter){
 box.append(element('h2','Email evidence'));
 const channels=current?.email_channels||[];
 if(!channels.length){box.append(element('p','Start an email investigation to check public mentions, Gravatar, public commits and public keys. No mailbox sign-in is needed.','hint'));return;}
 const names={public_mentions:'Public web mentions',gravatar:'Gravatar',public_commits:'GitHub commit email',pgp_keyserver:'Public OpenPGP keys'};
 for(const channel of channels){
  const rows=(channel.rows||[]).filter(row=>JSON.stringify(row).toLowerCase().includes(filter));
  if(filter&&!rows.length&&!JSON.stringify([channel.email,channel.channel,channel.state,channel.note]).toLowerCase().includes(filter))continue;
  const section=element('section',undefined,'email-osint-channel');
  section.append(element('h3',(channel.email?channel.email+' · ':'')+(names[channel.channel]||channel.channel)),element('p',channel.state+' · '+(channel.rows?.length||0)+' observation(s)','badge'),element('p',channel.note||'','hint'));
  const origin=channel.discovery_source;
  if(origin?.source_hash)section.append(element('p','Published source behind this email check','hint'),element('blockquote',origin.quote||''),sourceControl(origin));
  for(const row of rows){
   const card=element('article',undefined,'receipt');
   card.append(element('strong',row.evidence_class||'Public observation'),element('blockquote',row.quote||''),element('p',row.interpretation||'Public observation; identity remains unverified.','hint'),element('p','Evidence format: '+row.quote_format,'hint'),sourceControl(row),element('p','Observed '+row.fetched_at+' · SHA-256 '+row.source_hash,'hint'));
   if(row.profile_url)card.append(safeLink(row.profile_url,'Observed destination'));
   section.append(card);
  }
  if(channel.incomplete||channel.unresolved_states?.length)section.append(element('p','Incomplete coverage: '+(channel.unresolved_states||[]).join(', '),'hint'));
  box.append(section);
 }
 const queue=current.expansion_queue||[];
 box.append(element('h3','Expansion coverage'),element('p',queue.filter(r=>r.state==='expanded').length+' readable leads expanded; '+queue.filter(r=>r.state==='unattempted').length+' recorded as unfinished.','hint'));
 for(const row of queue.filter(r=>r.state==='unattempted'&&JSON.stringify(r).toLowerCase().includes(filter)))box.append(element('p',row.url+' · '+row.reason,'hint'));
}

}

'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const element=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=String(text);if(cls)node.className=cls;return node;};
 const formatTime=value=>{if(!value)return '—';const date=new Date(typeof value==='number'?value*1000:value);return Number.isNaN(date.valueOf())?String(value):date.toLocaleString();};
 const text=value=>value===null||value===undefined||value===''?'—':typeof value==='object'?JSON.stringify(value):String(value);
 let bearer='',csrf='',me=null,current=null,currentId='',selectedURL=null,subjects=[],keys=[],usage=null,timer=null,refreshing=false,auditCursor=null,pendingScan=null,historyBefore=null;
 const graph=new TenantGraph.View($('account-graph'),selection=>inspect(selection));
 function notify(message,error=false,slot=$('app-message')){slot.textContent=message;slot.className='notice'+(error?' error':'');slot.hidden=!message;}
 function safeLink(url,label){try{const parsed=new URL(url);if(!['https:','http:'].includes(parsed.protocol)||parsed.username||parsed.password)throw Error();
  const link=element('a',label||url);link.href=parsed.href;link.target='_blank';link.rel='noopener noreferrer';return link;}catch{return element('span',label||url||'—');}}
 async function api(path,options={}){
  const response=await fetch(path,{...options,headers:{'Content-Type':'application/json','Authorization':'Bearer '+bearer,...options.headers}});
  if(response.status===401){location.assign('/login');throw Error('Your session ended. Sign in again.');}
  if(!response.ok){let result;try{result=await response.json();}catch{}const error=Error(typeof result?.detail==='string'?result.detail:'Request failed ('+response.status+')');
   error.result=result;error.status=response.status;error.retryAfter=Number(response.headers.get('Retry-After'))||10;throw error;}
  return options.raw?response:response.json();
 }
 function stateBadge(state){const node=element('span',String(state||'unknown').replaceAll('_',' '),'state-badge');node.dataset.state=state||'unknown';return node;}
 function button(label,handler,cls=''){const node=element('button',label,'button '+cls);node.type='button';node.addEventListener('click',async()=>{
  node.disabled=true;try{await handler();}catch(error){notify(error.message,true);}finally{node.disabled=false;}});return node;}
 function cell(row,key){if(key==='source_url')return row.source_url||row.page_url||row.url;if(key==='quote')return row.quote||row.evidence_quote||row.evidence;
  if(key==='result')return row.result||row.state||row.classification;if(key==='http_status')return row.http_status??row.status;return row[key];}
 function table(rows,columns,{empty='No records.',choose=null}={}){
  if(!rows.length)return element('p',empty,'empty-state');
  const scroll=element('div',undefined,'table-scroll'),table=element('table'),head=element('thead'),header=element('tr'),body=element('tbody');
  for(const [key,label] of columns)header.append(element('th',label));head.append(header);table.append(head,body);
  rows.forEach(row=>{const tr=element('tr');columns.forEach(([key])=>{const td=element('td'),value=cell(row,key);
   if(key==='source_url'&&value)td.append(safeLink(value));else if(choose&&key===columns[0][0]){const link=button(text(value),()=>choose(row),'table-inspect');td.append(link);}
   else td.textContent=key.endsWith('_at')||key==='date_iso'?formatTime(value):text(value);tr.append(td);});body.append(tr);});
  scroll.append(table);return scroll;
 }
 function evidenceRows(run){const rows=[...(run?.graph?.evidence||[]),...(run?.email_discovery_evidence||[]),...(run?.evidence||[])],seen=new Set();
  return rows.filter(row=>{const key=JSON.stringify(row);if(seen.has(key))return false;seen.add(key);return true;});}
 const findingDefinitions=[
  ['evidence','Evidence records',[['type','Type'],['quote','Evidence quote'],['source_url','Source URL'],['confidence','Confidence'],['fetched_at','Fetched at']]],
  ['email_evidence','Email discovery evidence',[['method','Method'],['type','Observation'],['quote','Evidence quote'],['source_url','Source URL'],['fetched_at','Fetched at']]],
  ['identities','Discovered handles',[['handle','Handle'],['platform_if_known','Platform'],['evidence_quote','Evidence quote'],['source_url','Source URL']]],
  ['coverage','Coverage matrix',[['handle','Handle'],['platform','Platform'],['result','Result'],['http_status','HTTP'],['reason','Reason'],['source_url','Source URL']]],
  ['activity','Network activity',[['url','URL'],['status','HTTP'],['state','Outcome'],['note','Reason'],['fetched_at','Fetched at']]]
 ];
 function findings(){if(!current)return;const query=$('finding-filter').value.trim().toLocaleLowerCase(),slot=$('findings-tables');slot.replaceChildren();
  const records={evidence:evidenceRows(current),email_evidence:current.email_discovery_evidence||[],identities:current.discovered_identities||[],coverage:current.coverage_matrix||[],activity:current.events||[]};
  for(const [key,label,columns] of findingDefinitions){const all=records[key],rows=all.filter(row=>JSON.stringify(row).toLocaleLowerCase().includes(query));
   const section=element('section',undefined,'findings-section'),heading=element('div',undefined,'table-heading'),title=element('div');
   title.append(element('h3',label),element('small',rows.length+' shown / '+all.length+' recorded'));heading.append(title,button('Export filtered CSV ↗',()=>download('csv',key,query),'subtle'));
   section.append(heading,table(rows,columns,{empty:query?'No records match this filter.':key==='identities'?'No qualifying handles were extracted.':'No '+label.toLowerCase()+' recorded.',
    choose:key==='evidence'||key==='email_evidence'?row=>inspect({record:row}):null}));slot.append(section);
  }
 }
 function sourceRecord(row){const article=element('article',undefined,'source-item');article.append(element('h3',row.type||row.observation_type||row.mechanism||'Source observation'));
  if(row.quote||row.evidence_quote)article.append(element('blockquote',row.quote||row.evidence_quote));else article.append(element('p','No quote recorded.','muted'));
  const source=row.source_url||row.page_url||row.url;if(source)article.append(safeLink(source));
  const details=element('dl');for(const [label,value] of [['Fetched at',row.fetched_at],['Receipt SHA-256',row.page_hash||row.source_hash||row.body_hash],['Source family',row.source_family],
   ['Tier',row.strength_tier||row.type],['Base weight',row.weight],['Reason',row.reason||row.detail]]){if(value===undefined||value===null)continue;details.append(element('dt',label),element('dd',text(value)));}
  const full=element('details');full.append(element('summary','Full evidence row'),element('pre',JSON.stringify(row,null,2)));article.append(details,full);return article;
 }
 function inspect({node,edge,edges,record}){
  const slot=$('inspector');slot.replaceChildren();let rows=[];
  if(node){slot.append(element('h2',node.identifier||node.name||node.handle||node.platform||'Provided seed'),element('p',node.namesake_status||node.state||node.kind||'Observation','muted'));
   if(node.url)slot.append(safeLink(node.fetch_url||node.url));
   if(node.explanation)slot.append(element('p',node.explanation));if(typeof node.score==='number')slot.append(element('p','Support index '+Math.round(node.score*100)+'/100 · uncalibrated'));
   rows=[...(node.evidence||[]),...(node.facts||[]),...(current?.graph?.edges||[]).filter(item=>item.target===node.url||item.parent===node.url)];
   if(node.calculation){const calculation=element('details'),summary=element('summary','Confidence arithmetic and source families');calculation.append(summary,element('pre',JSON.stringify(node.calculation,null,2)));slot.append(calculation);}
   if(node.namesake_check||node.namesake_fields){const check=element('details');check.append(element('summary','Namesake fields checked'),element('pre',JSON.stringify(node.namesake_check||node.namesake_fields,null,2)));slot.append(check);}
   selectedURL=node.url;graph.render(current,$('graph-search').value,$('show-excluded').checked,node.url);
  }else if(edge){slot.append(element('h2','Recorded connection'));rows=edges||[edge];const ids=new Set(rows.flatMap(row=>[row.evidence_id,...(row.evidence_ids||[])]));
   rows.push(...evidenceRows(current).filter(item=>ids.has(item.id)));}
  else if(record){slot.append(element('h2','Evidence record'));rows=[record];}
  const seen=new Set();rows=rows.filter(item=>{const key=JSON.stringify(item);if(seen.has(key))return false;seen.add(key);return true;});
  slot.append(element('p',rows.length+' source records','muted'));rows.forEach(item=>slot.append(sourceRecord(item)));
  if(!rows.length)slot.append(element('p','This node has no supporting source records yet.','empty-note'));
 }
 function draw(){const projection=graph.render(current,$('graph-search').value,$('show-excluded').checked,selectedURL);$('graph-count').textContent=projection.total+' saved nodes · '+(current?.graph?.edges?.length||0)+' edges';
  $('graph-empty').hidden=projection.nodes.length>0&&projection.links.length>0;
  $('graph-empty').textContent=!projection.nodes.length?'No qualifying discoveries yet. The supplied seed remains visible.':'No connecting evidence recorded for these nodes.';
 }
 async function openRun(id,{scroll=false}={}){
  const run=await api('/api/investigations/'+encodeURIComponent(id));
  if(currentId!==id){selectedURL=null;$('inspector').replaceChildren(element('h2','Read the connection.'),element('p','Choose a node or edge to inspect its source records.','muted'));}
  current={...run,run_id:id};currentId=id;$('investigation').hidden=false;
  const subject=subjects.find(row=>row.id===run.subject_id);$('run-title').textContent=(run.synthetic?'Synthetic · ':'')+(run.subject_name||subject?.name||'Investigation '+id.slice(0,8));
  $('run-label').textContent='INVESTIGATION / '+id.slice(0,12);$('run-warning').textContent=run.warning||'';
  $('run-state').textContent=String(run.state||'unknown').replaceAll('_',' ');$('run-state').dataset.state=run.state||'unknown';
  draw();findings();for(const row of document.querySelectorAll('.history-entry'))row.classList.toggle('selected',row.dataset.id===id);
  if(scroll)$('investigation').scrollIntoView({behavior:'smooth',block:'start'});
 }
 async function refreshDashboard(){
  if(refreshing)return;refreshing=true;
  try{
   const [history,counts,people]=await Promise.all([api('/api/investigations'+(historyBefore?'?before='+encodeURIComponent(historyBefore):'')),api('/api/usage'),api('/api/subjects')]);
   const runs=history.investigations;usage=counts;subjects=people;
   $('scans-usage').textContent=counts.scans_used;$('scans-limit').textContent='of '+counts.scans_limit+' monthly scans';
   $('requests-usage').textContent=counts.requests_used.toLocaleString();$('requests-limit').textContent='of '+counts.requests_limit.toLocaleString()+' monthly attempts';
   $('queue-usage').textContent=counts.running+' / '+counts.queued;$('plan-label').textContent=counts.plan;$('tenant-plan').textContent=counts.plan.toUpperCase()+' · '+me.role.replaceAll('_',' ');
   const slot=$('history-list');slot.replaceChildren();
   if(!runs.length){const empty=element('div',undefined,'history-empty');empty.append(element('p','No investigations yet. Add a consenting subject and follow the public trail.'),Object.assign(element('a','Create your first investigation ↗','button'),{href:'#new'}));slot.append(empty);}
   for(const run of runs){const subject=people.find(row=>row.id===run.subject_id),row=element('button',undefined,'history-entry');row.type='button';row.dataset.id=run.id;
    const title=element('div');title.append(element('strong',subject?.name||'Investigation '+run.id.slice(0,8)),element('small',run.id.slice(0,12)+' · '+formatTime(run.created_at)));
    row.append(title,stateBadge(run.state),element('small',(run.search_provider||'public web').toUpperCase()+' ↗'));row.classList.toggle('selected',run.id===currentId);
    row.addEventListener('click',()=>{location.hash='run/'+encodeURIComponent(run.id);});slot.append(row);
   }
   const pages=element('div',undefined,'key-actions');
   if(historyBefore)pages.append(button('← Latest investigations',async()=>{historyBefore=null;await refreshDashboard();},'subtle'));
   if(history.next_cursor)pages.append(button('Older investigations →',async()=>{historyBefore=history.next_cursor;await refreshDashboard();},'subtle'));
   slot.append(pages);
   if(currentId&&runs.some(run=>run.id===currentId))await openRun(currentId);
   clearTimeout(timer);if(counts.running||counts.queued)timer=setTimeout(()=>refreshDashboard().catch(error=>handlePollError(error)),5000);
  }finally{refreshing=false;}
 }
 function handlePollError(error){notify(error.message,true);clearTimeout(timer);timer=setTimeout(()=>refreshDashboard().catch(handlePollError),Math.max(10,error.retryAfter||10)*1000);}
 async function download(format='json',section='evidence',query=''){
  if(!currentId)return;const parameters=new URLSearchParams({format,table:section,q:query});
  const response=await api('/api/investigations/'+encodeURIComponent(currentId)+'/export?'+parameters,{raw:true});
  const blob=await response.blob(),url=URL.createObjectURL(blob),link=element('a');link.href=url;link.download='investigation-'+currentId.slice(0,12)+(format==='csv'?'-'+section:'')+'.'+format;
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 async function loadKeys(){const result=await api('/api/settings/keys');keys=result.keys;const slot=$('key-settings');slot.replaceChildren();
  $('intake-key-state').replaceChildren();const configured=keys.some(row=>row.provider==='tavily'&&row.configured);
  $('intake-key-state').append(element('span',configured?'Tavily key configured. Provider availability is checked during requests. ':'Add your Tavily key before starting a scan. '));
  if(!configured){const link=element('a','Open provider keys ↗');link.href='#keys';$('intake-key-state').append(link);}
  for(const row of keys){const card=element('article',undefined,'card settings-card'),form=element('form',undefined,'key-form'),heading=element('h2',row.provider==='tavily'?'Tavily search':'HIBP breach metadata');
   card.append(heading,element('p',row.provider==='tavily'?'Public-web search for your workspace.':'Optional. Reports historical breach observations.'));
   const masked=element('p',row.masked||'Not configured','masked-key'),label=element('label','New key'),input=element('input');input.type='password';input.autocomplete='off';input.required=true;label.append(input);
   const actions=element('div',undefined,'key-actions'),save=element('button',row.configured?'Replace key':'Save key','button primary');save.type='submit';actions.append(save);
   if(row.configured)actions.append(button('Remove',async()=>{await api('/api/settings/keys/'+row.provider,{method:'DELETE'});await loadKeys();notify('Provider key removed.');},'subtle'));
   form.append(masked,label,actions);form.addEventListener('submit',async event=>{event.preventDefault();save.disabled=true;try{
    await api('/api/settings/keys/'+row.provider,{method:'PUT',body:JSON.stringify({api_key:input.value})});input.value='';await loadKeys();notify('Provider key saved.');
   }catch(error){notify(error.message,true);}finally{input.value='';save.disabled=false;}});card.append(form);slot.append(card);
  }
 }
 async function loadBilling(){const [values,counts]=await Promise.all([api('/api/billing'),api('/api/usage')]),slot=$('billing-settings');slot.replaceChildren();
  slot.append(element('h2',values.plan.toUpperCase()+' plan'),element('p',counts.scans_used+' / '+counts.scans_limit+' scans · '+counts.requests_used+' / '+counts.requests_limit+' HTTP attempts in '+counts.period));
  slot.append(element('p','Concurrent scans: '+counts.concurrency_limit+' · Subscription: '+values.state));
  if(values.grace_until)slot.append(element('p','Payment grace ends '+formatTime(values.grace_until)));
  if(values.cancel_at_period_end)slot.append(element('p','Cancellation is scheduled for the end of the current billing period.'));
  if(!values.enabled){slot.append(element('p','Billing is disabled on this server. No payment setup is required.'));return;}
  const actions=element('div',undefined,'key-actions');
  if(['none','canceled','incomplete_expired'].includes(values.state))actions.append(button('Review Pro plan on Stripe ↗',async()=>{const result=await api('/api/billing/checkout',{method:'POST'});location.assign(result.url);},'primary'));
  if(values.has_customer)actions.append(button('Manage subscription ↗',async()=>{const result=await api('/api/billing/portal',{method:'POST'});location.assign(result.url);}));slot.append(actions);
 }
 async function loadAccount(){const values=await api('/api/settings/account'),slot=$('account-settings');slot.replaceChildren();
  slot.append(element('h2','Delete my account and workspace'),element('p','Tenant '+values.tenant_id+'. This disables all operators, revokes sessions, interrupts scans and cancels any subscription immediately. Evidence and provider keys are erased after '+values.grace_days+' days.'));
  const form=element('form'),label=element('label','Type tenant ID '+values.tenant_id+' to confirm'),input=element('input');input.required=true;input.autocomplete='off';input.inputMode='numeric';label.append(input);
  const immediateLabel=element('label',undefined,'check'),immediate=element('input');immediate.type='checkbox';immediateLabel.append(immediate,document.createTextNode(' Erase permanently now, without the grace period'));
  const submit=element('button','Delete my workspace','button danger');submit.type='submit';form.append(label,immediateLabel,submit);slot.append(form);
  form.addEventListener('submit',async event=>{event.preventDefault();submit.disabled=true;
   try{if(input.value!==String(values.tenant_id))throw Error('Enter the exact tenant ID to confirm erasure.');
    let result;try{result=await api('/api/settings/account',{method:'DELETE',body:JSON.stringify({confirmation:input.value,immediate:immediate.checked})});}
    catch(error){if(error.result?.state!=='pending_retry')throw error;result=error.result;}
    bearer='';current=null;subjects=[];keys=[];if(timer)clearTimeout(timer);
    const blob=new Blob([JSON.stringify(result,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),link=element('a');link.href=url;link.download='deletion-receipt.json';link.click();URL.revokeObjectURL(url);
    location.assign('/account-deleted');
   }catch(error){notify(error.message,true);submit.disabled=false;}
  });
 }
 const auditColumns=[['created_at','Time'],['action','Action'],['operator_id','Operator reference'],['target_ref','Target reference'],['metadata','Details']];
 async function loadAudit(before=null){const result=await api('/api/audit'+(before?'?before='+encodeURIComponent(before):''));auditCursor=result.next_cursor;
  $('audit-table').replaceChildren(table(result.events,auditColumns,{empty:'No audit events yet.'}));$('audit-older').hidden=!auditCursor;}
 async function loadAdmin(after=0){
  const result=await api('/api/admin/tenants?after='+after),slot=$('admin-tenants');slot.replaceChildren();
  const rows=result.tenants.map(row=>({...row,usage:(row.scans_used||0)+' scans / '+(row.requests_used||0)+' requests'}));
  slot.append(table(rows,[['id','Tenant'],['name','Organization'],['plan','Plan'],['status','State'],['usage','This month']]));
  for(const row of rows){const line=element('div',undefined,'admin-form');line.append(element('strong','Tenant '+row.id+' · '+row.name));
   line.append(button(row.status==='active'?'Suspend':'Resume',async()=>{await api('/api/admin/tenants/'+row.id+'/status',{method:'POST',body:JSON.stringify({status:row.status==='active'?'suspended':'active'})});await loadAdmin();},'subtle'));
   const label=element('label','Type tenant ID for immediate, permanent deletion'),confirmation=element('input');confirmation.placeholder=String(row.id);confirmation.inputMode='numeric';label.append(confirmation);line.append(label,
    button('Delete tenant',async()=>{if(confirmation.value!==String(row.id))throw Error('Enter the exact tenant ID to confirm erasure.');await api('/api/admin/tenants/'+row.id,{method:'DELETE',body:JSON.stringify({confirmation:String(row.id)})});await loadAdmin();},'danger'));
   slot.append(line);
  }
  if(result.next_after)slot.append(button('Next tenants →',()=>loadAdmin(result.next_after),'subtle'));
  await loadPlatformAudit();
 }
 async function loadPlatformAudit(before=null){const log=await api('/api/admin/audit'+(before?'?before='+encodeURIComponent(before):'')),slot=$('platform-audit');
  slot.replaceChildren(table(log.events,[['tenant_id','Tenant'],...auditColumns]));if(log.next_cursor)slot.append(button('Older platform events →',()=>loadPlatformAudit(log.next_cursor),'subtle'));}
 async function route(){
  const hash=location.hash.slice(1)||'workspace',[name,id]=hash.split('/'),panel=name==='run'?'workspace':name;
  if(!['workspace','new','keys','billing','account','audit','admin'].includes(panel)){location.hash='workspace';return;}
  for(const node of document.querySelectorAll('[data-panel]'))node.hidden=node.dataset.panel!==panel;
  for(const node of document.querySelectorAll('[data-nav]'))node.classList.toggle('active',node.dataset.nav===panel);
  $('breadcrumb').textContent='Workspace / '+({workspace:'Investigations',new:'New investigation',keys:'Provider keys',billing:'Plan & usage',account:'Account',audit:'Audit log',admin:'Platform administration'}[panel]);notify('');
  try{
   if(panel==='workspace'){await refreshDashboard();if(name==='run'&&id)await openRun(decodeURIComponent(id),{scroll:true});}
   else if(panel==='new'||panel==='keys')await loadKeys();else if(panel==='billing')await loadBilling();else if(panel==='account')await loadAccount();else if(panel==='audit')await loadAudit();else if(panel==='admin')await loadAdmin();
  }catch(error){notify(error.message,true);}
 }
 $('seed-type').addEventListener('change',()=>{const type=$('seed-type').value,label=$('seed-label'),input=$('seed-value');
  label.firstChild.textContent={email:'Email address',profile:'Public profile URL',name:'Full name'}[type];input.type=type==='email'?'email':type==='profile'?'url':'text';
  input.placeholder={email:'name@example.com',profile:'https://github.com/handle',name:'Full name'}[type];$('context-occupation').required=type==='name';pendingScan=null;});
 $('new-scan-form').addEventListener('change',()=>{pendingScan=null;});
 $('new-scan-form').addEventListener('submit',async event=>{
  event.preventDefault();const start=$('start-scan');start.disabled=true;notify('',false,$('intake-message'));
  try{const type=$('seed-type').value,seed=$('seed-value').value.trim(),context={};
   for(const key of ['occupation','city','college','employer'])if($('context-'+key).value.trim())context[key]=$('context-'+key).value.trim();
   if(type==='name'&&!context.occupation)throw Error('Enter the subject’s role before starting a name search.');
   if(!$('consent').checked)throw Error('Confirm adult-subject consent before starting.');
   if(!keys.some(row=>row.provider==='tavily'&&row.configured))throw Error('Add a Tavily key in Provider keys before starting.');
   if(!pendingScan){const values={name:$('subject-name').value.trim()||(type==='name'?seed:undefined),context,confirm_consent:true,adult:true};
    if(type!=='name')values[type]=seed;const result=await api('/api/subjects',{method:'POST',body:JSON.stringify(values)});
    pendingScan={subject_id:result.subject_id,idempotency:crypto.randomUUID()};}
   const job=await api('/api/scans',{method:'POST',headers:{'Idempotency-Key':pendingScan.idempotency},body:JSON.stringify({subject_id:pendingScan.subject_id,
    options:{budget:Number($('request-budget').value),anonymize:$('anonymize').checked}})});
   pendingScan=null;historyBefore=null;location.hash='run/'+encodeURIComponent(job.id);
  }catch(error){notify(error.message,true,$('intake-message'));}finally{start.disabled=false;}
 });
 $('refresh-history').addEventListener('click',()=>refreshDashboard().catch(error=>notify(error.message,true)));
 $('graph-search').addEventListener('input',draw);$('show-excluded').addEventListener('change',draw);$('finding-filter').addEventListener('input',findings);
 $('zoom-in').addEventListener('click',()=>graph.zoom(1.25));$('zoom-out').addEventListener('click',()=>graph.zoom(.8));$('graph-fit').addEventListener('click',()=>graph.fit());
 $('export-json').addEventListener('click',()=>download().catch(error=>notify(error.message,true)));
 $('audit-older').addEventListener('click',()=>loadAudit(auditCursor).catch(error=>notify(error.message,true)));
 $('signout').addEventListener('click',async()=>{try{const response=await fetch('/logout',{method:'POST',redirect:'manual',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:'{}'});
  if(!response.ok&&response.status!==303&&response.type!=='opaqueredirect')throw Error('Sign out failed. Retry while your session is still active.');
  bearer='';location.assign('/login');}catch(error){notify(error.message,true);}});
 window.addEventListener('hashchange',()=>route());
 async function boot(){
  try{const response=await fetch('/auth/session',{redirect:'manual'});if(!response.ok){location.assign('/login');return;}const session=await response.json();csrf=session.csrf;
   const token=await fetch('/auth/token',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:'{}'});
   if(!token.ok)throw Error('Unable to open the workspace session. Sign in again.');bearer=(await token.json()).access_token;me=await api('/api/me');
   $('tenant-name').textContent=me.tenant_name||'Workspace '+me.tenant_id;$('admin-nav').hidden=me.role!=='platform_admin';
   if(me.role==='operator')for(const name of ['keys','billing','account','audit'])document.querySelector('[data-nav="'+name+'"]').hidden=true;
   await route();
  }catch(error){notify(error.message,true);}
 }
 boot();
})();

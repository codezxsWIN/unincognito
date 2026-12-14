'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {project,confirmationFor}=require('../unincognito/static/app.js');

test('operator rejection cuts a branch, selection and search cannot resurrect it, undo restores it',()=>{
 const run=fixture(),account=run.graph.nodes[1],child=run.graph.nodes[2],before=JSON.stringify(run.graph);
 const event={type:'operator_account_confirmation',subject_id:run.subject_id,account_url:account.url,consent_sha256:run.consent_sha256,confirmed:false,decision:'rejected'};
 run.operator_confirmations=[event];
 for(const query of ['',account.handle]){
  const view=project(run,'published',account.url,query);
  assert.equal(view.nodes.includes(account),false);assert.equal(view.nodes.includes(child),false);
 }
 assert.ok(project(run,'all').nodes.includes(account));
 assert.ok(project(run,'all').removed.has(account.url));
 assert.equal(JSON.stringify(run.graph),before);
 run.operator_confirmations.push({...event,decision:'withdrawn'});
 assert.ok(project(run).nodes.includes(account));assert.ok(project(run).nodes.includes(child));
});

test('an alternative published path or an explicit approval preserves a child',()=>{
 const run=fixture(),account=run.graph.nodes[1],child=run.graph.nodes[2];
 run.operator_confirmations=[{type:'operator_account_confirmation',subject_id:run.subject_id,account_url:account.url,consent_sha256:run.consent_sha256,confirmed:false,decision:'rejected'}];
 run.graph.edges.push({parent:run.graph.nodes[0].url,target:child.url,type:'profile_publishes_url'});
 assert.ok(project(run).nodes.includes(child));
 run.graph.edges.pop();
 run.operator_confirmations.push({...run.operator_confirmations[0],account_url:child.url,confirmed:true,decision:'confirmed'});
 assert.ok(project(run).nodes.includes(child));
});

test('public mode does not automatically render every search lead as a connection',()=>{
 const run=fixture();run.public_web_mode=true;
 assert.equal(project(run).nodes.some(node=>node.handle==='weak'),false);
});

test('failed search admission cannot reappear through all-leads, selection or graph search',()=>{
 const run=fixture(),node=run.graph.nodes[3];run.account_view={not_admitted_urls:[node.url]};
 for(const mode of ['published','all','approved']){
  assert.equal(project(run,mode,node.url,'weak').nodes.includes(node),false);
 }
});

test('approved-only view contains no inferred extra accounts',()=>{
 const run=fixture(),account=run.graph.nodes[3];
 run.operator_confirmations=[{type:'operator_account_confirmation',subject_id:run.subject_id,account_url:account.url,consent_sha256:run.consent_sha256,confirmed:true,decision:'confirmed'}];
 assert.deepEqual(project(run,'approved').nodes.map(node=>node.handle),['seed','weak']);
 const overlay=project(run,'approved').edges.find(edge=>edge.type==='operator_reviewed');
 assert.equal(overlay.observation_type,'operator_account_confirmation');assert.equal(overlay.target,account.url);
 assert.equal(run.graph.edges.some(edge=>edge.type==='operator_reviewed'),false);
});

test('profile aliases and GitHub utility resources do not multiply accounts in the graph',()=>{
 const run=fixture(),seed=run.graph.nodes[0],alias={...seed,url:seed.url+'?tab=stars',provided_seed:false};
 const resource={url:'https://github.com/login',kind:'public_page',platform:'web'};
 run.public_web_mode=true;run.graph.seed_url=seed.url;run.graph.nodes.push(alias,resource);
 run.account_view={aliases:{[alias.url]:seed.url},resource_urls:[resource.url]};
 const view=project(run,'all');assert.equal(view.nodes.includes(alias),false);assert.equal(view.nodes.includes(resource),false);
});

test('email seed stays central while public email evidence and handles remain visible',()=>{
 const root={url:'subject:email',kind:'email_seed',provided_seed:true,platform:'email'};
 const page={url:'https://example.org/about',kind:'public_page',platform:'web',handle:'example.org',state:'ok'};
 const handle={url:'urn:email-handle:observed',kind:'discovered_handle',platform:'username',handle:'other.handle',state:'observed'};
 const run={subject_id:'email',limits:{hops:3},graph:{nodes:[root,page,handle],edges:[
  {parent:root.url,target:page.url,mechanism:'email',observation_type:'email_in_public_page',connection:{email_seed_sha256:'test-hash'}},
  {parent:page.url,target:handle.url,mechanism:'email',observation_type:'email_handle_extraction',connection:{email_seed_sha256:'test-hash'}}
 ]}};
 assert.deepEqual(project(run).nodes.map(n=>n.url),[page.url,handle.url]);
 assert.equal(project(run).total,2);
 assert.equal(project({...run,graph:{nodes:[root],edges:[]}}).nodes.length,0);
});

function fixture(){
 const seed={url:'https://github.com/seed',platform:'github',handle:'seed',provided_seed:true,state:'ok',hop:0,evidence:[]};
 const declared={url:'https://codeberg.org/alias',platform:'codeberg',handle:'alias',state:'ok',hop:1,evidence:[]};
 const next={url:'https://medium.com/@another',platform:'medium',handle:'another',state:'ok',hop:2,evidence:[]};
 const weak={url:'https://dev.to/weak',platform:'devto',handle:'weak',state:'ok',hop:1,evidence:[]};
 const rejected={url:'https://github.com/other',platform:'github',handle:'other',state:'ok',hop:1,namesake_status:'excluded',evidence:[]};
 return {run_id:'run-a',subject_id:'s',consent_sha256:'consent-a',limits:{hops:3},graph:{nodes:[seed,declared,next,weak,rejected],edges:[
  {parent:'subject:s',target:seed.url,mechanism:'seed',observation_type:'operator_input'},
  {parent:seed.url,target:declared.url,mechanism:'crosslink',hard:true,strength_tier:'self_declaration_plus_fetch_confirmation'},
  {parent:declared.url,target:next.url,mechanism:'crosslink',observation_type:'provider_rendered_page'},
  {parent:seed.url,target:weak.url,mechanism:'crosslink',hard:false},
  {parent:seed.url,target:rejected.url,mechanism:'seed',observation_type:'search_provider_record'}
 ]}};
}

test('published view retains the seed and sourced branch without changing saved data',()=>{
 const run=fixture(),before=JSON.stringify(run),view=project(run);
 assert.deepEqual(view.nodes.map(n=>n.handle),['seed','alias','another']);
 assert.equal(view.total,5);
 assert.equal(JSON.stringify(run),before);
 assert.equal(project(run,'all').nodes.length,5);
});

test('confirmation belongs to the exact subject, account and consent or original run',()=>{
 const run=fixture(),node=run.graph.nodes[3];
 const receipt={type:'operator_account_confirmation',subject_id:'s',account_url:node.url,consent_sha256:'consent-a',statement:'Confirmed'};
 run.operator_confirmations=[receipt];
 assert.equal(confirmationFor(run,node),receipt);
 assert.ok(project(run).nodes.includes(node));
 for(const altered of [{subject_id:'other'},{consent_sha256:'other'},{account_url:run.graph.nodes[1].url},{confirmed:false},{decision:'uncertain'}]){
  run.operator_confirmations=[{...receipt,...altered}];assert.equal(confirmationFor(run,node),null);
 }
 const legacy={...receipt};delete legacy.consent_sha256;
 run.operator_confirmations=[legacy];assert.equal(confirmationFor(run,node),null);
 legacy.run_id='run-a';assert.equal(confirmationFor(run,node),legacy);
});

test('a later withdrawal supersedes the earlier ownership statement',()=>{
 const run=fixture(),node=run.graph.nodes[3];
 const confirmed={type:'operator_account_confirmation',subject_id:'s',account_url:node.url,
  consent_sha256:'consent-a',confirmed:true,decision:'confirmed'};
 run.operator_confirmations=[confirmed,{...confirmed,confirmed:false,decision:'withdrawn'}];
 assert.equal(confirmationFor(run,node),null);
 assert.equal(project(run).nodes.includes(node),false);
 run.operator_confirmations.push({...confirmed});
 assert.ok(confirmationFor(run,node));
});

test('selected rejected leads and their source path remain inspectable',()=>{
 const run=fixture(),selected=run.graph.nodes[4],view=project(run,'published',selected.url);
 assert.ok(view.nodes.includes(selected));
 assert.ok(view.nodes.some(n=>n.provided_seed));
 assert.equal(selected.namesake_status,'excluded');
});

test('graph search includes matching leads and source context without network activity',()=>{
 const run=fixture(),view=project(run,'published',null,'weak');
 assert.deepEqual(view.nodes.map(n=>n.handle),['seed','weak']);
 assert.equal(view.search,true);
});

test('small unverified identifier results remain visible without a published-link claim',()=>{
 const run=fixture();run.graph.nodes=run.graph.nodes.slice(3,4);run.graph.edges=[];
 const view=project(run);
 assert.equal(view.nodes.length,1);assert.equal(view.fallback,true);
});

test('search-provider proposals cannot masquerade as published identity links',()=>{
 const run=fixture();run.graph.edges.push({parent:run.graph.nodes[0].url,target:run.graph.nodes[3].url,
  mechanism:'crosslink',hard:true,observation_type:'search_provider_record'});
 assert.equal(project(run).nodes.some(n=>n.handle==='weak'),false);
});

test('discovery view includes unreviewed candidates while preserving rejected disconnections',()=>{
 const run=fixture(),weak=run.graph.nodes[3];
 assert.ok(project(run,'discovery').nodes.includes(weak));
 run.operator_confirmations=[{type:'operator_account_confirmation',subject_id:'s',account_url:weak.url,
  consent_sha256:'consent-a',decision:'rejected',confirmed:false}];
 assert.equal(project(run,'discovery').nodes.includes(weak),false);
 assert.ok(project(run,'all').nodes.includes(weak));
});

test('discovery view does not count a known account handle again as another account node',()=>{
 const run=fixture();
 run.graph.nodes[1].kind='public_profile';
 const duplicate={url:'handle:duplicate',kind:'handle_lead',handle:'alias',state:'ok'};
 run.graph.nodes.push(duplicate);
 assert.equal(project(run,'discovery').nodes.includes(duplicate),false);
 assert.ok(project(run,'all').nodes.includes(duplicate));
});

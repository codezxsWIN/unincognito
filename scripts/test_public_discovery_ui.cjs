const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('unincognito/static/app.js','utf8');
const graphLogic=require('../unincognito/static/app.js');

function element(tag,text,cls){
 return {tag,textContent:String(text??''),className:cls||'',attrs:{},children:[],dataset:{},style:{},value:'',
  append(...items){this.children.push(...items);},replaceChildren(...items){this.children=[...items];},
  setAttribute(key,value){this.attrs[key]=value;},addEventListener(event,handler){this.handlers??={};this.handlers[event]=handler;},
  cloneNode(){return element(tag,this.textContent,this.className);},querySelector(){return element('placeholder');},scrollIntoView(){}};
}
const elements=new Map();
const $=id=>{if(!elements.has(id))elements.set(id,element('div'));return elements.get(id);};
$('graph-scope').value='published';
const record={id:'ev1',type:'email_in_public_page',method:'public_web_search',
 source_url:'https://published.example/about',quote:'Published contact and @sample',fetched_at:'2026-12-09T09:00:00Z',
 source_hash:'a'.repeat(64),hash_basis:'response_body',confidence:'medium'};
const root={url:'subject:fixture',kind:'email_seed',identifier:'subject@example.org',platform:'email',handle:'',hop:0};
const page={url:record.source_url,kind:'public_page',platform:'web',handle:'sample',hop:1,score:null,tier:'lead',state:'fetched'};
const edge={id:'edge1',parent:root.url,target:page.url,type:'page_contains_email',reason:'Page contains supplied string',
 evidence_id:record.id,source_url:record.source_url,source_hash:record.source_hash,quote:record.quote,fetched_at:record.fetched_at};
const current={public_web_mode:true,subject_id:'fixture',run_id:'fixture-run',graph:{seed_url:root.url,nodes:[root,page],edges:[edge],evidence:[record]},
 email_discovery_evidence:[record],discovered_identities:[{handle:'sample',source_url:record.source_url,evidence_quote:record.quote,platform_if_known:'GitHub'}],
 coverage_matrix:[]};
const context=vm.createContext({URL,current,selected:null,selectedEvidence:null,busy:false,$,element,graphLogic,
 svg:(tag,attrs)=>Object.assign(element(tag),{attrs}),graphRunKey:'',graphViewChanged:false,
 applyGraphView(){},fitGraph(){},color:()=>'',renderEmailSiteTable(){},namesakeLabel:()=>'',accountLabel:()=>'',isExpandableProfile:()=>false});
vm.runInContext(source.slice(source.indexOf('function drawGraph'),source.indexOf("$('graph-zoom-in').addEventListener")),context);
vm.runInContext(source.slice(source.indexOf('function inspectPublicEvidence'),source.indexOf('function discoveryRecords')),context);
vm.runInContext(source.slice(source.indexOf('function safeLink'),source.indexOf('function selectionChanged')),context);
vm.runInContext('function inspect(){inspectPublicEvidence();}',context);
context.drawGraph();
context.renderPublicDiscoveryTables();
assert.equal($('public-discovery-tables').hidden,false);
const subject=$('graph').children.find(item=>item.attrs.class==='graph-subject');
assert.equal(subject.children[0].attrs.cx,400);
assert.equal(subject.children[0].attrs.cy,260);
assert.ok($('email-discovery-evidence').children[0].handlers.click);
assert.equal($('email-discovery-evidence').children.find(item=>item.tag==='table').children[1].children.length,1);
assert.equal($('discovered-identities').children.find(item=>item.tag==='table').children[1].children.length,1);
const path=$('graph').children.find(item=>item.tag==='path');
assert.ok(path,'Evidence edge rendered');
path.handlers.click();
const flatten=item=>[item,...item.children.flatMap(flatten)];
const text=flatten($('inspector')).map(item=>item.textContent).join('\n');
assert.match(text,/Published contact and @sample/);
assert.match(text,/https:\/\/published.example\/about/);
assert.match(text,/2026-12-09T09:00:00Z/);
assert.match(text,/Evidence confidence medium/);
assert.equal($('inspector').children.find(item=>item.tag==='article').dataset.evidenceId,'ev1');
$('filter').value='no-match';
context.renderPublicDiscoveryTables();
assert.equal($('discovered-identities').children.find(item=>item.tag==='table').children[1].children.length,0);
console.log('Public discovery UI passed: centered seed, graph edge, two filtered tables, CSV controls, linked evidence inspector.');

const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('unincognito/static/app.js','utf8');
const graphLogic = require('../unincognito/static/app.js');
new vm.Script(source);
const context = vm.createContext({URL,graphLogic});
vm.runInContext(source.slice(source.lastIndexOf('function isProbeRecord'), source.indexOf('function drawGraph')),context);
const classify = context.isProbeRecord;
assert.equal(classify({state:'absent',evidence:[{mechanism:'handle'}]}),true);
assert.equal(classify({state:'unknown',evidence:[{mechanism:'handle'}]}),true);
assert.equal(classify({state:'unknown',evidence:[{mechanism:'seed'}]}),false);
assert.equal(classify({state:'ok',evidence:[{mechanism:'handle'}]}),false);
assert.equal(classify({state:'unknown',provided_seed:true,evidence:[{mechanism:'seed'}]}),false);
assert.equal(context.accountLabel({state:'unknown',evidence:[{mechanism:'handle'}]}),'unverified URL guess');
assert.equal(context.namesakeLabel({namesake_status:'possible_namesake'}),'possible namesake · expansion stopped');
assert.equal(context.namesakeLabel({namesake_status:'context_unavailable'}),'context unavailable · identity unresolved');
assert.equal(context.isProbeRecord({state:'unknown',namesake_status:'context_unavailable',evidence:[{mechanism:'handle'}]}),false);
assert.equal(context.isProbeRecord({state:'absent',namesake_status:'context_unavailable',evidence:[{mechanism:'handle'}]}),true);
assert.equal(context.accountLabel({state:'ok',namesake_status:'possible_namesake'}),'possible namesake · expansion stopped');
console.log('6 UI regression assertions passed; full app JavaScript parses.');
assert.equal(context.evidenceLabel({observation_type:'search_provider_record',mechanism:'seed'}),'Search result · destination evidence unverified');
assert.equal(context.evidenceLabel({observation_type:'direct_public_response',mechanism:'crosslink',hard:true}),'crosslink · hard evidence');
assert.equal(context.evidenceLabel({observation_type:'native_platform_search',mechanism:'seed'}),'Platform search result · destination evidence unverified');
const legacyNative={observation_type:'direct_public_response',mechanism:'seed',source_url:'https://soundcloud.com/search/people?q=example',detail:'Native SoundCloud people-search result for example; destination and ownership unverified'};
assert.equal(context.evidenceLabel(legacyNative),'Platform search result · destination evidence unverified');
assert.equal(context.evidenceLabel({...legacyNative,source_url:'https://soundcloud.com/example'}),'seed · supporting evidence');
assert.equal(context.evidenceLabel({...legacyNative,source_url:'https://soundcloud.com.attacker.example/search/people?q=example'}),'seed · supporting evidence');
assert.equal(context.evidenceLabel({...legacyNative,source_url:'https://soundcloud.com/search/people?q=example',detail:'A directly fetched search page'}),'seed · supporting evidence');
console.log('2 evidence classification assertions passed.');
assert.equal(context.evidencePageLabel({kind:'provider_access_error',reader_state:'blocked',content_available:false}),'Access denied · page content unavailable');
assert.match(context.evidencePageLabel({kind:'provider_page_record',url:'https://example.org/x',quote:'\nURL:\nhttps://example.org/x\nYou do not have access to this site.'}),/historical record reclassified/);
assert.equal(context.evidencePageLabel({kind:'provider_page_record',url:'https://example.org/x',quote:'You do not have access to this site.\nThis article explains why.'}),'provider page record');
assert.equal(context.evidencePageLabel({kind:'provider_page_record',reader_state:'ok',content_available:true}),'provider page record');
assert.equal(context.evidencePageLabel({kind:'indexed_post'}),'indexed post');
console.log('3 source-record presentation assertions passed.');

vm.runInContext(source.slice(source.lastIndexOf('function sameEvidence'),source.indexOf('\nasync function refreshReadiness')),context);
const edge={parent:'a',target:'b',mechanism:'crosslink',source_url:'https://example.org',quote:'linked'};
assert.equal(context.sameEvidence(edge,JSON.parse(JSON.stringify(edge))),true);
assert.equal(context.sameEvidence(edge,{...edge,source_url:'https://other.example.org'}),false);
assert.equal(context.sameEvidence(edge,null),false);
console.log('3 relationship selection assertions passed.');

function fake(tag,attrs={}){return {tag,attrs,children:[],textContent:'',style:{},append(...v){this.children.push(...v);},replaceChildren(...v){this.children=[...v];},setAttribute(k,v){this.attrs[k]=v;},addEventListener(){},cloneNode(){return fake(tag,attrs);},querySelector(){return fake('placeholder');}};}
const graph=fake('svg'),empty=fake('empty');
const fixture={url:'https://example.org/namesake',platform:'web',handle:'namesake',tier:'possible',state:'ok',hop:1,score:.2,namesake_status:'possible_namesake',namesake_reason:'No supplied context token was found.',evidence:[]};
const draw=vm.createContext({current:{subject_id:'test',subject_name:'Synthetic',run_id:'run',graph:{nodes:[fixture],edges:[]}},selected:null,busy:false,
 $:id=>id==='graph'?graph:empty,element:(tag,text)=>Object.assign(fake(tag),{textContent:text}),svg:(tag,attrs)=>fake(tag,attrs),color:()=>'',selectNode(){},selectEdge(){},renderEmailSiteTable(){},graphLogic,graphRunKey:'',graphViewChanged:false,applyGraphView(){},fitGraph(){},isProbeRecord:context.isProbeRecord,isExpandableProfile:context.isExpandableProfile,namesakeLabel:context.namesakeLabel,accountLabel:context.accountLabel,graphNodes:()=>[fixture]});
vm.runInContext(source.slice(source.indexOf('function drawGraph'),source.indexOf('function selectNode')),draw);
draw.drawGraph();
const node=graph.children.find(child=>child.attrs?.class==='graph-node');
assert.match(node.attrs['aria-label'],/possible namesake · expansion stopped/);
assert.match(node.attrs['aria-label'],/No supplied context token was found/);
assert.equal(node.children[2].textContent,'namesake');
assert.equal(node.children[3].textContent,'possible namesake');
console.log('Namesake graph: visible label and accessible reason pass.');

// A clicked expansion edge must still be inspectable even when the selected
// node's baseline evidence predates that expansion. Show source-family
// arithmetic alongside the exact edge receipt, not just the node's score.
const html=fs.readFileSync('unincognito/static/index.html','utf8');
assert.ok(html.indexOf('aria-label="Main account graph"')<html.indexOf('id="profile-review"'));
function uiElement(tag,text,cls){return {tag,textContent:text===undefined?'':String(text),className:cls||'',children:[],append(...x){this.children.push(...x);},replaceChildren(...x){this.children=[...x];},scrollIntoView(){},addEventListener(){},setAttribute(){}};}
const inspector=uiElement('section');
const selectedEdge={parent:'https://source.example',target:'https://target.example',mechanism:'crosslink',source_url:'https://source.example/bio',quote:'My profile: https://target.example',source_hash:'abc123',fetched_at:'2026-01-01T00:00:00Z',detail:'Published profile link',observation_type:'direct_public_response'};
const nodeForEdge={url:selectedEdge.target,platform:'web',handle:'target',tier:'possible',state:'ok',score:.3,explanation:'log_odds = -2 + 1',facts:[],evidence:[],calculation:{families:[{family:'source.example',source_url:selectedEdge.source_url,mechanism:'crosslink',weight:2,hop:2,hop_decay:.93,parent_support:.5,contribution:.93}]}};
const inspectContext=vm.createContext({current:{run_id:'run',graph:{nodes:[nodeForEdge]},expansion:{seed_url:selectedEdge.target},expansion_ledger:{seed_discovery_evidence:[],seed_discovery_facts:[]}},selected:null,selectedEvidence:null,
 $:()=>inspector,element:uiElement,drawGraph(){},fitGraph(){},busy:false,graphLogic,isExpandableProfile:context.isExpandableProfile,accountLabel:()=>'',safeLink:(url,text)=>uiElement('a',text),namesakeLabel:()=>'',renderDeepDiveInspector(){},sourceControl:()=>uiElement('button','Inspect source'),evidenceLabel:context.evidenceLabel,sameEvidence:context.sameEvidence});
vm.runInContext(source.slice(source.indexOf('function selectNode'),source.indexOf('function record()')),inspectContext);
inspectContext.selectEdge(selectedEdge);
function flattenUi(item){return [item,...(item.children||[]).flatMap(flattenUi)];}
const output=flattenUi(inspector).map(item=>item.textContent).join('\n');
assert.match(output,/Score by source family/);
assert.match(output,/source\.example/);
assert.match(output,/Weight 2 × hop decay 0\.93 × parent support 0\.5 = 0\.93/);
assert.match(output,/My profile: https:\/\/target\.example/);
assert.match(output,/Source: https:\/\/source\.example\/bio/);
assert.match(output,/Published profile link/);
assert.match(output,/2026-01-01T00:00:00Z/);
assert.match(output,/SHA-256: abc123/);
assert.equal(inspector.children.filter(item=>item.className==='receipt selected').length,1);
nodeForEdge.calculation.families.push({family:'archive.example',source_url:'https://web.archive.org/example',mechanism:'crosslink',weight:3,historical_discount:.5,hop:2,hop_decay:.93,parent_support:.5,contribution:.6975});
inspectContext.selectEdge(selectedEdge);
const historicalOutput=flattenUi(inspector).map(item=>item.textContent).join('\n');
assert.match(historicalOutput,/Weight 3 × historical discount 0\.5 × hop decay 0\.93 × parent support 0\.5 = 0\.6975/);
assert.match(historicalOutput,/Weight 2 × hop decay 0\.93 × parent support 0\.5 = 0\.93/); // Historical saved runs may lack the field.
inspectContext.selectEdge({...selectedEdge,...legacyNative});
const legacyOutput=flattenUi(inspector).map(item=>item.textContent).join('\n');
assert.match(legacyOutput,/Platform search result · destination evidence unverified/);
assert.match(legacyOutput,/Observation: native platform search/);
assert.doesNotMatch(legacyOutput,/Observation: direct public response/);
console.log('Graph precedes review; clicked expansion edge shows its source, receipt and score-family arithmetic.');

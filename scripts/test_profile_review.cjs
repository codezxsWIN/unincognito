const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('unincognito/static/app.js','utf8');
const context=vm.createContext({URL});
vm.runInContext(source.slice(source.indexOf('function namesakeLabel'),source.indexOf('function accountLabel')),context);
vm.runInContext(source.slice(source.indexOf('function isExpandableProfile'),source.indexOf('function evidenceLabel')),context);
vm.runInContext(source.slice(source.indexOf('function occupationReviewNote'),source.indexOf('function renderProfileReview')),context);
assert.match(context.occupationReviewNote({evidence:[{quote:'Dr Alex Common, consultant physician'}]},{occupation:'Student'}),/role mismatch/);
assert.equal(context.occupationReviewNote({evidence:[{quote:'Alex Common, Student at Example College'}]},{occupation:'Student'}),'');
const doctorLead=Object.freeze({url:'https://example.org/doctor/dr-alex-common',evidence:[{quote:'Dr. Alex Common'}]});
assert.match(context.occupationReviewNote(doctorLead,{occupation:'Student'}),/role mismatch/);
assert.match(context.occupationReviewNote({fetch_url:'https://example.org/%70hysician_alex-common',evidence:[]},{occupation:'Student'}),/role mismatch/);
assert.equal(context.occupationReviewNote(doctorLead,{occupation:'Physician'}),'');
assert.equal(context.occupationReviewNote({url:'https://example.org/doctoral-students/alex-common',evidence:[]},{occupation:'Student'}),'');
assert.equal(context.occupationReviewNote({url:'malformed URL',evidence:[]},{occupation:'Student'}),'');
assert.equal(context.occupationReviewNote({url:'https://example.org/%zz',evidence:[]},{occupation:'Student'}),'');
assert.equal(context.occupationReviewNote({url:'https://example.org/alex?redirect=/doctor/',evidence:[]},{occupation:'Student'}),'');
// A late, sourced crosslink must be visible at the decision point even when
// earlier search-result records precede it in the stored evidence array.
const evidence=[
 {mechanism:'seed',observation_type:'search_provider_record',quote:'Search result A',source_url:'https://search.example/a',detail:'Search lead'},
 {mechanism:'seed',observation_type:'search_provider_record',quote:'Search result B',source_url:'https://search.example/b',detail:'Search lead'},
 {mechanism:'crosslink',observation_type:'provider_rendered_page',quote:'My Medium: https://lnkd.in/example\nhttps://medium.com/@synthetic',source_url:'https://linkedin.com/posts/synthetic',detail:'Provider rendering; not an HTTP redirect; ownership unproven'}
];
const unchanged=JSON.stringify(evidence);
const sorted=context.reviewEvidenceOrder({evidence});
assert.equal(sorted[0].mechanism,'crosslink');
assert.equal(sorted[1].quote,'Search result A');
assert.equal(sorted[2].quote,'Search result B');
assert.equal(JSON.stringify(evidence),unchanged);
assert.equal(context.reviewEvidenceOrder({}).length,0);
const ranked=[
 {quote:'deep family A low',hop:2,group:'family-a',score:1},
 {quote:'deep family A high',hop:2,group:'family-a',score:5},
 {quote:'deep family B',hop:2,group:'family-b',score:3},
 {quote:'shallow high score',hop:1,group:'family-c',score:100}
];
assert.deepEqual(Array.from(context.reviewEvidenceOrder({evidence:ranked}),e=>e.quote),
 ['deep family A high','deep family B','deep family A low','shallow high score']);

function fakeElement(tag,text,cls){
 return {tag,textContent:text===undefined?'':String(text),className:cls||'',children:[],checked:false,
  append(...items){this.children.push(...items);},replaceChildren(...items){this.children=[...items];},
   setAttribute(key,value){this[key]=value;},addEventListener(){}};
}
const reviewElements=new Map();
const reviewLookup=id=>{if(!reviewElements.has(id))reviewElements.set(id,fakeElement('div'));return reviewElements.get(id);};
const reviewContext=vm.createContext({URL,$:reviewLookup,element:fakeElement,busy:false,
 current:{state:'awaiting-review',subject_name:'Synthetic Adult',subject_context:{occupation:'Student'},
  graph:{nodes:[{url:'https://medium.com/@synthetic',platform:'medium',handle:'synthetic',operator_decision:'needs_review',namesake_status:'possible_namesake',namesake_reason:'No subject context token found.',evidence:[...evidence,...Array.from({length:4},(_,i)=>({mechanism:'seed',quote:'Extra '+i,source_url:'https://search.example/'+i}))]},
   {url:'https://example.org/unavailable',platform:'web',handle:'unavailable',operator_decision:'needs_review',namesake_status:'context_unavailable',namesake_reason:'Profile content was inaccessible.',evidence:[]}]}},
 safeLink:(url,text)=>fakeElement('a',text),
 sourceControl:e=>fakeElement('button','source '+e.source_url),
 namesakeLabel:context.namesakeLabel,
 evidenceLabel:e=>e.observation_type==='search_provider_record'?'Search result · destination evidence unverified':e.mechanism+' · supporting evidence'});
vm.runInContext(source.slice(source.indexOf('function occupationReviewNote'),source.indexOf('async function approveProfiles')),reviewContext);
reviewContext.renderProfileReview();
const card=reviewLookup('review-candidates').children[0];
function flatten(item){return [item,...(item.children||[]).flatMap(flatten)];}
const shown=flatten(card),texts=shown.map(item=>item.textContent).join('\n');
const details=card.children.find(item=>item.tag==='details');
const primary=details.children.filter(item=>item.className==='review-evidence');
assert.match(flatten(primary[0]).map(item=>item.textContent).join('\n'),/My Medium: https:\/\/lnkd\.in\/example/);
assert.equal(primary.length,7);
assert.equal(details.children[0].textContent,'Review all 7 evidence records');
assert.match(texts,/My Medium: https:\/\/lnkd\.in\/example/);
assert.match(texts,/source https:\/\/linkedin\.com\/posts\/synthetic/);
assert.match(texts,/not an HTTP redirect; ownership unproven/);
assert.match(texts,/possible namesake · expansion stopped/);assert.match(texts,/No subject context token found/);
const unavailableTexts=flatten(reviewLookup('review-candidates').children[1]).map(item=>item.textContent).join('\n');
assert.match(unavailableTexts,/context unavailable · identity unresolved/);assert.match(unavailableTexts,/Profile content was inaccessible/);
assert.match(texts,/Search result A/);assert.match(texts,/Search result B/);
for(let i=0;i<4;i++)assert.match(texts,new RegExp('Extra '+i));
assert.equal(shown.find(item=>item.tag==='input').checked,false);
console.log('Review card: linked evidence, its source and limitations appear ahead of search leads without selecting a profile.');
const elements=new Map();const calls=[];
const $=id=>{if(!elements.has(id))elements.set(id,{value:'',textContent:''});return elements.get(id);};
const original={state:'complete',subject_id:'old',graph:{nodes:[],edges:[]}};
const preflight=vm.createContext({$,current:original,subjects:[{id:'student',context:{college:'Example College'},seed_profiles:[]}],busy:false,setBusy(){throw Error('preflight must run first');},api(){calls.push('network');}});
vm.runInContext(source.slice(source.indexOf('async function startInvestigation'),source.indexOf("$('restart-scan').addEventListener")),preflight);
(async()=>{
 await assert.rejects(vm.runInContext("startInvestigation('student','live')",preflight),/role/);assert.equal(calls.length,0);assert.equal(preflight.current,original);
 const controls=new Map(),handlers=new Map(),requests=[];
 const field=id=>{if(!controls.has(id))controls.set(id,{value:'',checked:false,textContent:'',addEventListener:(event,handler)=>handlers.set(id+':'+event,handler)});return controls.get(id);};
 field('search-name').value='Synthetic Adult';field('search-occupation').value='Student';field('search-city').value='Example City';field('search-consent').checked=true;
 const intake=vm.createContext({URL,$:field,busy:false,setBusy(){},refreshSubjects:async()=>{},startInvestigation:async()=>{},api:async(path,options)=>{requests.push({path,body:JSON.parse(options.body)});return {id:'synthetic'};}});
 vm.runInContext(source.slice(source.indexOf("$('name-search-form').addEventListener"),source.indexOf("$('history').addEventListener")),intake);
 await handlers.get('name-search-form:submit')({preventDefault(){}});
 assert.equal(requests[0].path,'/api/enroll');assert.equal(requests[0].body.adult,true);assert.equal(requests[0].body.consent_confirmed,true);assert.equal(requests[0].body.self_owned,false);
 field('search-consent').checked=false;await handlers.get('name-search-form:submit')({preventDefault(){}});assert.equal(requests.length,1);
 const diveRequests=[];
 const dive=vm.createContext({$:field,busy:false,isExpandableProfile:context.isExpandableProfile,current:{run_id:'prior',subject_id:'synthetic',mode:'live',subject_context:{occupation:'Student'},graph:{nodes:[{url:'https://example.org/profile',operator_decision:''}]}},
  selected:null,subjects:[{id:'synthetic',operator_is_subject:false,context:{occupation:'Student'}}],setBusy(){},render(){},watchInvestigation:async()=>{},
  api:async(path,options)=>{diveRequests.push({path,body:JSON.parse(options.body)});return {run_id:'next'};}});
 vm.runInContext(source.slice(source.indexOf('async function startDeepDive'),source.indexOf('async function replayExpansion')),dive);
 await dive.startDeepDive('https://example.org/profile');
 assert.equal(diveRequests.length,1);assert.equal(diveRequests[0].body.node_url,'https://example.org/profile');assert.equal(diveRequests[0].body.confirm_own_profile,true);
 console.log('Profile review: role preflight, consent-gated intake and explicit no-ownership claim pass.');
})().catch(error=>{console.error(error);process.exitCode=1;});

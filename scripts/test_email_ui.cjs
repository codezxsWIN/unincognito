const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('unincognito/static/app.js','utf8');
const elements=new Map(),handlers=new Map(),calls=[];
const $=id=>{if(!elements.has(id))elements.set(id,{value:'',checked:false,hidden:false,disabled:false,textContent:'',firstChild:{value:''},replaceChildren(child){this.firstChild=child||{value:''};},append(){},addEventListener(event,handler){handlers.set(id+':'+event,handler);}});return elements.get(id);};
let release;
const subjects=[{id:'self',name:'Own identity',operator_is_subject:true},{id:'synthetic',operator_is_subject:true,synthetic:true},{id:'revoked',operator_is_subject:true,revoked_at:'now'},{id:'third-party',operator_is_subject:false}];
const context=vm.createContext({$,subjects,activeSubjectId:'',emailAuditTimer:null,emailAudit:null,clearTimeout(){},renderEmailAudit(){},refreshEmailAudits(){},updateEmailAuditStart(){},emailSubjectKey:'',emailChallenge:null,emailBusy:false,URLSearchParams,Date,element(){return {};},
 api:async(path,options)=>{calls.push(path);if(path==='/api/email/readiness')return {message:'SMTP not configured'};if(path.startsWith('/api/email/verified'))return [];return new Promise(resolve=>{release=resolve;});}});
vm.runInContext(source.slice(source.indexOf('async function refreshEmailReadiness'),source.indexOf("$('email-address').addEventListener")),context);
const submit=handlers.get('email-code-form:submit');
(async()=>{
 for(const id of ['synthetic','revoked','third-party']){
  context.activeSubjectId=id;context.updateEmailSubject(subjects.find(s=>s.id===id));
  assert.equal($('email-send-code').disabled,true);
  await submit({preventDefault(){}});
 }
 assert.equal(calls.filter(p=>p==='/api/email/request-code').length,0);
 context.activeSubjectId='self';context.updateEmailSubject(subjects[0]);
 $('email-own-confirm').checked=false;await submit({preventDefault(){}});
 assert.equal(calls.filter(p=>p==='/api/email/request-code').length,0);
 $('email-own-confirm').checked=true;$('email-address').value='owner@example.org';
 const pending=submit({preventDefault(){}});
 assert.equal($('email-send-code').disabled,true);
 // A response for the old identity must not reveal a challenge in the new one.
 context.activeSubjectId='synthetic';context.updateEmailSubject(subjects[1]);
 release({challenge_id:'synthetic-test',message:'Submitted'});await pending;
 assert.equal($('email-send-code').disabled,true);
 assert.equal($('email-verify-form').hidden,true);
 assert.equal(context.emailChallenge,null);
 console.log('Email UI: ineligible identities, missing ownership confirmation and selection-change response race pass.');
})().catch(error=>{console.error(error);process.exitCode=1;});

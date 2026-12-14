'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../unincognito/static/app.js'),'utf8');

// Exercise the browser functions with a small DOM; no browser startup or network.
class Element {
 constructor(tag){this.tag=tag;this.children=[];this.listeners={};this.textContent='';}
 append(...children){for(const child of children){assert.ok(child instanceof Element);child.parentNode=this;this.children.push(child);}}
 replaceChildren(...children){this.children=[];this.append(...children);}
 insertBefore(child,before){child.parentNode=this;this.children.splice(this.children.indexOf(before),0,child);}
 querySelector(tag){return this.descendants().find(e=>e.tag===tag)||null;}
 descendants(){return this.children.flatMap(e=>[e,...e.descendants()]);}
 addEventListener(event,handler){this.listeners[event]=handler;}
}

function render(rows){
 const root=new Element('main'),coverage=new Element('section');coverage.id='coverage-overview';root.append(coverage);
 const requests=[];
 const context=vm.createContext({URL,current:{run_id:'run-1',email_registration_table:rows},
  document:{createElement:tag=>new Element(tag)},
  $:id=>root.descendants().find(e=>e.id===id),
  api:async path=>{requests.push(path);return {body:'Saved source bytes',byte_count:18,body_hash:'a'.repeat(64),interpretation:'Source evidence'};}});
 const functions=[...source.matchAll(/^function (?:element|safeLink)\([^\n]+/gm)].map(m=>m[0]);
 functions.push(source.slice(source.indexOf('function renderEmailSiteTable()'),source.indexOf('\nfunction drawGraph()')));
 functions.push(source.slice(source.indexOf('function sourceControl(e)'),source.indexOf('// Set the empty state')));
 vm.runInContext(functions.join('\n')+'\nrenderEmailSiteTable();',context);
 return {root,requests};
}

test('email site evidence renders and opens its saved response by hash',async()=>{
 const hash='a'.repeat(64),{root,requests}=render([{site:'github.com',platform:'GitHub',registration_status:'unknown',
  confidence_tier:'medium',evidence:[{quote:'Exact email in public commit metadata',source_url:'https://api.github.com/search/commits',source_hash:hash}]}]);
 const elements=root.descendants();
 for(const text of ['Current registration','Evidence confidence','GitHub','unknown','medium','Exact email in public commit metadata']){
  assert.ok(elements.some(e=>e.textContent===text),text);
 }
 const inspect=elements.find(e=>e.tag==='button'&&e.textContent==='Inspect saved response');
 assert.ok(inspect);assert.equal(inspect.disabled,false);
 await inspect.listeners.click();
 assert.deepEqual(requests,['/api/runs/run-1/receipts/'+hash]);
 assert.ok(root.descendants().some(e=>e.tag==='pre'&&e.textContent==='Saved source bytes'));
});

test('sites without evidence display channel outcomes without a registration claim',()=>{
 const {root}=render([{site:'example.org',registration_status:'unknown',confidence_tier:'minimal',evidence:[],
  channels:{hibp:'verification_required',reset:'not_implemented'}}]);
 assert.ok(root.descendants().some(e=>e.textContent==='hibp: verification_required · reset: not_implemented'));
 assert.equal(root.descendants().filter(e=>e.tag==='button').length,0);
});

test('redacted request URLs remain inspectable without becoming invalid live links',()=>{
 const url='https://api.github.com/search/commits?q=author-email%3Aemail-sha256%3A'+'a'.repeat(64);
 const {root}=render([{site:'github.com',registration_status:'unknown',confidence_tier:'medium',
  evidence:[{quote:'Public commit evidence',source_url:url,source_hash:'b'.repeat(64)}]}]);
 assert.equal(root.descendants().filter(e=>e.tag==='a').length,0);
 assert.ok(root.descendants().some(e=>e.textContent==='Request URL (email redacted): '+url));
 assert.ok(root.descendants().some(e=>e.textContent==='Inspect saved response'));
});

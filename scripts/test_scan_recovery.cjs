const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('unincognito/static/app.js','utf8');
const recovery=source.slice(source.indexOf('let activeRunId='),source.indexOf("$('restart-scan').addEventListener"));
function setup(responses){
 const elements=new Map(),timers=[],calls=[],state={busy:false};
 const $=id=>{if(!elements.has(id))elements.set(id,{hidden:true,value:'',textContent:''});return elements.get(id);};
 const context=vm.createContext({$,activeSubjectId:'',current:{state:'loading',subject_id:'self',graph:{nodes:[{url:'https://example.org'}],edges:[]}},selected:null,subjects:[],selectionChanged(){},render(){},setBusy(v){state.busy=v;},history:async()=>{},refreshReadiness:async()=>{},clearTimeout(){},setTimeout(fn,delay){timers.push({fn,delay});return timers.length;},api:async(path)=>{calls.push(path);const result=responses.shift();if(result instanceof Error)throw result;return result;}});
 vm.runInContext(recovery,context);
 return {context,elements,timers,calls,state,$};
}
const done={state:'insufficient-evidence',subject_id:'self',graph:{nodes:[],edges:[]}};
(async()=>{
 let t=setup([Error('temporary disconnect'),done]);
 const original=t.context.current;
 await vm.runInContext("watchInvestigation('existing')",t.context);
 assert.equal(t.state.busy,true);assert.equal(t.context.current,original);
 assert.equal(t.timers[0].delay,1000);await t.timers.shift().fn();
 assert.equal(t.state.busy,false);assert.equal(t.context.current,done);
 assert.deepEqual(t.calls,['/api/runs/existing','/api/runs/existing']);

 t=setup(Array.from({length:4},()=>Error('offline')));
 await vm.runInContext("watchInvestigation('existing')",t.context);
 for(let i=0;i<3;i++)await t.timers.shift().fn();
 assert.equal(t.state.busy,true);assert.equal(t.$('reconnect-scan').hidden,false);
 assert.equal(t.timers.length,0);assert.equal(t.context.current.graph.nodes.length,1);
 t.context.api=async()=>done;
 await vm.runInContext('watchInvestigation(activeRunId)',t.context);
 assert.equal(t.state.busy,false);assert.equal(t.$('reconnect-scan').hidden,true);

 t=setup([Object.assign(Error('gone'),{status:404})]);
 await vm.runInContext("watchInvestigation('missing')",t.context);
 assert.equal(t.state.busy,false);assert.equal(t.context.current.state,'partial');
 assert.equal(t.context.current.graph.nodes.length,1);assert.equal(t.timers.length,0);

 t=setup([{run_id:'existing',result:{state:'loading',subject_id:'self',mode:'live',graph:{nodes:[],edges:[]}}},done]);
 await vm.runInContext('restoreActiveInvestigation()',t.context);
 assert.deepEqual(t.calls,['/api/active-scan','/api/runs/existing']);
 assert.equal(t.context.activeSubjectId,'self');assert.equal(t.state.busy,false);
 t=setup([{},[{run_id:'old',subject_id:'self',state:'interrupted',mode:'live',graph:{nodes:[],edges:[]}}]]);
 await vm.runInContext('restoreActiveInvestigation()',t.context);
 assert.deepEqual(t.calls,['/api/active-scan','/api/interrupted-scans']);
 assert.equal(t.context.current.state,'interrupted');assert.equal(t.context.current.run_id,'old');
 t=setup([Error('start refused')]);
 const retained=t.context.current;
 await assert.rejects(vm.runInContext("startInvestigation('other','offline')",t.context),/start refused/);
 assert.equal(t.context.current,retained);assert.equal(t.state.busy,false);
 assert.equal(t.context.activeSubjectId,'self');
 console.log('6 scan recovery scenarios passed: transient failure, bounded retries/manual reconnect, missing job, page reload attachment, interrupted-run restore and refused-start evidence retention.');
})().catch(error=>{console.error(error);process.exitCode=1;});

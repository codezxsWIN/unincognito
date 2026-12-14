'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),net=require('node:net'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function main(){
 const folder=path.resolve('test-results/account-review');fs.mkdirSync(folder,{recursive:true});
 const root=fs.mkdtempSync(path.join(folder,'workspace-')),socket=net.createServer();
 await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
 const log=fs.openSync(path.join(root,'server.log'),'w');
 const launch=reuse=>spawn(process.env.PYTHON||'python',reuse?
  ['-m','unincognito','--data',path.join(root,'db'),'serve','--cache',path.join(root,'cache'),'--port',String(port)]:
  ['tests/serve_account_review_ui.py',root,String(port)],
  {stdio:['ignore',log,log],windowsHide:true,env:{...process.env,PYTHONPATH:path.resolve('.'),PYTHONIOENCODING:'utf-8'}});
 let server=launch(false);
 let browser,page;const errors=[],actions=[];
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1050}});page=await context.newPage();
  page.on('pageerror',error=>errors.push(error.message));page.setDefaultTimeout(15000);
  page.on('response',async response=>{if(response.url().includes('/api/account-confirmation'))actions.push({status:response.status(),body:await response.text()});});
  const base='http://127.0.0.1:'+port;
  let ready=false;for(let i=0;i<70;i++){
   if(server.exitCode!==null)throw Error(fs.readFileSync(path.join(root,'server.log'),'utf8'));
   try{if((await context.request.get(base+'/api/session',{timeout:1000})).ok()){ready=true;break;}}catch{}
   await delay(200);
  }assert.ok(ready,'Isolated local server starts');
  await page.goto(base);await page.locator('#history option[value=original]').waitFor({state:'attached'});
  await page.locator('#history').selectOption('original');
  assert.equal(await page.locator('#account-review-filter').inputValue(),'pending','Review starts with qualified pending accounts');
  await page.locator('#graph .graph-subject').click();
  assert.equal(await page.locator('#inspector .expand-public-content').isEnabled(),true,'Pointer click on center opens seed expansion');
  const approved=page.locator('.account-review-row[data-account-url="https://github.com/approved-alias"]');
  const rejected=page.locator('.account-review-row[data-account-url="https://github.com/wrong-person"]');
  const oldSession=await context.request.get(base+'/api/session').then(response=>response.json());
  server.kill();await new Promise(resolve=>server.once('exit',resolve));server=launch(true);
  let renewed=null;
  for(let i=0;i<70;i++){
   if(server.exitCode!==null)throw Error(fs.readFileSync(path.join(root,'server.log'),'utf8'));
   try{const response=await context.request.get(base+'/api/session',{timeout:1000});if(response.ok()){renewed=await response.json();break;}}catch{}
   await delay(200);
  }
  assert.ok(renewed&&renewed.token!==oldSession.token,'Real server restart rotated the local session while the page stayed open');
  await approved.getByRole('button',{name:/✓ Correct account/}).click();
  await page.locator('#inspector .review-confirmed[aria-pressed=true]').waitFor();
  assert.match(await page.locator('#inspector .review-status').innerText(),/Approved by operator/,'Pending-filter approval remains visible in the inspector');
  await rejected.getByRole('button',{name:/✕ Wrong account/}).click();
  await page.locator('#inspector .review-rejected[aria-pressed=true]').waitFor();
  assert.equal(await page.locator('#inspector').getByRole('button',{name:/Undo account/}).isEnabled(),true,'Wrong stays undoable even after its pending card disappears');
  assert.equal(await page.locator('#graph .graph-subject').count(),1,'Center is retained');
  assert.equal(await page.locator('#graph .graph-node').filter({hasText:'wrong-person'}).count(),0,'Rejected account is disconnected');
  await page.reload();await page.locator('#history option[value=original]').waitFor({state:'attached'});await page.locator('#history').selectOption('original');
  await page.locator('#account-review-filter').selectOption('all');
  await rejected.locator('.review-rejected[aria-pressed=true]').waitFor();
  await rejected.getByRole('button',{name:/Undo account/}).click();await rejected.locator('.review-rejected[aria-pressed=false]').waitFor();
  await rejected.getByRole('button',{name:/✕ Wrong account/}).click();await rejected.locator('.review-rejected[aria-pressed=true]').waitFor();
  await page.locator('#graph-scope').selectOption('approved');
  assert.equal(await page.locator('#graph .graph-node').count(),1,'Approved-only filter hides other leads');
  await approved.locator('button.text-button').click();
  const expand=page.locator('#inspector').getByRole('button',{name:'Expand public content'});
  assert.equal(await expand.isEnabled(),true);
  const start=page.waitForResponse(response=>response.url()===base+'/api/scans'&&response.request().method()==='POST');
  await expand.click();const response=await start;assert.equal(response.status(),202);
  const job=await response.json();
  await page.waitForFunction(()=>['complete','partial','pending','error'].includes(document.getElementById('state').textContent.toLowerCase()),null,{timeout:25000});
  assert.notEqual((await page.locator('#state').textContent()).toLowerCase(),'error');
  await page.locator('#public-contacts').waitFor();
  assert.ok((await page.locator('#public-contacts').textContent()).includes('public@example.org'));
  assert.ok((await page.locator('#public-contacts').textContent()).includes('+1 202 555 0147'));
  const token=await context.request.get(base+'/api/session').then(response=>response.json());
  const saved=await context.request.get(base+'/api/runs/'+job.run_id,{headers:{'X-Session-Token':token.token}}).then(response=>response.json());
  assert.equal(saved.operator_confirmations.filter(row=>row.decision==='confirmed').length,1,'Auth recovery did not duplicate the approval');
  assert.equal(saved.expansion.seed_url,'https://github.com/approved-alias');
  assert.ok(saved.public_contacts.every(row=>row.quote&&row.source_hash));
  assert.ok(saved.discovered_identities.some(row=>row.handle==='another-alias'),'Published profile links enter the identities export');
  assert.equal(saved.events.some(row=>row.url.includes('/original-seed')),false,'Expansion does not restart the original seed');
  await page.screenshot({path:path.join(folder,'desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.locator('#account-review-directory').evaluate(node=>node.getBoundingClientRect().width<=window.innerWidth));
  await page.screenshot({path:path.join(folder,'mobile.png'),fullPage:true});
  assert.deepEqual(errors,[],'No browser JavaScript exceptions');
  assert.ok(actions.some(action=>action.status===403),'Stale session was actually rejected before recovery');
  console.log('PASS: real server restart with stale open page, HTTP approve/reject/undo/reload, centered graph, approved-only filter, asynchronous selected-account expansion, public contacts, desktop/mobile; external network disabled (offline receipts).');
 }catch(error){if(page){await page.screenshot({path:path.join(folder,'failure.png'),fullPage:true});console.error(JSON.stringify({errors,actions,message:await page.locator('#message').textContent()},null,2));}throw error;
 }finally{if(browser)await browser.close();server.kill();await new Promise(resolve=>{if(server.exitCode!==null)resolve();else server.once('exit',resolve);});fs.closeSync(log);}
}
main().catch(error=>{console.error(error);process.exitCode=1;});

'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),net=require('node:net'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function freePort(){const server=net.createServer();await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const port=server.address().port;await new Promise(resolve=>server.close(resolve));return port;}
async function main(){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'unincognito-ui-')),port=await freePort(),origin='https://localhost:'+port;
 const artifacts=path.resolve(process.env.UI_ARTIFACTS||'artifacts/saas/phase9/ui');fs.mkdirSync(artifacts,{recursive:true});
 const output=fs.openSync(path.join(root,'server.log'),'w');
 const server=spawn(process.env.PYTHON||'python',['tests/serve_saas_ui.py','--root',root,'--port',String(port)],
  {stdio:['ignore',output,output],windowsHide:true,env:{...process.env,APP_ENV:'test',BILLING_DISABLED:'true',PYTHONIOENCODING:'utf-8'}});
 let browser,context,page;const errors=[],http=[];
 try{
  browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome',headless:true});
  context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1440,height:1050},acceptDownloads:true});
  page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));page.setDefaultTimeout(15000);
  page.on('response',response=>http.push({path:new URL(response.url()).pathname,status:response.status(),method:response.request().method(),origin:response.request().headers().origin||null}));
  let ready=false;
  for(let i=0;i<80;i++){
   if(server.exitCode!==null)throw Error('Synthetic UI server exited: '+fs.readFileSync(path.join(root,'server.log'),'utf8'));
   try{const response=await context.request.get(origin+'/health',{timeout:1000});if(response.ok()){ready=true;break;}}catch{}
   await delay(250);
  }
  assert.ok(ready,'Synthetic UI server became healthy');
  await page.goto(origin+'/signup');await page.locator('[name=name]').fill('Synthetic UI workspace');await page.locator('[name=email]').fill('ui-operator@example.org');
  await page.locator('[name=password]').fill('Synthetic UI password 123!');const signupResponse=page.waitForResponse(response=>new URL(response.url()).pathname==='/signup'&&response.request().method()==='POST');
  await page.getByRole('button',{name:'Continue',exact:true}).click();const signup=await signupResponse;
  assert.equal(signup.status(),200,'Native signup origin: '+signup.request().headers().origin);
  await page.getByRole('heading',{name:'Check your email'}).waitFor();
  const action=JSON.parse(fs.readFileSync(path.join(root,'action.json'),'utf8'));assert.equal(action.kind,'verify');
  await page.goto(origin+'/verify-email?token='+encodeURIComponent(action.token));await page.getByRole('button',{name:'Continue',exact:true}).click();
  await page.locator('[name=email]').fill('ui-operator@example.org');await page.locator('[name=password]').fill('Synthetic UI password 123!');
  await page.getByRole('button',{name:'Continue',exact:true}).click();await page.waitForURL(origin+'/app');
  await page.getByText('Create your first investigation ↗',{exact:true}).waitFor();
  assert.equal(await page.locator('#admin-nav').isVisible(),false);
  await page.locator('[data-nav=keys]').click();const card=page.locator('#key-settings article').filter({hasText:'Tavily search'});
  await card.locator('input[type=password]').fill('tvly-synthetic-ui-1234');await card.getByRole('button',{name:'Save key',exact:true}).click();
  await card.locator('.masked-key').filter({hasText:'1234'}).waitFor();
  await page.locator('[data-nav=new]').click();await page.locator('#seed-value').fill('subject@example.org');await page.locator('#subject-name').fill('Synthetic Adult');
  await page.locator('#context-city').fill('TestTown');await page.locator('#consent').check();
  await page.locator('#start-scan').click();await page.waitForURL(/#run\//);
  await page.waitForFunction(()=>{const state=document.getElementById('run-state');return state&&['partial','budget_exhausted','insufficient_evidence','no_accounts_found','complete','empty'].includes(state.dataset.state);},null,{timeout:90000});
  await page.locator('#account-graph .seed-node').waitFor();assert.equal(await page.locator('#account-graph .seed-node').getAttribute('transform'),'translate(0,0)');
  assert.ok(await page.locator('#account-graph .connection').count()>0,'Actual saved synthetic graph edges render');
  await page.locator('#account-graph .edge-target').first().click();await page.locator('#inspector blockquote').first().waitFor();
  assert.match(await page.locator('#inspector').innerText(),/Published contact/);
  assert.ok(await page.locator('#inspector .source-item').count()>=3,'Inspector renders every source record, including more than two');
  const jsonDownload=page.waitForEvent('download');await page.locator('#export-json').click();const downloaded=await jsonDownload;
  const graph=JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));assert.equal(graph.synthetic,true);assert.equal(graph.test_transport,'Synthetic HTTP responses; zero external discovery requests');
  assert.ok(graph.graph.nodes.length>=3);assert.ok(graph.graph.edges.length>=2);
  assert.ok(!JSON.stringify(graph).includes('branch_one')&&!JSON.stringify(graph).includes('subject@example.org'),'Anonymization covers quotes and all nested copies');
  fs.writeFileSync(path.join(artifacts,'synthetic-graph.json'),JSON.stringify(graph,null,2)+'\n');
  await page.locator('#finding-filter').fill('Published contact');const csvDownload=page.waitForEvent('download');
  await page.locator('.findings-section').filter({has:page.getByRole('heading',{name:'Email discovery evidence',exact:true})}).getByRole('button',{name:'Export filtered CSV ↗'}).click();
  const csv=await csvDownload;assert.match(fs.readFileSync(await csv.path(),'utf8'),/Published contact/);
  await page.locator('#finding-filter').fill('');await page.evaluate(()=>document.getElementById('investigation').scrollIntoView({behavior:'instant',block:'start'}));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Desktop layout has no body overflow');
  assert.ok(await page.evaluate(()=>{const graph=document.getElementById('account-graph').getBoundingClientRect();return [...document.querySelectorAll('#account-graph .account-node')].every(node=>{const rect=node.getBoundingClientRect();return rect.top>=graph.top-1&&rect.bottom<=graph.bottom+1;});}),'Graph auto-fit keeps new nodes visible');
  await page.screenshot({path:path.join(artifacts,'desktop.png')});
  await page.setViewportSize({width:390,height:844});await page.locator('#account-graph').scrollIntoViewIfNeeded();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Mobile layout has no body overflow');
  assert.ok(await page.locator('#signout').isVisible(),'Sign out remains available on mobile');
  await page.screenshot({path:path.join(artifacts,'mobile.png')});
  await page.locator('[data-nav=audit]').click();await page.locator('#audit-table').getByText('export_downloaded',{exact:true}).first().waitFor();
  await page.locator('[data-nav=billing]').click();await page.getByText('Billing is disabled on this server. No payment setup is required.',{exact:true}).waitFor();
  const subjectTenant=await page.evaluate(async()=>{
   const session=await (await fetch('/auth/session')).json();
   const token=await (await fetch('/auth/token',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf},body:'{}'})).json();
   return (await (await fetch('/api/me',{headers:{Authorization:'Bearer '+token.access_token}})).json()).tenant_id;
  });
  await page.setViewportSize({width:1440,height:1050});await page.goto(origin+'/login');
  await page.locator('[name=email]').fill('ui-platform@example.org');await page.locator('[name=password]').fill('Synthetic UI password 123!');
  await page.getByRole('button',{name:'Continue',exact:true}).click();await page.locator('#admin-nav').waitFor();await page.locator('#admin-nav').click();
  const tenantTitle='Tenant '+subjectTenant+' · Synthetic UI workspace',managed=page.locator('#admin-tenants .admin-form').filter({has:page.getByText(tenantTitle,{exact:true})});
  await managed.getByRole('button',{name:'Suspend',exact:true}).click();await managed.getByRole('button',{name:'Resume',exact:true}).waitFor();
  await managed.getByRole('button',{name:'Resume',exact:true}).click();await managed.getByRole('button',{name:'Suspend',exact:true}).waitFor();
  await page.screenshot({path:path.join(artifacts,'platform-admin.png')});
  await managed.locator('input').fill(String(subjectTenant));await managed.getByRole('button',{name:'Delete tenant',exact:true}).click();
  await managed.waitFor({state:'detached'});assert.equal(await page.locator('#admin-tenants').getByText(tenantTitle,{exact:true}).count(),0);
  await page.locator('[data-nav=account]').click();await page.getByRole('heading',{name:'Delete my account and workspace',exact:true}).waitFor();
  const own=await page.evaluate(async()=>{const session=await(await fetch('/auth/session')).json(),token=await(await fetch('/auth/token',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf},body:'{}'})).json();return(await(await fetch('/api/me',{headers:{Authorization:'Bearer '+token.access_token}})).json()).tenant_id;});
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Account settings has no mobile overflow');
  await page.screenshot({path:path.join(artifacts,'self-erasure.png')});
  await page.locator('#account-settings input:not([type=checkbox])').fill(String(own));await page.locator('#account-settings input[type=checkbox]').check();
  const receiptDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Delete my workspace',exact:true}).click();
  const deletionDownload=await receiptDownload,deleted=JSON.parse(fs.readFileSync(await deletionDownload.path(),'utf8'));
  assert.equal(deleted.state,'erased');assert.equal(deleted.deleted,true);assert.ok(deleted.deletion_receipt);
  await page.waitForURL(origin+'/account-deleted');assert.equal((await page.request.get(origin+'/api/me')).status(),401);
  assert.equal((await context.cookies()).some(cookie=>cookie.name==='__Host-unincognito'),false);
  fs.writeFileSync(path.join(artifacts,'deletion-receipt.json'),JSON.stringify(deleted,null,2)+'\n');
  assert.deepEqual(errors,[],'No browser JavaScript exceptions');
  const receipt={browser:await browser.version(),test_data:'synthetic HTTP fixtures',external_discovery_requests:0,
   signup_verify_login:'pass',save_encrypted_key:'pass',queued_engine_scan:'pass',centered_seed:'pass',source_inspector:'pass',json_and_filtered_csv_export:'pass',
   desktop_width:1440,mobile_width:390,body_overflow:false,browser_errors:errors,anonymization:'all nested evidence copies',
   platform_admin_list:'pass',suspend_resume:'pass',confirmed_tenant_delete:'pass',self_service_erasure:'pass',deletion_receipt_download:'pass',session_revoked_after_erasure:'pass',
   node_count:graph.graph.nodes.length,edge_count:graph.graph.edges.length,recorded_attempts:graph.requests};
  fs.writeFileSync(path.join(artifacts,'browser-smoke.json'),JSON.stringify(receipt,null,2)+'\n');console.log(JSON.stringify(receipt,null,2));
 }catch(error){
  if(page){
   await page.screenshot({path:path.join(artifacts,'failure.png'),fullPage:true});
   fs.writeFileSync(path.join(artifacts,'failure.txt'),JSON.stringify({path:new URL(page.url()).pathname,title:await page.title(),
    text:await page.locator('body').innerText(),http,browser_errors:errors,
    cookies:(await context.cookies()).map(cookie=>({name:cookie.name,secure:cookie.secure,httpOnly:cookie.httpOnly})),
    csrf:fs.existsSync(path.join(root,'csrf-check.json'))?JSON.parse(fs.readFileSync(path.join(root,'csrf-check.json'),'utf8')):null,
    server_paths:fs.existsSync(path.join(root,'request-paths.json'))?JSON.parse(fs.readFileSync(path.join(root,'request-paths.json'),'utf8')):[]},null,2)+'\n');
  }
  throw error;
 }finally{
  if(context)await context.close();if(browser)await browser.close();
  if(server.exitCode===null){server.kill();await new Promise(resolve=>server.once('exit',resolve));}fs.closeSync(output);
  const resolved=path.resolve(root),temp=path.resolve(os.tmpdir());
  assert.equal(path.dirname(resolved).toLowerCase(),temp.toLowerCase());assert.ok(path.basename(resolved).startsWith('unincognito-ui-'));
  fs.rmSync(resolved,{recursive:true,force:true});
 }
}
main().catch(error=>{console.error(error);process.exitCode=1;});

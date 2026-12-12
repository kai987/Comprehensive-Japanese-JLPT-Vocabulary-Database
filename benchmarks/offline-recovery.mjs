/** Browser fault injection. Never attach this test to an existing profile. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,out]=process.argv.slice(2);
if(!root||!out)throw Error('Expected the site URL and report directory');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const context=await browser.newContext({permissions:[],viewport:{width:375,height:812},hasTouch:true});
mkdirSync(out,{recursive:true});
await context.addInitScript(()=>{
 const probe=window.probe={mode:'',blocks:0,writes:0,low:false};
 const original=window.fetch;
 const put=Cache.prototype.put,match=Cache.prototype.match;
 const register=ServiceWorkerContainer.prototype.register;
 const delay=async point=>{
  if(probe.mode!==point)return;
  probe.held=point;
  await new Promise(resolve=>{probe.release=resolve});
  probe.held='';
 };
 const send=ServiceWorker.prototype.postMessage;
 ServiceWorker.prototype.postMessage=function(message,...args){
  if(message.type==='jlpt-staged'&&probe.mode==='worker'){
   void delay('worker');return;
  }
  return send.call(this,message,...args);
 };
 const estimate=navigator.storage.estimate.bind(navigator.storage);
 navigator.storage.estimate=async()=>probe.low?{usage:999,quota:1000}:estimate();
 ServiceWorkerContainer.prototype.register=async function(...args){
  await delay('installation');
  return register.apply(this,args);
 };
 window.fetch=async function(input,...args){
  if(String(input).endsWith('.bin')){
   probe.blocks++;
   if(probe.mode==='disconnect')throw TypeError('synthetic network failure');
   if(probe.mode==='short')return new Response(new Uint8Array(4));
  }
  return original.call(this,input,...args);
 };
 Cache.prototype.put=async function(input,response){
  if(String(input).includes('/blocks/')){
   if(probe.mode==='write')throw TypeError('synthetic write failure');
   if(probe.mode==='lost')return;
   if(probe.mode==='quota')throw new DOMException('synthetic quota','QuotaExceededError');
   if(++probe.writes>=3)await delay('transfer');
  }
  if(String(input).endsWith('/offline-version')&&probe.mode==='commit')throw new DOMException('synthetic quota','QuotaExceededError');
  const result=await put.call(this,input,response);
  if(String(input).endsWith('catalog-integrity.json'))probe.readback=true;
  return result;
 };
 Cache.prototype.match=async function(input,...args){
  if(String(input).includes('/blocks/')){
   if(probe.readback)await delay('readback');
   await delay('verification');
  }
  return match.call(this,input,...args);
 };
});
const page=await context.newPage(),at=s=>page.locator(s);
const btn=(name,base=page)=>base.getByRole('button',{name,exact:true});
const panel=()=>at('.offline-panel summary').click();
const scope=level=>at('.offline-choice select').selectOption(level);
const marker=()=>page.evaluate(async()=> (await caches.match(new URL('./offline-version',location.href))).json());
const status=msg=>at('.offline-body [role=status]').filter({hasText:msg}).waitFor();
const mode=value=>page.evaluate(mode=>Object.assign(window.probe,{mode,writes:0,blocks:0,readback:false}),value);
const checks=[],errors=[];
page.on('pageerror',e=>errors.push(e.name));
page.setDefaultTimeout(35000);
const start=()=>btn(/^(Download dictionary|Resume download)$/).click();
const idle=async()=>{await at('.offline-actions progress').waitFor({state:'detached'})};
const row=level=>at('[data-pack='+level+']');
const discard=async()=>{
 const draft=at('[data-partial]');
 await btn('Remove partial download',draft).click();await btn('Confirm removal',draft).click();
 await draft.waitFor({state:'detached'});
};
try{
 await page.goto(root+'#review/exam');await at('.ui-switch select').selectOption('en');
 await page.getByRole('radio',{name:'Untimed'}).check();await btn('Start set').click();
 await at('.answer-grid button').first().click();await btn('Flag question').click();await btn('Remove flag').waitFor();
 await panel();await scope('N5');await start();await row('N5').waitFor({timeout:120000});
 const baseline=await marker();
 assert.equal(baseline.level,'N5');
 await scope('N4');
 const unchanged=async()=>assert.deepEqual(await marker(),baseline);
 const pause=async stage=>{
  await mode(stage);await start();await page.waitForFunction(stage=>window.probe.held===stage,stage);
  await btn('Cancel',at('.offline-body')).click();
  await page.evaluate(()=>window.probe.release());await idle();await status('paused');await unchanged();
  checks.push('Canceled during '+stage);
 };
 await mode('verification');await btn('Verify',row('N5')).click();
 await page.waitForFunction(()=>window.probe.held==='verification');
 await btn('Cancel',at('.offline-body')).click();await page.evaluate(()=>window.probe.release());
 await status('Verification canceled');await unchanged();checks.push('Canceled manual verification');
 const other=await context.newPage();await other.goto(root);
 await other.evaluate(()=>new Promise(resolve=>{
  navigator.locks.request('jlpt:'+new URL('./',location.href).href+':settings',()=>new Promise(done=>{
   window.unlock=done;resolve();
  }));
 }));
 await start();await status(/another tab/i);await unchanged();
 await other.evaluate(()=>window.unlock());await other.close();
 checks.push('Concurrent writer rejected');
 await pause('installation');
 await pause('transfer');
 const staged=await page.evaluate(async()=>{
  const active=await (await caches.match(new URL('./offline-version',location.href))).json();
  const key=(await caches.keys()).find(k=>k.includes(':catalog:')&&!k.includes(active.hash));
  return (await (await caches.open(key)).keys()).length;
 });
 assert.ok(staged>0);
 await page.reload();await btn('Remove flag').waitFor();await panel();await scope('N4');
 await btn('Resume download').waitFor();await pause('readback');await pause('worker');
 await discard();await unchanged();checks.push('Separate partial removal');
 await page.evaluate(()=>{window.probe.low=true});await panel();await panel();
 await at('.offline-body [role=alert]').filter({hasText:'Space may be low'}).waitFor();
 for(const [fault,message] of [['disconnect','Connection lost'],['short','Integrity check failed'],['write','Storage unavailable'],['quota','Storage is full'],['lost','Integrity check failed'],['commit','Storage is full']]){
  await mode(fault);await start();await status(message);await idle();await unchanged();checks.push(fault);
 }
 await page.reload();await btn('Remove flag').waitFor();await panel();await scope('N4');await btn('Resume download').click();
 await row('N4').waitFor();const resumed=await marker();
 const reused=resumed.reused;
 assert.ok(reused>=staged);assert.equal(await page.evaluate(()=>window.probe.blocks),0);
 assert.equal(resumed.packs.length,2);
 checks.push('Reopened after failed commit, all verified blocks reused');
 await page.evaluate(async()=>{
  const data=await (await caches.match(new URL('./offline-version',location.href))).json();
  const name=(await caches.keys()).find(k=>k.includes(':catalog:'+data.hash));
  const cache=await caches.open(name);
  const blocks=(await cache.keys()).filter(r=>r.url.includes('/blocks/'));
  await cache.delete(blocks[0]);
  for(const i of [1,2]){
   const response=await cache.match(blocks[i]),bytes=new Uint8Array(await response.arrayBuffer());
   if(i===2)bytes[0]^=255;
   await cache.put(blocks[i],new Response(i===1?bytes.slice(0,-1):bytes,{headers:response.headers}));
  }
 });
 await btn('Verify',row('N4')).click();
 const detail=row('N4').locator('[data-inspection]');
 await detail.filter({hasText:'Missing 1 · Truncated 1 · Altered 1'}).waitFor();
 await detail.evaluate(el=>el.scrollIntoView({block:'center'}));
 await page.screenshot({path:resolve(out,'offline-block-faults.png')});
 await mode('quota');await btn('Repair',row('N4')).click();await status('Storage is full');await idle();
 assert.deepEqual(await marker(),resumed);
 await mode('');await btn('Repair',row('N4')).click();await idle();
 const recovered=await marker();
 assert.equal(recovered.alternate,true);assert.equal(recovered.hash,resumed.hash);
 assert.deepEqual(recovered.packs[0],baseline.packs[0]);
 const downloaded=await page.evaluate(()=>window.probe.blocks);
 assert.equal(downloaded,3);
 await btn('Verify',row('N4')).click();await detail.filter({hasText:'Files verified'}).waitFor();
 checks.push('Missing, truncated and same-size altered blocks repaired independently');
 // Any pack operation must leave a pending exam edit alone.
 await page.evaluate(()=>{sessionStorage.setItem('jlpt-pending-exam-edits-v1','synthetic-sentinel')});
 await btn('Remove offline data',row('N4')).click();await btn('Confirm removal',row('N4')).click();
 await row('N4').waitFor({state:'detached'});
 assert.equal(await page.evaluate(()=>sessionStorage.getItem('jlpt-pending-exam-edits-v1')),'synthetic-sentinel');
 await page.evaluate(()=>sessionStorage.removeItem('jlpt-pending-exam-edits-v1'));
 await context.setOffline(true);await page.reload();await panel();
 await Promise.all([page.waitForEvent('framenavigated'),btn('Open offline',row('N5')).click()]);
 await btn('Remove flag').waitFor();assert.equal(await at('.answer-grid [aria-pressed=true]').count(),1);
 assert.equal((await marker()).level,'N5');
 checks.push('Offline selection after active removal, exam edits preserved');
 assert.deepEqual(errors,[]);
 const report={root,entry:await at('script[type=module]').getAttribute('src'),browser:browser.version(),checks,staged,reused,downloaded,errors};
 writeFileSync(resolve(out,'offline-recovery.json'),JSON.stringify(report,null,2)+'\n');
 console.log(report);
}catch(e){
 console.error(checks,errors,(await at('.offline-body').innerText({timeout:1500}).catch(()=>'' )).slice(0,500));
 await page.screenshot({path:resolve(out,'recovery-failure.png')}).catch(()=>{});throw e;
}finally{await browser.close()}

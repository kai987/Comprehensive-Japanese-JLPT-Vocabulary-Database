/** Real browser acceptance against a built catalog; isolated test-only IndexedDB. */
import assert from 'node:assert/strict';
import {mkdirSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {performance} from 'node:perf_hooks';

const [root,out]=process.argv.slice(2);
if(!root||!out)throw new Error('Usage: node benchmarks/study-reliability.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const context=await browser.newContext({viewport:{width:1400,height:1050},acceptDownloads:true}),page=await context.newPage();
context.setDefaultTimeout(60000);
const errors=[],temporary=mkdtempSync(join(tmpdir(),'jlpt-study-acceptance-')),checks=[],ratingTimes=[],foregroundEvents=[];
const fixturePath=process.env.STUDY_API_FIXTURE;
let dataScope='Full sealed public catalog served by the built site; no API interception.';
context.on('page',tab=>tab.on('pageerror',error=>errors.push(String(error))));
page.on('pageerror',error=>errors.push(String(error)));
const url=id=>{const target=new URL(root);target.searchParams.set('entry',String(id));target.hash='';return target.href};
await context.addInitScript(()=>{
 const getAll=IDBObjectStore.prototype.getAll;
 window.__deckReads=0;
 IDBObjectStore.prototype.getAll=function(...args){
  if(this.name==='cards')window.__deckReads++;
  return getAll.apply(this,args);
 };
 const state=window.__studyLifecycle={counts:{focus:0,blur:0,visibilitychange:0},events:[],injection:null};
 const record=event=>{
  ++state.counts[event.type];
  state.events.push({type:event.type,count:state.counts[event.type],source:state.injection?'injected':event.isTrusted?'browser':'other-synthetic',
   stage:state.injection,isTrusted:event.isTrusted,visibility:document.visibilityState,focused:document.hasFocus()});
  if(state.events.length>100)state.events.shift();
 };
 window.addEventListener('focus',record);window.addEventListener('blur',record);document.addEventListener('visibilitychange',record);
});

async function foreground(tab,type,stage){
 // Playwright emulates every page as focused and active. bringToFront alone
 // does not establish a focus/visibility transition (playwright.dev/docs/pages).
 // Dispatch the lifecycle event explicitly; real UI/IndexedDB assertions below
 // still establish that the registered application listener rereads storage.
 await tab.bringToFront();
 const observed=await tab.evaluate(({type,stage})=>{
  const state=window.__studyLifecycle,before=state.counts[type],visibility=document.visibilityState;
  if(visibility!=='visible')throw new Error('Foreground lifecycle requires a visible document');
  state.injection=stage;
  try{(type==='focus'?window:document).dispatchEvent(new Event(type))}finally{state.injection=null}
  return {type,stage,before,after:state.counts[type],visibility,focused:document.hasFocus(),event:state.events.at(-1)};
 },{type,stage});
 assert.equal(observed.after,observed.before+1);assert.equal(observed.event.type,type);
 assert.equal(observed.event.source,'injected');assert.equal(observed.event.stage,stage);assert.equal(observed.event.isTrusted,false);
 foregroundEvents.push(observed);
}

async function add(tab,id,label){
 await tab.goto(url(id),{waitUntil:'domcontentloaded'});
 await tab.locator('.entryhead h2').waitFor();
 if(label)await tab.getByLabel('复习卡片表记').selectOption({label});
 await tab.getByRole('button',{name:'加入复习',exact:true}).click();
 await tab.locator('.addcard [role="status"]').filter({hasText:'已加入复习'}).waitFor();
}
async function metric(tab,label,value){
 await tab.waitForFunction(({label,value})=>[...document.querySelectorAll('.study .metrics > div')].some(box=>box.querySelector('small')?.textContent===label&&box.querySelector('strong')?.textContent===String(value)),{label,value});
}
async function idle(tab){
 await tab.waitForFunction(()=>[...document.querySelectorAll('.studyhead button')].some(button=>button.textContent==='开始 / 刷新复习'&&!button.disabled));
}
async function study(tab){
 await tab.getByRole('button',{name:'智能复习',exact:true}).click();
 await tab.locator('.study .metrics').waitFor();await idle(tab);
}
async function stored(tab){
 return tab.evaluate(()=>new Promise((resolve,reject)=>{
  const request=indexedDB.open('comprehensive-japanese-jlpt-study-v1');
  request.onerror=()=>reject(request.error);
  request.onsuccess=()=>{
   const db=request.result,transaction=db.transaction('cards','readonly'),rows=transaction.objectStore('cards').getAll();
   let value;rows.onsuccess=()=>{value=rows.result};
   transaction.oncomplete=()=>{db.close();resolve(value)};
   transaction.onabort=()=>{db.close();reject(transaction.error)};
  };
 }));
}
async function reveal(tab){
 await tab.getByRole('button',{name:'显示读音与释义',exact:true}).click();
 await tab.locator('.flash .zh').waitFor();
 return {reading:await tab.locator('.flash p[lang="ja"]').innerText(),meaning:await tab.locator('.flash .zh').innerText()};
}
async function tabDiagnostics(){
 return Promise.all(context.pages().map(async(tab,index)=>{
  const state=await tab.evaluate(()=>({url:location.href,visibility:document.visibilityState,focused:document.hasFocus(),
   metrics:Object.fromEntries([...document.querySelectorAll('.study .metrics > div')].map(box=>[box.querySelector('small')?.textContent,box.querySelector('strong')?.textContent])),
   active:document.querySelector('.flash small')?.textContent??null,
   messages:[...document.querySelectorAll('.study [role="status"]')].map(node=>node.textContent?.slice(0,1000)),
   lifecycle:window.__studyLifecycle})).catch(error=>({error:String(error)}));
  let timer;
  const records=await Promise.race([
   stored(tab).then(rows=>({count:rows.length,reviews:rows.reduce((n,row)=>n+row.reviews.length,0),
    cards:rows.slice(0,10).map(row=>({key:row.key,entryId:row.entryId,form:row.form,reading:row.reading,reviews:row.reviews.length}))})),
   new Promise(resolve=>{timer=setTimeout(()=>resolve({error:'Diagnostic IndexedDB read timed out'}),3000)})
  ]).catch(error=>({error:String(error)})).finally(()=>clearTimeout(timer));
  return {index,...state,stored:records};
 }));
}

try{
 if(fixturePath){
  const fixture=JSON.parse(readFileSync(fixturePath,'utf8'));
  assert.equal(fixture.manifest.mode,'local');
  const entries=new Map(fixture.entries.map(entry=>[entry.id,entry]));
  assert.deepEqual([...entries.keys()].sort((a,b)=>a-b),[1143850,1580400]);
  const hits=[...entries.values()].map(entry=>({id:entry.id,form:entry.pairs[0].form,reading:entry.pairs[0].reading}));
  await context.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname;
   const value=path==='/api/manifest'?fixture.manifest:path.startsWith('/api/entry/')?entries.get(Number(path.split('/').at(-1))):
    path==='/api/kana'?{items:hits,total:hits.length,page:1,pageSize:60}:path==='/api/search'?hits:undefined;
   await route.fulfill(value?{contentType:'application/json',body:JSON.stringify(value)}:{status:404,body:'not found'});
  });
  dataScope='Fast acceptance using an explicit fixed two-entry API subset from '+fixture.source.version+'. Full-catalog acceptance runs separately without this fixture.';
 }
 await add(page,1580400,'上手（うわて）');
 await page.getByLabel('复习卡片表记').selectOption({label:'上手（かみて）'});
 await page.getByRole('button',{name:'加入复习',exact:true}).click();
 await page.locator('.addcard [role="status"]').filter({hasText:'已加入复习'}).waitFor();
 assert.equal((await stored(page)).length,2);
 await study(page);await metric(page,'卡片总数',2);await metric(page,'已到期',2);
 // Reload the bookmarked review route. Dictionary loads above must not warm
 // the worker or mask unnecessary requests on a cold study session.
 const reviewPaths=[];
 const capture=request=>{
  const path=new URL(request.url()).pathname;
  if(path.includes('/data/')||path.includes('/api/entry/'))reviewPaths.push(request.url());
 };
 context.on('request',capture);
 await page.reload({waitUntil:'domcontentloaded'});await metric(page,'卡片总数',2);
 const listed=page.locator('.study details');
 assert.equal(await listed.locator('p').count(),0);
 await listed.locator('summary').click();await listed.locator('p').nth(1).waitFor();
 await listed.locator('summary').click();await listed.locator('p').first().waitFor({state:'detached'});
 await page.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
 // Start performs its own deliberate full refresh. Count only subsequent ratings.
 await page.getByRole('button',{name:'显示读音与释义',exact:true}).waitFor();
 const ratingsStart=await page.evaluate(()=>window.__deckReads);
 const readings=new Set();
 for(let i=0;i<2;i++){
  const {reading,meaning}=await reveal(page);assert.ok(!readings.has(reading));readings.add(reading);
  assert.match(meaning,/上部|上方/);assert.match(meaning,/AI 辅助 · 待审校/);
  if(reading==='うわて'){assert.match(meaning,/更高明|技艺/);assert.match(meaning,/相扑/);assert.doesNotMatch(meaning,/河流上游|舞台上首/)}
  else{assert.equal(reading,'かみて');assert.match(meaning,/河流上游/);assert.match(meaning,/舞台上首/);assert.doesNotMatch(meaning,/更高明|相扑/)}
  const name=reading==='うわて'?'uwate':'kamite';
  await page.screenshot({path:resolve(out,`study-${name}-desktop.png`),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,`study-${name}-mobile.png`),fullPage:true});
  await page.setViewportSize({width:1400,height:1050});
  checks.push({entry:1580400,reading,meaning,restricted_senses_filtered:true,mobile_no_overflow:true});
  const start=performance.now();await page.locator('.ratings button').filter({hasText:'记得'}).click();
  await metric(page,'复习次数',i+1);await idle(page);ratingTimes.push(Math.round((performance.now()-start)*100)/100);
 }
 context.off('request',capture);
 if(fixturePath){
  assert.ok(reviewPaths.some(url=>url.endsWith('/api/entry/1580400?view=study')));
 }else{
  assert.ok(reviewPaths.some(url=>url.includes('/entries/')));
  assert.ok(!reviewPaths.some(url=>/\/(?:learning\/|japanese-learning\.json|pitch-accent)/.test(url)),'review fetched an unused layer');
 }
 checks.push({coldStudyRequests:reviewPaths.map(url=>new URL(url).pathname),lazyList:true});
 assert.deepEqual([...readings].sort(),['うわて','かみて']);
 await metric(page,'已到期',0);assert.equal(await page.locator('.flash').count(),0);
 const ratingScans=await page.evaluate(()=>window.__deckReads)-ratingsStart;
 assert.equal(ratingScans,0,'ratings must not scan the whole deck');
 checks.push({ratingDeckScans:ratingScans});
 const original=await stored(page);assert.ok(original.every(card=>card.reviews.length===1));
 const downloadReady=page.waitForEvent('download');await page.getByRole('button',{name:'导出学习备份',exact:true}).click();
 const download=await downloadReady,file=join(temporary,'backup.json');await download.saveAs(file);
 const raw=readFileSync(file),exported=JSON.parse(raw.toString('utf8'));
 assert.equal(exported.format,'jlpt-study');assert.equal(exported.schema,1);assert.equal(exported.cards.length,2);assert.ok(raw.byteLength<=25*1024*1024);
 assert.deepEqual(exported.cards,original);
 await idle(page);await page.locator('.backup input[type="file"]').setInputFiles(file);
 await page.locator('[data-confirm]').click();
 await page.locator('.study [role="status"]').filter({hasText:'备份合并成功'}).waitFor();await idle(page);
 assert.deepEqual(await stored(page),original);await metric(page,'卡片总数',2);await metric(page,'复习次数',2);
 checks.push({backup_schema:exported.schema,backup_bytes:raw.byteLength,export_import_exact_roundtrip:true,duplicate_cards_added:0});

 // A second tab makes an actual write. Explicit foreground lifecycle events
 // must cause the first tab to reread before a user manually starts a queue.
 const other=await context.newPage();await other.bringToFront();await add(other,1143850);
 assert.equal((await stored(other)).length,3);
 await metric(page,'卡片总数',3); // write notification, before any injected focus
 await foreground(page,'focus','after-other-tab-addition');await metric(page,'卡片总数',3);await metric(page,'已到期',1);
 await page.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
 await reveal(page);assert.ok((await page.locator('.flash small').first().innerText()).includes('1143850'));
 await other.bringToFront();await study(other);await other.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
 await reveal(other);await other.locator('.ratings button').filter({hasText:'记得'}).click();await metric(other,'复习次数',3);await idle(other);
 await metric(page,'复习次数',3);
 assert.equal(await page.locator('.flash').count(),0,'cross-tab update must clear the stale card before focus');
 await foreground(page,'visibilitychange','after-other-tab-rating');await metric(page,'复习次数',3);await metric(page,'已到期',0);
 assert.equal(await page.locator('.flash').count(),0);
 assert.ok((await stored(page)).every(card=>card.reviews.length===1));
 checks.push({cross_tab_addition_before_focus:true,cross_tab_rating_before_visibilitychange:true,stale_active_card_cleared:true,total_cards:3,total_reviews:3});
 assert.deepEqual(errors,[]);
 const report={checks,pageErrors:errors,ratingClickToNextMs:ratingTimes,foregroundEvents,tabs:await tabDiagnostics(),dataScope,
  lifecycleScope:'Synthetic lifecycle only: explicitly dispatched window focus after another tab adds a card, and document visibilitychange after another tab rates it. Both documents remain visible under Playwright focus emulation. Event counters, application DOM, and real shared IndexedDB writes are checked; native OS/browser tab activation is not measured.',
  measurementScope:'Real Chromium UI with a fresh test-only browser context and real published entries. Wall-clock clicks include browser automation and rendering; this is correctness acceptance, not a large-deck performance benchmark.'};
 writeFileSync(resolve(out,'study-reliability.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}catch(error){
 await page.screenshot({path:resolve(out,'study-reliability-failure.png'),fullPage:true}).catch(()=>{});
 writeFileSync(resolve(out,'study-reliability-failure.json'),JSON.stringify({error:String(error),pageErrors:errors,checks,foregroundEvents,tabs:await tabDiagnostics(),dataScope},null,2)+'\n');throw error;
}finally{await browser.close();rmSync(temporary,{recursive:true,force:true})}

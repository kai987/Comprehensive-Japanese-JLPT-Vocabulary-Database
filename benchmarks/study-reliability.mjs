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
const errors=[],temporary=mkdtempSync(join(tmpdir(),'jlpt-study-acceptance-')),checks=[],ratingTimes=[];
context.on('page',tab=>tab.on('pageerror',error=>errors.push(String(error))));
page.on('pageerror',error=>errors.push(String(error)));
const url=id=>{const target=new URL(root);target.searchParams.set('entry',String(id));target.hash='';return target.href};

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
  const request=indexedDB.open('comprehensive-japanese-jlpt-study-v1',1);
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

try{
 await add(page,1580400,'上手（うわて）');
 await page.getByLabel('复习卡片表记').selectOption({label:'上手（かみて）'});
 await page.getByRole('button',{name:'加入复习',exact:true}).click();
 await page.locator('.addcard [role="status"]').filter({hasText:'已加入复习'}).waitFor();
 assert.equal((await stored(page)).length,2);
 await study(page);await metric(page,'卡片总数',2);await metric(page,'已到期',2);
 await page.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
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
 assert.deepEqual([...readings].sort(),['うわて','かみて']);
 await metric(page,'已到期',0);assert.equal(await page.locator('.flash').count(),0);
 const original=await stored(page);assert.ok(original.every(card=>card.reviews.length===1));
 const downloadReady=page.waitForEvent('download');await page.getByRole('button',{name:'导出学习备份',exact:true}).click();
 const download=await downloadReady,file=join(temporary,'backup.json');await download.saveAs(file);
 const raw=readFileSync(file),exported=JSON.parse(raw.toString('utf8'));
 assert.equal(exported.format,'jlpt-study');assert.equal(exported.schema,1);assert.equal(exported.cards.length,2);assert.ok(raw.byteLength<=25*1024*1024);
 assert.deepEqual(exported.cards,original);
 await idle(page);await page.locator('.backup input[type="file"]').setInputFiles(file);
 await page.locator('.study [role="status"]').filter({hasText:'备份合并成功'}).waitFor();await idle(page);
 assert.deepEqual(await stored(page),original);await metric(page,'卡片总数',2);await metric(page,'复习次数',2);
 checks.push({backup_schema:exported.schema,backup_bytes:raw.byteLength,export_import_exact_roundtrip:true,duplicate_cards_added:0});

 // A second tab makes an actual write. Returning to the first tab must reread
 // storage before the user manually starts a new queue.
 const other=await context.newPage();await other.bringToFront();await add(other,1143850);
 assert.equal((await stored(other)).length,3);
 await page.bringToFront();await metric(page,'卡片总数',3);await metric(page,'已到期',1);
 await page.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
 await reveal(page);assert.ok((await page.locator('.flash small').first().innerText()).includes('1143850'));
 await other.bringToFront();await study(other);await other.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();
 await reveal(other);await other.locator('.ratings button').filter({hasText:'记得'}).click();await metric(other,'复习次数',3);await idle(other);
 await page.bringToFront();await metric(page,'复习次数',3);await metric(page,'已到期',0);
 assert.equal(await page.locator('.flash').count(),0);
 assert.ok((await stored(page)).every(card=>card.reviews.length===1));
 checks.push({foreground_detected_other_tab_addition:true,foreground_detected_other_tab_rating:true,stale_active_card_cleared:true,total_cards:3,total_reviews:3});
 assert.deepEqual(errors,[]);
 const report={checks,pageErrors:errors,ratingClickToNextMs:ratingTimes,measurementScope:'Real Chromium UI with a fresh test-only browser context and real published entries. Wall-clock clicks include browser automation and rendering; this is correctness acceptance, not a large-deck performance benchmark.'};
 writeFileSync(resolve(out,'study-reliability.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}catch(error){
 await page.screenshot({path:resolve(out,'study-reliability-failure.png'),fullPage:true}).catch(()=>{});
 writeFileSync(resolve(out,'study-reliability-failure.json'),JSON.stringify({error:String(error),pageErrors:errors,checks},null,2)+'\n');throw error;
}finally{await browser.close();rmSync(temporary,{recursive:true,force:true})}

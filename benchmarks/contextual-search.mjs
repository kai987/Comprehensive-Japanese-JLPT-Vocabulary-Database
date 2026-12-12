/** Public UI on a sealed catalog. All input and learner state is synthetic.
 * Keep sentence text out of reports, console output and failure dumps. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import sample from '../web/tests/fixtures/context-v230.json' with {type:'json'};
import legacy from '../web/tests/fixtures/progress-v201.json' with {type:'json'};

const [root,out]=process.argv.slice(2);
if(!out)throw Error('Usage: contextual-search.mjs URL OUTPUT_DIRECTORY');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
mkdirSync(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const context=await browser.newContext({viewport:{width:1240,height:880}});
const page=await context.newPage(),at=s=>page.locator(s),btn=name=>page.getByRole('button',{name,exact:true});
page.setDefaultTimeout(45000);
const cases=[],offline=[],words=[],errors=[];
const marker='PRIVATE-230-1408',sampleText=marker+'。眼鏡をかけた。';
let leaks=0,watch=false,unexpected=0;
function inspect(value){
 const raw=String(value);
 if(raw.includes(marker)||raw.includes(sampleText)||raw.includes(encodeURIComponent(sampleText)))leaks++;
}
context.on('request',r=>{
 inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()));
 if(watch&&(!r.url().startsWith(new URL('data/',root).href)||r.method()!=='GET'||new URL(r.url()).search))unexpected++;
});
page.on('framenavigated',frame=>inspect(frame.url()));
page.on('console',message=>inspect(message.text()));
page.on('pageerror',e=>{inspect(e.message);errors.push(e.name)});
const field=at('#sentence-text'),status=at('[data-context-status]'),query=at('.query-field input');
const start=async()=>{await at('[data-context-toggle]').click();await field.waitFor()};
const close=async()=>{await at('[data-context-close]').click();await query.waitFor()};
async function lookup(text,span,last=false){
 await field.fill(text);
 await field.evaluate((el,{span,last})=>{
  const i=last?el.value.lastIndexOf(span):el.value.indexOf(span);
  if(i<0)throw Error('Invalid fixture span');
  el.setSelectionRange(i,i+span.length);
 },{span,last});
 await at('[data-selected-lookup]').click();
 await status.or(at('.sentence-lookup [role=alert]')).first().waitFor();
 assert.equal(await status.count(),1,'lookup failed to read verified catalog');
 return status.getAttribute('data-context-status');
}
async function snapshot(){
 const state=await page.evaluate(async()=>{
  const db=await new Promise((ok,no)=>{
   const req=indexedDB.open('comprehensive-japanese-jlpt-study-v1');
   req.onsuccess=()=>ok(req.result);req.onerror=()=>no(req.error);
  });
  const names=[...db.objectStoreNames],tx=db.transaction(names);
  const data=await Promise.all(names.map(k=>new Promise((ok,no)=>{
   const r=tx.objectStore(k).getAll();r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);
  })));
  db.close();
  return {data,local:{...localStorage},recent:{...sessionStorage},url:location.href,state:history.state,length:history.length};
 });
 inspect(JSON.stringify(state));
 return state;
}
async function backup(){
 const d=page.waitForEvent('download');await at('[data-export-all]').click();
 const raw=readFileSync(await (await d).path(),'utf8');
 inspect(raw);return JSON.parse(raw).data;
}
const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
const ready=()=>at('.searchbox form button:enabled').waitFor();
let phase='setup';
try{
 await page.goto(new URL('#review',root).href);
 const catalog=await page.evaluate(async()=> (await (await fetch('./data/manifest.json')).json()).version);
 assert.match(catalog,/^[a-f0-9]{20}$/);
 await at('.ui-switch select').selectOption('en');
 for(const value of [legacy.review,legacy.lessons]){
  await at('.progress-backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(value))});
  await at('[data-confirm]').click();
  await at('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
 }
 await page.reload();const original=await backup();
 assert.deepEqual(original.review.cards,legacy.review.cards);assert.equal(original.lessons[0].best,9);
 await page.goto(root);await ready();await page.waitForLoadState('networkidle');
 const before=await snapshot();
 phase='private paste';watch=true;
 await query.evaluate((input,text)=>{
  const clipboardData=new DataTransfer();clipboardData.setData('text/plain',text);
  if(input.dispatchEvent(new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true})))throw Error('Paste was not intercepted');
 },sampleText);
 await field.waitFor();assert.ok(await field.inputValue()===sampleText);
 await at('.context-chunks button').filter({hasText:/^かけた$/}).last().press('Enter');
 await status.waitFor();assert.equal(await status.getAttribute('data-context-status'),'likely');
 await btn('Clear sentence').click();assert.equal(await status.count(),0);
 for(const f of sample.contexts){
  phase=f.name;
  assert.equal(await lookup(f.sentence,f.span,f.last),'likely',phase);
  const top=at('.context-result').first(),sense=top.locator('.sense-evidence').first();
  assert.equal(Number(await top.getAttribute('data-context-id')),f.id);
  assert.equal(Number(await sense.getAttribute('data-meaning')),f.sense);
  assert.ok((await top.locator('h3').innerText()).includes(f.form));
  assert.equal(await top.locator('h3 span').innerText(),f.reading);
  assert.ok((await sense.locator('.context-gloss').innerText()).includes(f.gloss));
  const evidence=await sense.locator('[data-evidence]').getAttribute('data-evidence');
  const source=await sense.locator('.context-example a').getAttribute('href');
  assert.match(source,/^https:\/\/tatoeba.org\/en\/sentences\/show\/\d+$/);
  if(f.name==='meal')assert.equal(await top.locator('[data-form]').getAttribute('data-form'),'base');
  if(f.name==='call'){
   await fits();await at('.sentence-lookup').evaluate(el=>el.scrollIntoView());
   await page.screenshot({path:resolve(out,'context-sense.png')});
  }
  cases.push({name:f.name,entry:f.id,sense:f.sense,evidence,source});
 }
 for(const f of sample.uncertain){
  phase=f.name;
  assert.equal(await lookup(f.sentence,f.span),'open',f.name);
  const ids=await at('[data-context-id]').evaluateAll(rows=>rows.map(e=>Number(e.dataset.contextId)));
  assert.ok(f.ids.every(id=>ids.includes(id)),f.name);
  if(f.name==='homophones'){
   await at('[data-context-id="1476410"] [data-context-compare]').press('Enter');
   const dialog=at('dialog[open]');await dialog.waitFor();
   assert.deepEqual(await dialog.locator('.sense-evidence').evaluateAll(els=>els.map(e=>Number(e.dataset.entry))),f.ids);
   await page.keyboard.press('Escape');
  }
  cases.push({name:f.name,uncertain:true,alternatives:ids});
 }
 for(const f of sample.words.slice(0,2)){
  phase='span-'+f.name;
  await lookup(f.query,f.query);
  const row=at('.context-result').first();
  assert.equal(Number(await row.getAttribute('data-context-id')),f.id);
  assert.equal(await row.locator('[data-form]').getAttribute('data-form'),f.kind);
 }
 phase='restricted readings';
 await lookup('上手','上手');
 const restricted=at('[data-context-id="1580400"]');
 assert.equal(await restricted.count(),2);
 for(const row of await restricted.all()){
  const kana=await row.locator('h3 span').innerText();
  await row.locator('details summary').click();
  const labels=await row.locator('.context-scope').allInnerTexts();
  assert.ok(labels.length&&labels.every(v=>v.includes(kana)));
 }
 phase='privacy';
 await field.fill(sampleText);await close();
 assert.deepEqual(await snapshot(),before);
 assert.equal(unexpected,0);assert.equal(leaks,0);watch=false;
 await start();assert.equal(await field.inputValue(),'');await close();
 await page.goto(new URL('#review',root).href);assert.deepEqual(await backup(),original);
 await page.goto(root);await ready();
 for(const f of sample.words){
  phase=f.name;
  await at('.search-mode button').nth(f.mode==='zh'?1:f.mode==='en'?2:0).click();
  await ready();await at('.level-grid button').nth(f.level==='N1'?1:0).click();await ready();
  await query.fill(f.query);await at('.searchbox form button').click();await ready();
  const titles=await at('.hit strong').allTextContents();
  if(f.query==='即使')assert.ok(!(await at('.hit-list').innerText()).includes('立即使用'));
  if(f.name==='traditional')assert.equal(await at('.hit mark').first().innerText(),'学习');
  const expected=['たべもの','だべる','仮令','ても','学習','仮令','書く'][words.length];
  const pos=titles.indexOf(expected);
  assert.ok(pos>=0,f.name);
  if(!['chinese-all','traditional'].includes(f.name))assert.equal(pos,0,f.name);
  const hit=at('.hit').nth(pos);
  if(f.kind==='spelling'||f.kind==='base')await hit.locator('.hint-kind').waitFor();
  if(f.kind==='direct')assert.equal(await hit.locator('.hint-kind').count(),0);
  await hit.click();await at('.entryhead h2').waitFor();
  assert.equal(new URL(page.url()).searchParams.get('entry'),String(f.id));
  if(f.name==='english'){
   phase='compare-related';
   await at('.related-words summary').first().click();
   await at('[data-compare-related="2264460"]').first().click();
   const dialog=at('dialog[open]');await dialog.waitFor();
   assert.deepEqual(await dialog.locator('.sense-evidence').evaluateAll(els=>els.map(e=>Number(e.dataset.entry))),[1597125,2264460]);
   assert.equal(await dialog.locator('.evidence-tags').count(),2);
   assert.match(await dialog.locator('h4').first().innerText(),/仮令.*たとえ/);
   assert.ok(await dialog.locator('.context-example a').count()>=1);
   assert.equal(await dialog.locator('.no-example').count(),1);
   await dialog.screenshot({path:resolve(out,'context-related.png')});
   await page.setViewportSize({width:360,height:800});await fits();
   assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   await page.keyboard.press('Escape');await page.setViewportSize({width:1240,height:880});
  }
  words.push({name:f.name,id:f.id,position:pos+1});await page.goBack();await ready();
 }
 await page.goto(new URL('#review',root).href);assert.deepEqual(await backup(),original);
 for(const [i,[level,form,id]] of sample.offline.entries()){
  phase='pack-'+level;
  await context.setOffline(false);await page.goto(root);await ready();
  await at('.offline-panel summary').click();
  await at('.offline-choice select').selectOption(level);
  await btn(i?'Update dictionary':'Download dictionary').click();
  await at('.offline-current strong').filter({hasText:level}).waitFor();
  await at('.offline-actions .secondary').waitFor();
  await context.setOffline(true);await page.reload();await ready();
  const saved=await snapshot();
  await start();assert.ok((await at('[data-pack-scope]').innerText()).includes(level));
  const outcome=await lookup(form,form);assert.notEqual(outcome,'empty');
  assert.equal(await at('[data-context-id="'+id+'"]').count()>=1,true);
  if(!i){
   assert.equal(await lookup('電話をかけた。','かけた'),'likely');
   assert.equal(await at('.sense-evidence').first().getAttribute('data-meaning'),'4');
   await page.setViewportSize({width:360,height:800});await fits();
   await at('.sentence-lookup').evaluate(el=>el.scrollIntoView());
   await page.screenshot({path:resolve(out,'context-offline.png')});
   await page.setViewportSize({width:1240,height:880});
  }
  const foreign=level==='N1'?'お菓子':'悪どい';
  assert.equal(await lookup(foreign,foreign),'empty');
  await close();assert.deepEqual(await snapshot(),saved);
  offline.push({level,id,scopeLimited:true,offlineReload:true,historyUnchanged:true});
 }
 await page.goto(new URL('#review',root).href);assert.deepEqual(await backup(),original);
 assert.deepEqual(errors,[]);assert.equal(leaks,0);
 const report={root,catalog,fixtureSHA256:createHash('sha256').update(readFileSync(new URL('../web/tests/fixtures/context-v230.json',import.meta.url))).digest('hex'),
  cases,words,offline,comparison:{related:[1597125,2264460],homophones:[1237410,1476410],missingExampleMarked:true,readingRestrictions:true},
  privateInput:{leaks,unexpectedRequests:unexpected,historyUnchanged:true,storageUnchanged:true,backupUnchanged:true},errors};
 writeFileSync(resolve(out,'contextual-search.json'),JSON.stringify(report,null,2)+'\n');
 console.log(cases.length,'sentence fixtures,',words.length,'ordinary lookups,',offline.length,'level packs passed');
}catch(error){console.error('Failed at fixture',phase);throw error}finally{await browser.close()}

import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {performance} from 'node:perf_hooks';
import {createVocabularyClient,DEFAULT_BASE,referenceKey} from '../web/public/sdk/v1/client.mjs';
import {readDictionaryRoute,reviewHomeLink} from '../web/src/handoff.mjs';

const dir=resolve(process.argv[2]??'');
const registry=JSON.parse(await readFile(join(dir,'registry.json'),'utf8'));
const result={schema:1,catalog:registry.summary.catalog,sources:registry.summary.sources,checks:{},timingsMs:{},isolatedBrowser:true};
let stage='snapshot',browser;
const mark=(name,fn)=>{result.checks[name]=fn??true;console.log('PASS '+name)};
try{
 const start=performance.now();let requests=0;
 const client=createVocabularyClient({timeoutMs:30000,fetchImpl:(url,options)=>{requests++;return fetch(url,options)}});
 const snapshot=await client.openSnapshot();
 assert.equal(snapshot.metadata.snapshot,registry.summary.catalog.snapshot);
 assert.equal(snapshot.metadata.version,registry.summary.catalog.version);
 const smoke=await snapshot.lookup({word:'間柄',reading:'あいだがら'});
 assert.equal(smoke.status,'matched');assert.equal(smoke.candidates[0].id,1215660);
 assert.ok((await snapshot.getEntry(1215660)).senses.length);
 result.timingsMs.coldLookup=Math.round(performance.now()-start);
 const coldRequests=requests,warmStart=performance.now();
 await snapshot.lookup({word:'間柄',reading:'あいだがら'});await snapshot.getEntry(1215660);
 assert.equal(requests,coldRequests,'Warm lookup must use memory cache');
 result.timingsMs.warmLookup=Math.round(performance.now()-warmStart);
 mark('liveSdkAndCatalog',{coldRequests,warmRequests:requests-coldRequests});
 const served=await fetch(new URL('sdk/v1/client.mjs',DEFAULT_BASE),{signal:AbortSignal.timeout(30000)});
 assert.ok(served.ok);assert.equal(await served.text(),await readFile(new URL('../web/public/sdk/v1/client.mjs',import.meta.url),'utf8'));mark('deployedSdkBytes');
 stage='choose a real shared identity';
 const byId=new Map(registry.occurrences.map(x=>[x.occurrenceKey,x]));
 const choices=Object.entries(registry.groups).flatMap(([key,ids])=>{
  const rows=ids.map(x=>byId.get(x));
  const recent=items=>items.sort((a,b)=>b.date.localeCompare(a.date))[0];
  const it=recent(rows.filter(x=>x.project==='it-daily'&&x.scope==='new'));
  const n1=recent(rows.filter(x=>x.project==='n1'));
  return it&&n1?[{key,it,n1}]:[];
 }).sort((a,b)=>b.it.date.localeCompare(a.it.date)||b.n1.date.localeCompare(a.n1.date));
 let selected;
 for(const c of choices.slice(0,60)){
  const r=registry.references[c.key],look=await snapshot.lookup({word:r.form,reading:r.reading});
  if(look.status==='matched'&&look.candidates[0].id===r.ent_seq&&look.candidates[0].pairs.length===1){selected=c;break}
 }
 assert.ok(selected,'No verified shared single-pair occurrence available');
 const ref=registry.references[selected.key];
 const live=await snapshot.makeReference(ref.ent_seq,ref.form,ref.reading);
 assert.deepEqual(live,ref);
 result.word={id:ref.ent_seq,form:ref.form,reading:ref.reading,itDate:selected.it.date,n1Date:selected.n1.date};
 mark('realSharedReference',result.word);
 stage='launch isolated Chromium';
 const {chromium}=await import(pathToFileURL(resolve('consumer-it/node_modules/playwright/index.mjs')).href);
 browser=await chromium.launch({headless:true});
 const context=await browser.newContext({locale:'ja-JP',acceptDownloads:true,viewport:{width:1280,height:900}});
 const it=await context.newPage(),n1=await context.newPage(),central=await context.newPage();
 for(const p of [it,n1,central])p.setDefaultTimeout(60000);
 async function load(page,url){
  const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:60000});
  assert.ok(response?.ok(),'HTTP failure: '+url);
 }
 async function boxFor(page,row){
  const boxes=page.locator('[data-shared-dictionary]');
  await boxes.first().waitFor({state:'attached'});
  const i=await boxes.evaluateAll((elements,q)=>elements.findIndex(el=>el.getAttribute('data-word')===q.word&&el.getAttribute('data-reading')===q.reading),{word:row.word,reading:row.reading});
  assert.ok(i>=0,'Real lesson lacks selected dictionary panel '+row.word+' '+row.date);
  return boxes.nth(i);
 }
 async function href(box,source){
  const link=box.locator('[data-review-handoff]');
  await link.waitFor({state:'visible'});
  const url=await link.getAttribute('href'),route=readDictionaryRoute(url);
  assert.equal(route.kind,'add');assert.equal(route.target.source,source);
  assert.equal(new URL(url).search,'');assert.equal(route.target.fingerprint,ref.fingerprint);
  assert.equal(referenceKey(route.target.ent_seq,route.target.form,route.target.reading),selected.key);
  return url;
 }
 // Preserve both the legacy keys and the current N1 IndexedDB history.
 // Only inspect this disposable browser's N1 stores.
 const stored=page=>page.evaluate(async()=>{
  const local=Object.fromEntries(Object.keys(localStorage).filter(k=>k.startsWith('n1-')).sort().map(k=>[k,localStorage.getItem(k)]));
  const name='n1-compact-learning-production-v1';
  if(!(await indexedDB.databases()).some(d=>d.name===name))return {local};
  const read=req=>new Promise((resolve,reject)=>{req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error)});
  const db=await read(indexedDB.open(name));
  try{
   const stores=[...db.objectStoreNames],tx=db.transaction(stores);
   const rows=await Promise.all(stores.map(async key=>[key,await read(tx.objectStore(key).getAll())]));
   return {local,records:Object.fromEntries(rows)};
  }finally{db.close()}
 });
 const cards=page=>page.evaluate(async()=>{
  const name='comprehensive-japanese-jlpt-study-v1';
  if(!(await indexedDB.databases()).some(x=>x.name===name))return [];
  return await new Promise((resolve,reject)=>{const open=indexedDB.open(name);open.onerror=()=>reject(open.error);open.onsuccess=()=>{const db=open.result;try{const tx=db.transaction('cards','readonly'),req=tx.objectStore('cards').getAll();req.onerror=()=>reject(req.error);req.onsuccess=()=>resolve(req.result);tx.oncomplete=()=>db.close()}catch(error){db.close();reject(error)}}});
 });
 stage='IT live dictionary handoff';
 await load(it,selected.it.url);
 const ib=await boxFor(it,selected.it);await ib.locator('summary').click();
 const ilink=await href(ib,'it-daily');mark('itLiveHandoff');
 stage='N1 live dictionary handoff and original status';
 await load(n1,selected.n1.url);
 const nb=await boxFor(n1,selected.n1);
 const card=nb.locator('xpath=ancestor::*[@data-vocabulary-id][1]');
 await card.getByRole('button',{name:'要復習',exact:true}).click();
 const vocabId=await card.getAttribute('data-vocabulary-id');
 await card.locator('.status-btn.active.review').waitFor({state:'visible'});
 await n1.getByText(/保存済み（保存待ち 0 件・未永続化 0 件）/).waitFor();
 await n1.reload({waitUntil:'domcontentloaded'});
 await card.locator('.status-btn.active.review').waitFor({state:'visible'});
 const before=await stored(n1);
 if(before.records){
  assert.equal(before.records.pending.length,0);
  assert.ok(before.records.commits.some(c=>c.payload.includes(JSON.stringify(['vocab',vocabId]))&&c.payload.includes('"value":"review"')),
   'Expected original vocabulary progress in the durable N1 history');
 }else assert.ok(before.local['n1-progress'],'Expected original progress to be saved');
 await nb.getByRole('button',{name:'共通辞書で確認',exact:true}).click();
 const nlink=await href(nb,'n1');mark('n1LiveHandoff');
 stage='explicit confirmation and first card';
 await load(central,ilink);
 await central.locator('[data-shared-review-confirmation]').waitFor({state:'visible'});
 assert.equal((await cards(central)).length,0,'Opening reference must not write a card');
 assert.equal(await central.locator('.addcard select option:checked').textContent(),ref.form+'（'+ref.reading+'）');
 await central.getByRole('button',{name:'加入复习',exact:true}).click();
 await central.getByText('已加入复习',{exact:true}).waitFor();
 const first=await cards(central);assert.equal(first.length,1);assert.equal(first[0].key,selected.key);
 mark('explicitConfirmation');
 stage='FSRS grade and persistence';
 const review=await context.newPage();review.setDefaultTimeout(60000);await load(review,reviewHomeLink());
 await review.getByRole('heading',{name:'智能复习 · FSRS-6'}).waitFor();
 await review.getByRole('button',{name:'开始 / 刷新复习'}).click();
 await review.getByRole('button',{name:'显示读音与释义'}).click();
 await review.getByRole('button',{name:/^记得/}).click();
 await review.getByText('当前复习队列已完成，稍后可刷新到期卡片。',{exact:true}).waitFor();
 const rated=await cards(review);assert.equal(rated.length,1);assert.equal(rated[0].reviews.length,1);assert.equal(rated[0].reviews[0].grade,3);
 mark('fsrsGradePersists');
 stage='deduplicate the N1 handoff without overwriting history';
 const second=await context.newPage();second.setDefaultTimeout(60000);await load(second,nlink);
 await second.locator('[data-shared-review-confirmation]').waitFor();
 assert.deepEqual(await cards(second),rated);
 await second.getByRole('button',{name:'加入复习',exact:true}).click();
 await second.getByText('此卡片已存在，历史已保留',{exact:true}).waitFor();
 assert.deepEqual(await cards(second),rated);
 assert.deepEqual(await stored(n1),before);mark('crossSiteDedupPreservesHistory');mark('originalN1ProgressUnchanged');
 stage='reject a stale semantic fingerprint';
 const invalid=new URL(nlink),p=new URLSearchParams(invalid.hash.split('?')[1]);
 p.set('fingerprint','0'.repeat(64));invalid.hash='review-add?'+p;
 const stale=await context.newPage();stale.setDefaultTimeout(60000);await load(stale,invalid.href);
 await stale.getByText(/共享链接的词条已变化或表记读音不再适用/).waitFor();
 assert.equal(await stale.getByRole('button',{name:'加入复习',exact:true}).count(),0);
 assert.deepEqual(await cards(stale),rated);mark('staleReferenceRejected');
 stage='reload and export backup';
 await review.reload({waitUntil:'domcontentloaded'});
 await review.getByRole('heading',{name:'智能复习 · FSRS-6'}).waitFor();
 await review.locator('.metrics > div').filter({hasText:'复习次数'}).locator('strong').getByText('1',{exact:true}).waitFor();
 const downloading=review.waitForEvent('download');await review.getByRole('button',{name:'导出学习备份'}).click();
 const download=await downloading,backup=JSON.parse(await readFile(await download.path(),'utf8'));
 assert.equal(backup.schema,1);assert.equal(backup.format,'jlpt-study');assert.deepEqual(backup.cards,rated);
 await review.locator('input[type=file]').setInputFiles({name:'isolated-review-backup.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(backup))});
 if(await review.locator('.progress-backup').count()){
  await review.locator('[data-confirm]').waitFor();
  assert.deepEqual(await cards(review),rated);
  assert.equal(await review.locator('[data-state=same]').count(),1);
  await review.locator('[data-confirm]').click();
  await review.getByRole('status').filter({hasText:/^备份合并成功 · 更改数 0$/}).waitFor();
 }else{
  await review.getByRole('status').filter({hasText:/^备份合并成功，共 1 张卡片(?:；如有其他分卷，请继续导入。)?$/}).waitFor();
 }
 assert.deepEqual(await cards(review),rated);assert.deepEqual(await stored(n1),before);
 mark('backupExportImportPreservesHistory');
 result.status='pass';
 console.log(JSON.stringify(result,null,2));
}catch(error){result.status='fail';result.stage=stage;result.error=String(error);throw error}
finally{await writeFile(join(dir,'live-smoke.json'),JSON.stringify(result,null,2)+'\n');if(browser)await browser.close()}

/** Compare two built sites on the same catalog, using fresh test-only browser storage. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {makeCard,appendReview,backup,cardKey} from '../web/src/review.ts';

const [baseline,candidate,output]=process.argv.slice(2);
if(!output)throw Error('Usage: node --experimental-strip-types benchmarks/study-rating.mjs BASELINE_URL CANDIDATE_URL OUTPUT_JSON');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const count=2000,id=1279700;
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
async function file(root,path){
 const response=await fetch(new URL('data/'+path,root));
 assert.ok(response.ok);return Buffer.from(await response.arrayBuffer());
}
const inventory=await file(baseline,'catalog-integrity.json');
assert.ok(inventory.equals(await file(candidate,'catalog-integrity.json')),'catalog inventories differ');
const files=JSON.parse(inventory).files;
async function checked(path){
 const bytes=await file(baseline,path);
 assert.deepEqual(files[path],{bytes:bytes.length,sha256:hash(bytes)});
 return JSON.parse(bytes);
}
const m=await checked('manifest.json');
const entry=(await checked(m.version+'/entries/'+id%1024+'.json')).find(row=>row.id===id);
const now=Date.now(),target=await makeCard(entry,entry.pairs[0],m.snapshot,now-3600000);
// Only the real card is due. All remaining synthetic histories have one
// recent Easy rating, so the measured click finishes the current queue.
const filler=appendReview({...target,form:'甲',reading:'こう'},4,now-10000);
const input=backup([target,...Array.from({length:count-1},(_,i)=>({
 ...filler,entryId:i+1,key:cardKey(i+1,filler.form,filler.reading)
}))]);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const samples=[];
let expectedAnswer;
async function measure(root,variant,round){
 const context=await browser.newContext({serviceWorkers:'block'});
 try{
  const page=await context.newPage(),errors=[],paths=[];
  page.on('pageerror',e=>errors.push(String(e)));
  const data=new URL('data/',root).href;
  context.on('request',r=>{if(r.url().startsWith(data))paths.push(r.url().slice(data.length))});
  await page.addInitScript(()=>{
   window.deckScans=0;
   const getAll=IDBObjectStore.prototype.getAll;
   IDBObjectStore.prototype.getAll=function(...args){
    if(this.name==='cards')window.deckScans++;
    return getAll.apply(this,args);
   };
  });
  await page.goto(new URL('#review',root).href);
  await page.locator('.backup input').setInputFiles({name:'deck.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(input))});
  if(await page.locator('.progress-backup').count())await page.locator('[data-confirm]').click();
  await page.locator('.study [role=status]').filter({hasText:'备份合并成功'}).waitFor();
  const metrics=()=>page.locator('.metrics strong').allTextContents();
  assert.deepEqual(await metrics(),[String(count),'1',String(count-1)]);
  await page.locator('.studyhead button').click();
  await page.getByRole('button',{name:'显示读音与释义',exact:true}).click();
  const answer=await page.locator('.flash .zh').innerText();
  assert.ok(answer.trim());expectedAnswer??=answer;assert.equal(answer,expectedAnswer);
  const result=await page.evaluate(total=>new Promise((resolve,reject)=>{
   const scans=window.deckScans,metrics=document.querySelector('.metrics');
   const start=performance.now(),timer=setTimeout(()=>reject(Error('rating timed out')),15000);
   const observer=new MutationObserver(()=>{
    if(metrics.querySelectorAll('strong')[2].textContent!==String(total))return;
    clearTimeout(timer);observer.disconnect();
    resolve({ratingMs:Number((performance.now()-start).toFixed(2)),fullDeckReads:window.deckScans-scans});
   });
   observer.observe(metrics,{subtree:true,childList:true,characterData:true});
   document.querySelectorAll('.ratings button')[2].click();
  }),count);
  assert.deepEqual(await metrics(),[String(count),'0',String(count)]);
  assert.equal(result.fullDeckReads,variant==='baseline'?1:0);
  assert.deepEqual(errors,[]);
  const bytes=paths.reduce((sum,path)=>sum+(path==='catalog-integrity.json'?inventory.length:files[path].bytes),0);
  samples.push({round,variant,...result,requests:paths.length,decodedCatalogBytes:bytes});
 }finally{await context.close()}
}
try{
 for(let i=0;i<5;i++){
  const runs=[[baseline,'baseline'],[candidate,'candidate']];
  for(const [url,variant] of i%2?runs.reverse():runs)await measure(url,variant,i+1);
 }
 const median=key=>samples.filter(s=>s.variant===key).map(s=>s.ratingMs).sort((a,b)=>a-b)[2];
 const report={scope:'Local Chromium, five alternating runs with isolated IndexedDB. Time from scripted Good click to the review count DOM change. Catalog bytes use the sealed sizes for observed requests, including manifest and inventory. No WAN timing.',catalog:m.version,inventorySHA256:hash(inventory),browser:browser.version(),cards:count,entryId:id,answerSHA256:hash(expectedAnswer),samples,medianMs:{baseline:median('baseline'),candidate:median('candidate')}};
 writeFileSync(output,JSON.stringify(report,null,2)+'\n');console.log(report);
}finally{await browser.close()}

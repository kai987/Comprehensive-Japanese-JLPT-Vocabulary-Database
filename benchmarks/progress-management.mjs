/** Real UI, isolated profiles. All checkpoints and ratings are synthetic. */
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {advance,courseFor,initialCheckpoint} from '../web/src/learning-path.ts';
import {decodeProgress,encodeProgress,verifiedCourses} from '../web/src/progress-format.ts';
import {preferences} from '../web/src/progress-settings.ts';
import {parseBackup,scheduleCards} from '../web/src/review.ts';
import legacy from '../web/tests/fixtures/progress-v201.json' with {type:'json'};
import profiles from '../web/src/progress-courses.json' with {type:'json'};

const [root,out]=process.argv.slice(2);
if(!out)throw Error('Usage: progress-management.mjs URL OUTPUT_DIRECTORY');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
mkdirSync(out,{recursive:true});
const courses=await verifiedCourses(profiles);
const records=courses.flatMap((course,i)=>{
 const n=course.lessons.at(-1).words.length;
 let last=initialCheckpoint(course,course.lessons.length);
 for(let j=0;j<2*n;j++)last=advance(course,last,j<n?'next':(i!==0&&j%3!==0),1767416400021+j);
 return [advance(course,initialCheckpoint(course,1),'next',1767416400001),last];
});
records.push(...legacy.lessons.lessons);
const cards=parseBackup(legacy.review);
const settings={goal:'23',level:'N1',definitions:'zh',language:'en',theme:'dark',hints:'off'};
const fixture={cards,lessons:records,settings,courses:[],held:[]};
const errors=[],transfers=[];
let page;
async function fresh(offline=false){
 const context=await browser.newContext({viewport:{width:1150,height:940}});
 context.setDefaultTimeout(45000);
 page=await context.newPage();
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{
  if(r.url().startsWith('http')&&(r.method()!=='GET'||new URL(r.url()).origin!==new URL(root).origin))transfers.push(r.method());
 });
 await page.goto(new URL('#review',root).href);
 await at('.progress-backup').waitFor();
 await at('.ui-switch select').selectOption('en');
 if(offline){
  await at('.offline-panel summary').click();
  await at('.offline-choice select').selectOption('N5');
  await page.getByRole('button',{name:'Download dictionary'}).click();
  await at('.offline-current strong').filter({hasText:'N5'}).waitFor();
  await at('.offline-actions .secondary').waitFor();
  await context.setOffline(true);
  await page.reload();
  await at('.progress-backup').waitFor();
  await at('.offline-panel summary').filter({hasText:'N5'}).waitFor();
 }
 return context;
}
const at=s=>page.locator(s);
async function exportAll(){
 const d=page.waitForEvent('download');
 await at('[data-export-all]').click();
 const file=await d;
 assert.equal(file.suggestedFilename(),'jlpt-progress.json');
 return readFileSync(await file.path(),'utf8');
}
const upload=text=>at('.progress-backup input[type=file]').setInputFiles({name:'progress.json',mimeType:'application/json',buffer:Buffer.from(text)});
async function preview(text){
 await upload(text);
 await at('[data-confirm]').waitFor();
}
async function confirm(){
 await at('[data-confirm]').click();
 await at('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
}
async function shot(name){
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:resolve(out,name+'.png')});
}
async function database(){
 return page.evaluate(async keys=>{
  const db=await new Promise((ok,no)=>{
   const r=indexedDB.open('comprehensive-japanese-jlpt-study-v1');
   r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);
  });
  const stores=['cards','lessons','held','courses'],tx=db.transaction(stores);
  const values=await Promise.all(stores.map(key=>new Promise((ok,no)=>{
   const r=tx.objectStore(key).getAll();r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);
  })));
  db.close();
  return {cards:values[0],lessons:values[1],held:values[2],courses:values[3],
   preferences:Object.fromEntries(Object.entries(keys).map(([name,k])=>[name,localStorage.getItem(k.key)]))};
 },preferences);
}
const sorted=rows=>rows.slice().sort((a,b)=>a.key.localeCompare(b.key)||a.lesson-b.lesson);
function compare(data){
 assert.deepEqual(sorted(data.lessons),sorted(records));
 assert.deepEqual(data.cards,cards);
 assert.deepEqual(scheduleCards(data.cards),scheduleCards(cards));
 assert.deepEqual(data.preferences,settings);
 assert.equal(data.held.length,0);
}
try{
 const source=await fresh();
 // Seed using individual schema-1 files, including unchanged fixture bytes
 // produced by the previous release. Each import needs confirmation.
 for(const input of [legacy.review,legacy.lessons,...courses.map(c=>({...legacy.lessons,level:c.level,key:c.key,
  lessons:records.filter(r=>r.key===c.key&&r.lesson!==2)}))]){
  const before=await database();
  await preview(JSON.stringify(input));
  assert.deepEqual(await database(),before);
  await confirm();
 }
 const imported=await database();
 assert.deepEqual(imported.cards,cards);assert.deepEqual(sorted(imported.lessons),sorted(records));
 await page.evaluate(({prefs,settings})=>{
  for(const [name,v] of Object.entries(settings))localStorage.setItem(prefs[name].key,v);
  localStorage.setItem('unrelated-example','never-back-up-this-string');
 },{prefs:preferences,settings});
 const text=await exportAll();
 assert.ok(!text.includes('never-back-up-this-string'));
 const decoded=await decodeProgress(text);
 assert.equal(decoded.courses.length,5);
 assert.deepEqual(decoded.settings,settings);
 await source.close();
 const freshProfile=await fresh();
 const blank=await database();
 const requests=[];
 const capture=r=>{if(r.url().startsWith('http'))requests.push(r.method())};
 await page.waitForLoadState('networkidle');
 page.on('request',capture);
 await preview(text);assert.deepEqual(await database(),blank);
 await at('[data-cancel]').click();assert.deepEqual(await database(),blank);
 await upload(text.slice(0,-5));await at('.progress-backup [role=alert]').waitFor();
 assert.deepEqual(await database(),blank);
 // Abort the actual browser transaction after at least one checkpoint write.
 await page.evaluate(()=>{
  const original=IDBObjectStore.prototype.put;
  IDBObjectStore.prototype.put=function(...args){
   if(this.name==='cards'){
    IDBObjectStore.prototype.put=original;
    this.transaction.abort();throw Error('Synthetic abort');
   }
   return original.apply(this,args);
  };
 });
 await preview(text);await at('[data-confirm]').click();
 await at('.progress-backup [role=alert]').waitFor();assert.deepEqual(await database(),blank);
 await preview(text);await shot('progress-preview');await confirm();
 const result=await database();compare(result);
 await preview(text);assert.match(await at('[data-confirm]').innerText(),/· 0$/);await confirm();
 assert.deepEqual(await database(),result);
 assert.equal(await at('.theme-switch:not(.ui-switch) select').inputValue(),'dark');
 const again=await decodeProgress(await exportAll());
 assert.deepEqual(again.cards,decoded.cards);assert.deepEqual(sorted(again.lessons),sorted(decoded.lessons));
 assert.deepEqual(again.settings,settings);
 page.off('request',capture);assert.deepEqual(requests,[]);
 const delta={...legacy.lessons,lessons:[{...legacy.lessons.lessons[0],best:10}]};
 await preview(JSON.stringify(delta));
 await at('[data-filter=conflict]').click();
 await page.setViewportSize({width:390,height:844});
 await at('.progress-preview').scrollIntoViewIfNeeded();await shot('progress-conflict-mobile');
 assert.equal(await at('.replace-record input').isChecked(),false);
 await confirm();assert.deepEqual(await database(),result);
 await preview(JSON.stringify(delta));await at('.replace-record input').check();await confirm();
 assert.equal((await database()).lessons.find(r=>r.key===delta.key&&r.lesson===2).best,10);
 await freshProfile.close();
 const snapshot=await fresh();
 const original=profiles[0];
 const prior=await courseFor('e'.repeat(64),'N5',original.rows.map((r,i)=>i===10?[r[0],r[1]+'別',r[2]]:r));
 const incoming=[1,2].map(n=>advance(prior,initialCheckpoint(prior,n),'next',1767416400000));
 const file=await encodeProgress({...fixture,cards:[],lessons:incoming,settings:{}},[prior]);
 await preview(file);
 await at('[data-state=migrate]').waitFor();await at('[data-state=hold]').waitFor();
 await confirm();
 const moved=await database();
 assert.deepEqual(moved.lessons,[{...incoming[0],key:original.key}]);
 assert.equal(moved.held.length,1);assert.equal(moved.held[0].key,prior.key);
 assert.equal((await decodeProgress(await exportAll())).lessons.length,2);
 await preview(file);await confirm();assert.deepEqual(await database(),moved);
 await snapshot.close();
 const offline=await fresh(true);
 await preview(text);await confirm();compare(await database());
 await page.reload();await at('.progress-backup').waitFor();
 assert.deepEqual((await decodeProgress(await exportAll())).settings,settings);
 await page.goto(new URL('#learn/N5',root).href);
 await at('[data-lesson="2"]').filter({hasText:'9/10'}).waitFor();
 await at('.lesson-backup summary').click();await at('[data-export-all]').waitFor();
 await at('.course-feature button').click();
 await at('.step-head h2').filter({hasText:'2 / 10'}).waitFor();
 await offline.close();
 assert.deepEqual(errors,[]);assert.deepEqual(transfers,[]);
 const report={root,levels:courses.map(c=>c.level),checkpoints:records.length,history:cards[0].reviews.length,
  preferences:Object.keys(settings),legacyExporter:legacy.base,previewUnchanged:true,restoreNetworkRequests:requests.length,
  canceled:true,corruptRejected:true,transactionAbortRolledBack:true,idempotent:true,explicitConflict:true,
  verifiedTransfer:1,heldForRecheck:1,offlineLevel:'N5',offlineAllLevelsRestored:true,errors};
 writeFileSync(resolve(out,'progress-management.json'),JSON.stringify(report,null,2)+'\n');
 console.log(report);
}catch(e){
 if(page&&!page.isClosed()){
  console.error(page.url(),(await at('body').innerText()).slice(0,1080),errors);
  await page.screenshot({path:resolve(out,'progress-error.png')});
 }
 throw e;
}finally{await browser.close()}

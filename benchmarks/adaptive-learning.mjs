/** Run against the built UI using only synthetic learner profiles. */
import assert from 'node:assert/strict';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {advance,initialCheckpoint} from '../web/src/learning-path.ts';
import {verifiedCourses,encodeProgress,decodeProgress} from '../web/src/progress-format.ts';
import {appendReview,cardKey} from '../web/src/review.ts';
import profiles from '../web/src/progress-courses.json' with {type:'json'};
import evidence from '../web/src/adaptive-evidence.json' with {type:'json'};

const [root,out]=process.argv.slice(2);
if(!out)throw Error('Usage: adaptive-learning.mjs URL OUTPUT_DIRECTORY');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const context=await browser.newContext({timezoneId:'Asia/Tokyo',viewport:{width:1180,height:920}});
context.setDefaultTimeout(45000);
const page=await context.newPage(),clock=Date.UTC(2026,11,13,3),day=86400000;
await page.clock.setFixedTime(clock);
const errors=[],requests=[],coverage=[];
page.on('pageerror',e=>errors.push(e.message));
context.on('request',r=>{if(r.url().startsWith('http'))requests.push({method:r.method(),origin:new URL(r.url()).origin})});
const at=s=>page.locator(s);
const button=name=>page.getByRole('button',{name,exact:true});
const url=hash=>new URL(hash,root).href;
const go=async level=>{
 await page.goto(url('#learn/'+level));
 await at('.path-header button[aria-pressed=true]').filter({hasText:level}).waitFor();
 await at('[data-daily-plan]').waitFor();
};
const shot=async name=>{
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await at('[data-daily-plan]').screenshot({path:resolve(out,name+'.png')});
};
const backup=async()=>{
 const waiting=page.waitForEvent('download');await at('[data-export-all]').click();
 const d=await waiting;
 return decodeProgress(readFileSync(await d.path(),'utf8'));
};
const courses=await verifiedCourses(profiles),course=courses[0];
const today=course.lessons[1].words[0],created=clock-20*day;
const card={key:cardKey(today.id,today.form,today.reading),entryId:today.id,form:today.form,reading:today.reading,createdAt:created,
 bindings:[{snapshot:course.snapshot,signature:Buffer.from(evidence[0].proofs[1][0],'base64').toString('hex'),at:created,reason:'created'}],reviews:[]};
const due=appendReview(card,1,created+day);
let partial=initialCheckpoint(course,1);
for(let i=0;i<10;i++)partial=advance(course,partial,'next',clock-day+i);
partial=advance(course,partial,false,clock-day+10);
const initial=await encodeProgress({lessons:[partial],held:[],courses:[],cards:[due],settings:{goal:'8'}},courses);
async function install(){
 await page.goto(url('#review'));
 await at('.ui-switch select').selectOption('en');
 await at('.backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(initial)});
 await at('[data-confirm]').click();
 await at('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
}
async function history(){
 return page.evaluate(async()=>{
  const db=await new Promise((ok,no)=>{const r=indexedDB.open('comprehensive-japanese-jlpt-study-v1');r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)});
  const names=[...db.objectStoreNames],tx=db.transaction(names);
  const rows=await Promise.all(names.map(k=>new Promise((ok,no)=>{
   const r=tx.objectStore(k).getAll();r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);
  })));
  db.close();return {rows,preferences:Object.fromEntries(Object.entries(localStorage))};
 });
}
const plan=()=>at('.daily-queue li').evaluateAll(rows=>rows.map(r=>[r.dataset.reason,r.querySelector('.queue-line > div').textContent]));
const choose=async(level,pass)=>{
 const questions=evidence.find(e=>e.level===level).questions;
 for(const q of questions){
  await at('.probe-word').filter({hasText:q.form}).waitFor();
  if(pass)await at('.placement').getByRole('button',{name:q.answer,exact:true}).click();
  else await at('[data-unknown]').click();
 }
};
async function counts(level){
 await at('[data-mastery-tab]').focus();await page.keyboard.press('Enter');
 const values=await at('.mastery-counts strong').allInnerTexts();
 assert.equal(values.length,5);
 assert.equal(values.reduce((s,v)=>s+Number(v),0),courses.find(c=>c.level===level).total);
 await at('[data-mastery=weak][aria-pressed]').focus();await page.keyboard.press('Space');
 assert.equal(await at('.mastery tbody tr').count(),Math.min(10,Number(values[2])));
 await at('[data-plan-tab]').click();
 return values.map(Number);
}
mkdirSync(out,{recursive:true});
try{
 await install();
 // Let V2.1's preference journal finish its startup check before the
 // no-write measurement. Compare the complete storage state thereafter.
 await page.reload();await at('[data-export-all]').waitFor();
 const baseline=await backup();assert.deepEqual(baseline.cards,[due]);assert.deepEqual(baseline.lessons,[partial]);
 await go('N5');
 await page.waitForLoadState('networkidle');
 const saved=await history(),callCount=requests.length;
 const initialPlan=await plan();
 assert.deepEqual(initialPlan.map(r=>r[0]),['due','missed','resume','new']);
 assert.equal(await at('.daily-queue .plan-new button').count(),4);
 assert.equal(await at('[data-reason=due] b').innerText(),today.form);
 await shot('daily-plan');
 await at('[data-placement-start]').click();await at('[data-unknown]').click();await at('[data-skip-placement]').click();
 assert.deepEqual(await history(),saved);
 assert.deepEqual(await plan(),initialPlan);
 await at('[data-placement-start]').click();await choose('N5',true);await choose('N4',false);
 await at('[data-placement-result=N4]').waitFor();
 assert.equal(page.url(),url('#learn/N5'));
 await button('Back to plan').click();
 assert.deepEqual(await history(),saved);
 assert.equal(requests.length,callCount,'no network requests for placement or display');
 await page.reload();await at('[data-daily-plan]').waitFor();
 assert.deepEqual(await plan(),initialPlan);
 await at('[data-mastery-tab]').click();
 await page.setViewportSize({width:390,height:844});await shot('mastery-mobile');
 await at('[data-plan-tab]').click();await at('[data-placement-start]').click();await shot('placement-mobile');
 await at('[data-skip-placement]').click();await page.setViewportSize({width:1180,height:920});
 const online=new Map();
 for(const c of courses){
  await go(c.level);
  const values=await counts(c.level);
  online.set(c.level,{values,plan:await plan()});
 }
 assert.equal(online.get('N5').values[2],2);
 await go('N5');
 await at('[data-reason=due] button').click();
 await at('[data-grade="3"]').waitFor();
 assert.deepEqual(await history(),saved,'revealing cannot change learner records');
 await at('[data-grade="3"]').click();
 await at('.daily-plan [role=status]').filter({hasText:'Rating saved'}).waitFor();
 await at('.today-goal b').filter({hasText:'1 / 8'}).waitFor();
 assert.equal(await at('[data-reason=due]').count(),0);
 await page.goto(url('#review'));
 const rated=await backup();
 assert.deepEqual(rated.cards,[appendReview(due,3,clock)]);assert.deepEqual(rated.lessons,baseline.lessons);
 await button('Edit goal').click();await at('.daily-goal input').fill('3');await button('Save goal').click();
 await go('N5');
 assert.deepEqual((await plan()).map(r=>r[0]),['missed','resume']);
 await at('[data-reason=resume] button').click();
 await at('.step-head h2').filter({hasText:'Knowledge check · 2 / 10'}).waitFor();
 await page.goto(url('#review'));
 const after=await backup();assert.deepEqual(after.lessons,baseline.lessons);assert.deepEqual(after.cards,rated.cards);
 for(const [i,c] of courses.entries()){
  await context.setOffline(false);
  await page.goto(root);await at('.hit').first().waitFor();
  await at('.offline-panel summary').click();await at('.offline-choice select').selectOption(c.level);
  await button(i===0?'Download dictionary':'Update dictionary').click();
  await at('.offline-current strong').filter({hasText:c.level}).waitFor();
  await at('.offline-actions .secondary').waitFor();
  await context.setOffline(true);
  await page.goto(url('#learn'));await page.reload();await at('[data-daily-plan]').waitFor();
  assert.equal(await at('.path-header button:enabled').count(),1);
  assert.equal(await at('.path-header button:enabled').innerText(),c.level);
  const snapshot=await history(),values=await counts(c.level);
  assert.deepEqual(values,online.get(c.level).values);
  if(!i)assert.deepEqual((await plan()).map(r=>r[0]),['missed','resume']);
  await at('[data-placement-start]').click();await choose(c.level,true);
  await at('[data-placement-result='+c.level+']').waitFor();
  await button('Back to plan').click();
  assert.deepEqual(await history(),snapshot);
  assert.equal(await at('.update-notice').count(),0);
  coverage.push({level:c.level,words:c.total,online:true,offline:true,offlineReload:true,placementIsolated:true});
 }
 assert.deepEqual(errors,[]);
 assert.ok(requests.every(r=>r.method==='GET'&&r.origin===new URL(root).origin));
 const report={root,fixedTime:new Date(clock).toISOString(),zone:'Asia/Tokyo',coverage,
  placementRequests:0,placementWrites:0,suggested:'N4',manualLevelRetained:'N5',masteryTotalsMatch:true,
  planOrder:initialPlan.map(r=>r[0]),repeatable:true,explicitRatings:1,goalBefore:8,goalAfter:3,errors};
 writeFileSync(resolve(out,'adaptive-learning.json'),JSON.stringify(report,null,2)+'\n');console.log(report);
}catch(e){
 console.log(page.url(),(await at('body').innerText()).slice(0,1024),errors);
 await page.screenshot({path:resolve(out,'adaptive-failure.png')});throw e;
}finally{await browser.close()}

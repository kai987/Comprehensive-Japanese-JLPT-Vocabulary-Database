/** Built-site acceptance with a disposable profile and Chromium's synthetic microphone. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {appendReview,backup,makeCard} from '../web/src/review.ts';

const [root,out]=process.argv.slice(2);
if(!root||!out)throw Error('Usage: personalized-learning.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'],executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
// Keep synthetic reviews away from local midnight on CI.
const timezoneId=new Date().getUTCHours()===0?'Asia/Tokyo':'UTC';
const ctx=await browser.newContext({viewport:{width:1220,height:920},timezoneId}),page=await ctx.newPage();
page.setDefaultTimeout(16000);
const errors=[],requests=[];
page.on('pageerror',error=>errors.push(error.message));
page.on('console',m=>{if(m.type()==='error'&&!m.location().url.endsWith('/api/manifest'))errors.push(m.text())});
page.on('request',r=>{if(r.url().startsWith('http'))requests.push([r.method(),r.url()])});
const at=s=>page.locator(s),button=name=>page.getByRole('button',{name,exact:true});
const shot=async name=>{
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'horizontal overflow: '+name);
 await page.screenshot({path:resolve(out,name+'.png')});
};
async function history(){
 return page.evaluate(()=>new Promise((ok,fail)=>{
  const req=indexedDB.open('comprehensive-japanese-jlpt-study-v1');
  req.onerror=()=>fail(req.error);
  req.onsuccess=()=>{
   const db=req.result,rows=db.transaction('cards').objectStore('cards').getAll();
   rows.onsuccess=()=>{db.close();ok(rows.result)};
   rows.onerror=()=>fail(rows.error);
  };
 }));
}
async function get(path){
 const response=await fetch(new URL('data/'+path,root));
 assert.ok(response.ok);return response.json();
}
const clickMode=async i=>at('.practice-modes button').nth(i).click();
try{
 const m=await get('manifest.json'),cards=[];
 const now=Date.now();
 // The first exposure is never part of measured recall.
 const ids=[1279700,1597125,1204240,1251900,1358280,1467640,1580400,1143850];
 for(const [i,id] of ids.entries()){
  const entry=(await get(m.version+'/entries/'+id%1024+'.json')).find(e=>e.id===id);
  const pair=entry.pairs.find(p=>p.form!==p.reading)??entry.pairs[0];
  const start=now-14*86400000;
  let card=appendReview(await makeCard(entry,pair,m.snapshot,start),1,start);
  for(let day=12;day>=0;day--){
   if((i+day)%3!==0&&day%2===0)continue;
   card=appendReview(card,(day+i)%3===0?2:1,now-day*86400000-120000);
  }
  if(i%3===1)card=appendReview(card,3,now-1000);
  cards.push(card);
 }
 await page.goto(new URL('#review',root).href);
 await at('.study-nav').waitFor();
 await at('.ui-switch select').selectOption('en');
 await at('.backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(backup(cards)))});
 await page.locator('[data-confirm]').click();
 await at('.study [role=status]').filter({hasText:'Backup merged'}).waitFor();
 const original=await history();
 assert.equal(original.length,ids.length);
 await button('Edit goal').click();await at('.daily-goal input').fill('3');await button('Save goal').click();
 await page.reload();
 await at('.daily-goal').getByText('Goal met',{exact:false}).waitFor();
 assert.equal(await at('.daily-goal progress').getAttribute('max'),'3');
 await button('Progress').click();
 assert.equal(await at('.day-chart .day').count(),7);
 assert.equal(await at('.weak-list li').count(),ids.length);
 await shot('progress');
 await button('Practice these').click();await button('Start practice').click();
 await button('Show reading and meaning').click();
 await at('.answer-copy').waitFor();await button('I knew it').click();
 await button('End practice').click();
 assert.deepEqual(await history(),original);
 // Selecting an answer alone must never add a review card.
 await clickMode(0);await button('Start practice').click();
 await at('.answer-grid button').first().click();
 await at('.answer-copy strong').waitFor();
 await button('End practice').click();
 assert.deepEqual(await history(),original);
 await clickMode(1);
 await at('.practice-setup select').selectOption('N3');
 await button('Start practice').click();
 await at('.gap-sentence').waitFor();await shot('sentence');
 await at('.answer-grid button').first().click();
 await at('.answer-copy').waitFor();
 assert.equal(await at('.answer-grid button[data-state="right"]').count(),1);
 await button('Record pronunciation').click();
 await button('Stop recording').waitFor();
 await page.waitForTimeout(600);
 await button('Stop recording').click();
 await button('Play recording').waitFor();
 assert.ok((await at('.recorder audio').getAttribute('src')).startsWith('blob:'));
 await button('Play recording').click();
 await at('.recording-player [data-state=playing]').waitFor();
 assert.ok(await at('.recorder audio').evaluate(el=>!el.paused&&!el.controls));
 await button('Stop playback').press('Enter');
 assert.ok(await at('.recorder audio').evaluate(el=>el.paused));
 await button('Delete recording').click();assert.equal(await at('.recorder audio').count(),0);
 await button('Next question').click();await button('End practice').click();
 await page.setViewportSize({width:375,height:812});
 await clickMode(3);await at('.practice-setup select').selectOption('N2');
 await button('Start practice').click();
 for(let i=0;i<10;i++){
  await at(i%2?'.gap-sentence':'.practice-word').waitFor();
  const choices=at('.answer-grid button');
  assert.equal(await choices.count(),4);
  const prompt=await at('.gap-sentence,.practice-word').innerText();
  await choices.nth(i%4).click();
  assert.equal(await at('.answer-copy,.feedback,.answer-grid [data-state]').count(),0);
  assert.equal(await at('.gap-sentence,.practice-word').innerText(),prompt);
  assert.equal(await at('.answer-grid [aria-pressed=true]').count(),1);
  if(i===1)await shot('exam-mobile');
  await button(i===9?'Submit test':'Next question').click();
 }
 await at('.practice-report').waitFor();
 assert.equal(await at('.practice-report article').count(),10);
 const missed=await at('.practice-report article').filter({hasText:'Your answer'}).count();
 assert.equal(await at('.practice-report h3').innerText(),'Practice results · '+(10-missed)+' / 10');
 if(missed){
  await at('.practice-report > button').first().click();
  assert.match(await at('.section-head').innerText(),new RegExp('1 / '+missed));
  await button('End practice').click();
 }else await button('Back to practice').click();
 assert.deepEqual(await history(),original);
 await at('.ui-switch select').selectOption('ja');
 await at('.study-nav button').last().click();await shot('progress-mobile');
 await at('.ui-switch select').selectOption('zh');
 await at('.study-nav button').nth(1).click();await shot('practice-mobile');
 await page.addInitScript(()=>Object.defineProperty(window,'AudioContext',{value:undefined}));
 await page.reload();
 await at('.study-nav button').nth(1).click();await clickMode(2);
 assert.ok(await at('.practice-setup > button').first().isDisabled());
 await clickMode(0);
 assert.ok(await at('.practice-setup > button').first().isEnabled());
 assert.ok(requests.every(([method,url])=>method==='GET'&&new URL(url).origin===new URL(root).origin));
 assert.deepEqual(errors,[]);
 const summary={catalog:m.version,syntheticCards:cards.length,examQuestions:10,scheduledHistoryUnchanged:true,syntheticMicrophone:true,errors};
 writeFileSync(resolve(out,'personalized-learning.json'),JSON.stringify(summary,null,2)+'\n');
 console.log(summary);
}finally{await browser.close()}

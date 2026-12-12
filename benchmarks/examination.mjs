/** Disposable learner fixtures only. The live catalog is never replaced. */
import assert from 'node:assert/strict';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {runLevel} from './exam-ui.mjs';
import {papers} from '../web/src/exam-content.ts';
import legacy from '../web/tests/fixtures/progress-v201.json' with {type:'json'};

const [root,out,mode='online']=process.argv.slice(2);
if(!out||!['online','packs','full'].includes(mode))throw Error('Usage: examination.mjs URL OUTPUT [online|packs|full]');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
mkdirSync(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const desktop={width:1240,height:900},mobile={width:375,height:812};
const ctx=await browser.newContext({viewport:desktop}),page=await ctx.newPage();
const at=s=>page.locator(s),btn=name=>page.getByRole('button',{name,exact:true});
const levelList=['N5','N4','N3','N2','N1'],completed=[],checks=[],errors=[];
const link=hash=>new URL('#'+hash,root).href;
const route=link('review/exam');
let stage='setup',foreign=0,writes=0,probes=0;
const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
ctx.setDefaultTimeout(35000);
ctx.on('request',r=>{
 if(!r.url().startsWith('http'))return;
 if(r.method()!=='GET')writes++;
 if(new URL(r.url()).origin!==new URL(root).origin)foreign++;
});
ctx.on('weberror',e=>errors.push(e.error().name));
page.on('console',message=>{
 if(!['warning','error'].includes(message.type()))return;
 if(message.location().url.endsWith('/api/manifest'))probes++;
 else errors.push(message.type());
});
async function backup(){
 const d=page.waitForEvent('download');await at('[data-export-all]').click();
 return JSON.parse(readFileSync(await (await d).path(),'utf8')).data;
}
async function shot(name){
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert.equal(await at('vite-error-overlay').count(),0);
 await at('[data-examination]').screenshot({path:resolve(out,name+'.png')});
}
async function history(){
 return page.evaluate(()=>new Promise((resolve,reject)=>{
  const req=indexedDB.open('jlpt-reading-exams-v1');
  req.onerror=()=>reject(req.error);
  req.onsuccess=()=>{
   const db=req.result,tx=db.transaction(['active','history']);
   const history=tx.objectStore('history').getAll(),active=tx.objectStore('active').get('current');
   tx.oncomplete=()=>{db.close();resolve({history:history.result,active:active.result})};
   tx.onabort=()=>reject(tx.error);
  };
 }));
}
async function setup(){
 await page.goto(link('review'));await at('.ui-switch select').selectOption('en');
 for(const value of [legacy.review,legacy.lessons]){
  await at('.progress-backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(value))});
  await at('[data-confirm]').click();await at('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
 }
 await page.reload();
 return backup();
}
async function scores(correct,incorrect,unanswered){
 await at('[data-exam-result]').waitFor();
 for(const [name,value] of Object.entries({correct,incorrect,unanswered})){
  assert.equal(await at('[data-count='+name+']').innerText(),String(value));
 }
}
const problem=at('.exam-question');
const choose=async i=>{
 await at('.answer-grid button').nth(i).click();
 await at('.answer-grid button[aria-pressed=true]').waitFor();
};
async function timed(){
 stage='keyboard, refresh and suspension';
 await btn('Exam practice').click();await at('.exam-config').waitFor();
 assert.equal(page.url(),route);assert.match(await page.title(),/Japanese Vocabulary Database/);
 assert.match(await at('.exam').innerText(),/0 context questions/);
 await shot('exam-setup');
 await btn('Start set').click();await problem.waitFor();
 const set=papers[0],first=set.questions[0],next=set.questions[1];
 const correct=first.choices.indexOf(first.reading),wrong=(next.choices.indexOf(next.reading)+1)%4;
 const original=(await history()).active;
 assert.ok(original.timed);assert.equal(original.kind,'first');
 await at('.answer-grid button').nth(correct).press('Space');
 await btn('Flag question').press('Enter');await btn('Remove flag').waitFor();
 await btn('Next question').press('Enter');
 await at('.practice-word').filter({hasText:next.form}).waitFor();
 await choose(wrong);await btn('Clear answer').click();
 await page.waitForFunction(()=>!document.querySelector('.answer-grid [aria-pressed=true]'));
 await choose(wrong);
 await at('.exam-map button').nth(0).click();await btn('Remove flag').waitFor();
 await page.reload();await btn('Remove flag').waitFor();
 const saved=(await history()).active;
 assert.equal(saved.id,original.id);assert.equal(saved.started,original.started);
 assert.deepEqual(saved.answers.slice(0,2),[correct,wrong]);assert.ok(saved.flags[0]);
 assert.equal(await at('.answer-copy,.feedback').count(),0);
 await page.setViewportSize(mobile);await shot('exam-mobile');
 await btn('Submit set').click();await btn('Keep working').click();
 // Chromium freezes the document. Advance wall time while its interval cannot run.
 const client=await ctx.newCDPSession(page);
 await page.evaluate(()=>{
  const original=Date.now.bind(Date),when=original()+600;
  Date.now=()=>original()+(original()>=when?650000:0);
 });
 await client.send('Page.setWebLifecycleState',{state:'frozen'});
 await page.waitForTimeout(1100);
 await client.send('Page.setWebLifecycleState',{state:'active'});
 await scores(1,1,8);
 const record=(await history()).history[0];
 assert.equal(record.elapsed,600000);assert.equal(record.reason,'expired');
 assert.equal(record.started,saved.started);assert.equal(await at('[data-item-id]').count(),10);
 assert.equal(page.url(),route);
 await shot('exam-expired');
 checks.push('keyboard, flags, clear, reload, frozen page and simulated wall-clock expiry, all raw score buckets');
 await page.setViewportSize(desktop);
 await page.reload();await at('.exam-history button').first().click();await scores(1,1,8);
 await at('.exam-tools button').filter({hasText:'Retry missed'}).click();
 await problem.waitFor();
 const retry=(await history()).active;
 assert.equal(retry.parent,record.id);assert.equal(retry.kind,'retry');assert.equal(retry.timed,false);
 assert.deepEqual(retry.items,[1,2,3,4,5,6,7,8,9]);assert.equal(await at('.exam-map button').count(),9);
 await page.evaluate(()=>{const original=Date.now.bind(Date);Date.now=()=>original()+700000});
 await choose(next.choices.indexOf(next.reading));
 await btn('Submit set').click();await btn('Confirm submission').click();await scores(1,0,8);
 assert.equal((await history()).history.length,2);
 await page.reload();await at('.exam-config').waitFor();
 checks.push('separate untimed retry only for missed and unanswered items');
 stage='immediate reload';
 await page.getByRole('radio',{name:'Untimed'}).check();
 await btn('Start set').click();await problem.waitFor();
 // Do not wait for a database acknowledgement between controls or before reload.
 await Promise.all([page.waitForEvent('framenavigated'),page.evaluate(()=>{
  document.querySelector('.answer-grid button').click();
  document.querySelector('.exam-tools button').click();
  location.reload();
 })]);
 await btn('Remove flag').waitFor();
 assert.equal(await at('.answer-grid button[aria-pressed=true]').count(),1);
 const restored=(await history()).active;
 assert.equal(restored.answers[0],0);assert.equal(restored.flags[0],true);
 assert.equal(await page.evaluate(()=>sessionStorage.getItem('jlpt-pending-exam-edits-v1')),null);
 await btn('Clear answer').click();
 await page.waitForFunction(()=>!document.querySelector('.answer-grid [aria-pressed=true]'));
 checks.push('same-frame answer and flag survive immediate reload, journal emptied');
 stage='competing submissions';
 const repeat=(await history()).active;assert.equal(repeat.kind,'repeat');
 const peer=await ctx.newPage();await peer.goto(route);await peer.locator('.exam-question').waitFor();
 const submit=p=>p.getByRole('button',{name:'Submit set',exact:true}).click();
 await Promise.all([submit(page),submit(peer)]);
 await Promise.all([page,peer].map(p=>p.getByRole('button',{name:'Confirm submission'}).click()));
 await scores(0,0,10);await peer.close();
 const after=await history();
 assert.equal(after.active,undefined);assert.equal(after.history.length,3);
 assert.equal(after.history.filter(row=>row.id===repeat.id).length,1);
 await btn('Back to sets').click();
 checks.push('two tabs submit the same attempt once');
}
async function unavailable(){
 stage='unavailable source';
 const separate=await browser.newContext(),test=await separate.newPage();
 try{
  const target=papers[0].questions[0];
  const url='**/entries/'+target.entryId%1024+'.json';
  await test.route(url,r=>r.fulfill({status:200,contentType:'application/json',body:'[]'}));
  await test.goto(route);await test.locator('.ui-switch select').selectOption('en');
  await test.locator('[data-exam-missing]').waitFor();
  assert.ok(await test.getByRole('button',{name:'Start set'}).isDisabled());
  assert.equal(await test.locator('[data-attempt]').count(),0);
  await test.unroute(url);
  await test.getByRole('button',{name:'Retry',exact:true}).click();
  await test.getByRole('button',{name:'Start set'}).click();
  await test.locator('.exam-question').waitFor();
  checks.push('explicit corrupt shard interception withholds the set, retry restores it');
 }finally{await separate.close()}
}
try{
 const original=await setup();
 assert.equal(original.lessons[0].best,9);assert.deepEqual(original.review.cards,legacy.review.cards);
 const catalog=await page.evaluate(async()=> (await (await fetch('./data/manifest.json')).json()).version);
 if(mode==='online'){
  await timed();
  for(const level of levelList){stage=level;completed.push(...await runLevel(page,level))}
  await shot('exam-history');
 }else{
  for(const [i,level] of (mode==='full'?['']:levelList).entries()){
   stage='download '+level;
   await ctx.setOffline(false);await page.goto(root);await page.reload();
   await at('.offline-panel summary').click();await at('.offline-choice select').selectOption(level);
   await btn(i?'Update dictionary':'Download dictionary').click();
   await at('.offline-actions .secondary').waitFor({timeout:850000});
   if(level)await at('.offline-current strong').filter({hasText:level}).waitFor();
   await ctx.setOffline(true);await page.reload();await page.goto(route);await at('.exam-config').waitFor();
   if(level)assert.equal(await at('.exam-config select').first().locator('option:enabled').count(),1);
   for(const l of level?[level]:levelList)completed.push(...await runLevel(page,l));
  }
 }
 assert.equal(completed.length,10);
 stage='preserve progress';
 assert.equal((await history()).history.length,mode==='online'?13:10);
 await btn('Due cards').click();assert.deepEqual(await backup(),original);
 if(mode==='online'){
  stage='explicit review addition';
  await btn('Exam practice').click();
  await at('.exam-history button').filter({hasText:'N1-B-v1'}).first().click();
  await at('[data-item-id]').first().getByRole('button',{name:'Add to review'}).click();
  await at('[data-item-id]').first().getByText('Added to review',{exact:true}).waitFor();
  await btn('Due cards').click();
  const added=await backup();
  const existing=added.review.cards.filter(c=>original.review.cards.some(old=>old.key===c.key));
  const extra=added.review.cards.filter(c=>!existing.includes(c));
  assert.deepEqual(existing,original.review.cards);assert.equal(extra.length,1);
  assert.equal(extra[0].entryId,papers.at(-1).questions[0].entryId);
  assert.deepEqual(extra[0].reviews,[]);assert.deepEqual(added.lessons,original.lessons);
  checks.push('unchanged backup before opt-in and one explicit unrated addition');
  await unavailable();
 }
 assert.deepEqual(errors,[]);assert.equal(foreign+writes,0);
 const report={root,mode,catalog,completed,checks,desktop,mobile,browser:browser.version(),errors,foreign,writes,probes,backup:digest(original)};
 writeFileSync(resolve(out,'examination-'+mode+'.json'),JSON.stringify(report,null,2)+'\n');
 console.log('Passed',mode,completed.length,'papers',checks);
}catch(e){console.error('Stage',stage);throw e}finally{await browser.close()}

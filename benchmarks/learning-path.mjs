/** Exercise the guided course against the built site, using isolated study data. */
import assert from 'node:assert/strict';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,out]=process.argv.slice(2);
if(!root||!out)throw Error('Usage: learning-path.mjs URL OUTPUT_DIRECTORY');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const context=await browser.newContext({viewport:{width:1280,height:960}});
const page=await context.newPage(),errors=[];
context.setDefaultTimeout(20000);
context.on('weberror',e=>errors.push(e.error().message));
page.on('console',m=>{if(m.type()==='error'&&!m.location().url.endsWith('/api/manifest'))errors.push(m.text().slice(0,120))});
mkdirSync(out,{recursive:true});
const at=s=>page.locator(s),tab=name=>page.getByRole('button',{name,exact:true});
const shot=async name=>{
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow on '+name);
 await page.screenshot({path:resolve(out,name+'.png')});
};
const url=route=>new URL(route,root).href;
const word=async n=>at('.step-head h2').filter({hasText:'Study words · '+n+' / '}).waitFor();
const step=async()=>at('.lesson-view .round-nav button').last().click();
async function cards(){
 return page.evaluate(()=>new Promise((resolve,reject)=>{
  const open=indexedDB.open('comprehensive-japanese-jlpt-study-v1');
  open.onerror=()=>reject(open.error);
  open.onsuccess=()=>{
   const db=open.result,req=db.transaction('cards').objectStore('cards').getAll();
   req.onsuccess=()=>{db.close();resolve(req.result)};
   req.onerror=()=>reject(req.error);
  };
 }));
}
try{
 await page.goto(root);await at('.hit').first().waitFor();
 await at('.ui-switch select').selectOption('en');
 await tab('Learn').click();
 await at('.course-feature').waitFor();
 await at('.learn-today b').first().filter({hasText:'/'}).waitFor();
 assert.equal(await at('.lesson-grid button').count(),6);
 await shot('learn');
 await at('.course-feature button').click();await word(1);
 assert.equal(await at('.word-title h3').innerText(),'会う');
 assert.equal(page.url(),url('#learn/N5/1'));
 await tab('English').click();
 await at('.lesson-example [lang=en]').waitFor();
 await shot('word');
 await tab('Add to review').click();await at('.word-actions [role=status]').waitFor();
 const original=await cards();assert.equal(original.length,1);
 const other=await context.newPage();await other.goto(page.url());await other.locator('.word-card').waitFor();
 await step();await word(2);
 await other.locator('.round-nav button').last().click();
 await other.locator('[role=alert]').filter({hasText:'Another tab'}).waitFor();
 await other.close();await page.bringToFront();
 await page.reload();await word(2);
 assert.equal(await at('.word-title h3').innerText(),'青');
 assert.equal(await at('.lesson-example [lang=zh]').count(),0);
 await tab('Chinese').click();
 await at('.lesson-example [lang=zh]').waitFor();
 await tab('English').click();
 // 青 sense 1 has an authored Chinese translation. Do not borrow the
 // English translation about a green traffic light from a different sense.
 assert.equal(await at('.lesson-example [lang=zh]').count(),0);
 assert.doesNotMatch(await at('.lesson-example').innerText(),/traffic light/i);
 await at('.word-actions .text-button').click();await at('.entryhead h2').waitFor();
 assert.equal(new URL(page.url()).searchParams.get('entry'),'1381380');
 await page.goBack();await word(2);
 await at('.lesson-view .section-head .text-button').click();
 await at('.course-feature button').filter({hasText:'Resume lesson'}).waitFor();
 await at('.offline-panel summary').click();
 await at('.offline-choice select').selectOption('N5');await tab('Download dictionary').click();
 await at('.offline-current strong').filter({hasText:'N5'}).waitFor();
 await at('.offline-actions .secondary').waitFor();
 await context.setOffline(true);await page.reload();
 await at('.course-feature button').filter({hasText:'Resume lesson'}).click();
 await word(2);await page.setViewportSize({width:390,height:844});
 await at('.lesson-view').evaluate(el=>el.scrollIntoView({block:'start'}));
 await shot('word-mobile');
 for(let i=2;i<=10;i++){await word(i);await step()}
 for(let i=1;i<=10;i++){
  const current=at('.step-head h2').filter({hasText:'Knowledge check · '+i+' / 10'});
  await current.waitFor();
  if(i===3){await page.reload();await current.waitFor()}
  if(i===1)await shot('check-mobile');
  const options=at('.answer-grid button');
  if(await options.count()){
   const index=i===1?(await options.allInnerTexts()).findIndex(text=>!text.includes('あう')):0;
   await options.nth(index).click();await at('.feedback').waitFor();await step();
  }else{
   await tab('Show reading and meaning').click();await tab('Practice again').click();
  }
 }
 await at('.lesson-complete').waitFor();
 const missed=await at('.lesson-report .miss').count();
 assert.ok(missed>=1);assert.equal(await at('.lesson-report button').count(),10);
 assert.deepEqual(await cards(),original);
 await page.setViewportSize({width:1100,height:950});
 await shot('results');
 await at('.lesson-complete .word-actions button').first().click();await at('.lesson-complete [role=status]').waitFor();
 const records=await cards();assert.equal(records.length,missed);
 assert.ok(records.every(r=>!r.reviews.length));
 assert.deepEqual(records.find(r=>r.key===original[0].key),original[0]);
 await at('.lesson-view .section-head .text-button').click();
 await at('[data-lesson="1"]').filter({hasText:'Best'}).waitFor();
 assert.match(await at('.course-feature h2').innerText(),/02/);
 await at('.lesson-backup summary').click();
 const download=page.waitForEvent('download');await tab('Export lessons').click();
 const bytes=readFileSync(await (await download).path());
 const backup=JSON.parse(bytes);
 assert.equal(backup.lessons[0].answers.length,10);assert.ok(!backup.cards);
 await context.setOffline(false);
 const fresh=await browser.newPage();
 await fresh.goto(url('#learn/N5'));await fresh.locator('.lesson-backup').waitFor();
 await fresh.locator('.ui-switch select').selectOption('en');
 await fresh.locator('.lesson-backup summary').click();
 await fresh.locator('.lesson-backup input').setInputFiles({name:'lesson.json',mimeType:'application/json',buffer:bytes});
 await fresh.locator('[data-confirm]').click();
 await fresh.locator('[data-lesson="1"]').filter({hasText:'Best'}).waitFor();
 await fresh.locator('.learn-today button').last().click();
 await fresh.locator('.practice-setup').waitFor();
 assert.equal(await fresh.locator('.practice-setup select').inputValue(),'N5');
 await fresh.close();
 await page.goto(url('#learn/N5/70'));
 await at('.step-head h2').filter({hasText:'1 / 2'}).waitFor();
 // Reconnecting does not change the current offline catalog mid-lesson.
 await at('.offline-panel summary').click();
 await tab('Reopen online dictionary').click();
 await at('.path-header button:enabled').filter({hasText:'N1'}).waitFor();
 await page.goto(url('#learn/N1'));await at('.course-feature').waitFor();
 await at('.learn-today button').last().click();
 await at('.practice-setup').waitFor();
 assert.equal(await at('.practice-setup select').inputValue(),'N1');
 await page.goBack();await at('.course-feature').waitFor();
 await at('.learn-today button').nth(1).click();await at('.day-chart').waitFor();
 assert.deepEqual(errors,[]);
 const result={lesson:'N5/1',words:10,offline:true,restored:true,staleTabRejected:true,existingHistoryPreserved:true,errors};
 writeFileSync(resolve(out,'learning-path.json'),JSON.stringify(result,null,2)+'\n');
 console.log(result);
}catch(error){
 console.log(page.url(),(await at('body').innerText()).slice(0,930),errors);
 await page.screenshot({path:resolve(out,'failure.png')});throw error;
}finally{await browser.close()}

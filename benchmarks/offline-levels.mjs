/** Install each level on the built site. Use disposable browser storage only. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [root,out]=process.argv.slice(2);
if(!root||!out)throw Error('Usage: offline-levels.mjs URL OUTPUT_DIRECTORY');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
const page=await context.newPage();
const at=s=>page.locator(s),btn=name=>page.getByRole('button',{name});
const errors=[],results=[],data=new URL('data/',root).href;
const manifest=await (await fetch(data+'manifest.json')).json();
const fit=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
const shot=name=>page.screenshot({path:resolve(out,name+'.png')});
const marker=()=>page.evaluate(async()=>await (await caches.match(new URL('./offline-version',location.href).href)).json());
mkdirSync(out,{recursive:true});
page.setDefaultTimeout(30000);
page.on('pageerror',e=>errors.push(e.message));
page.on('console',m=>{if(m.type()==='error'&&!m.location().url.endsWith('/api/manifest'))errors.push(m.text().slice(0,150))});
try{
 for(const level of ['N5','N4','N3','N2','N1']){
  console.log(level);await context.setOffline(false);
  await page.goto(root);
  await at('.hit').first().waitFor();
  await at('.ui-switch select').selectOption('en');
  await at('.offline-panel summary').click();
  const select=at('.offline-choice select');
  await select.selectOption(level);
  const action=btn('Download dictionary');
  await action.waitFor();
  await fit();
  if(level==='N5')await shot('choose-level');
  await action.click();
  await at('.offline-current strong').filter({hasText:level}).waitFor();
  await at('.offline-actions .secondary').waitFor();
  const saved=await marker();
  assert.equal(saved.level,level);
  assert.equal(saved.compact,true);
  assert.ok(saved.bytes>0&&saved.bytes<32*1024*1024);
  assert.equal(await page.evaluate(async()=>(await caches.keys()).filter(k=>k.includes(':catalog:')).length),results.length+1);
  assert.deepEqual(saved.packs.map(p=>p.level),[...results.map(r=>r.level),level]);
  if(level==='N5')await shot('saved-level');
  const rows=await (await fetch(data+manifest.version+'/levels/'+level+'.json')).json();
  await context.setOffline(true);
  await page.goto(root);
  await at('.hit').first().waitFor();
  await at('.offline-panel summary').filter({hasText:level}).waitFor();
  assert.equal(Number((await at('.summary-stats strong').first().innerText()).replaceAll(',','')),rows.length);
  assert.equal(await at('.level-grid button').count(),1);
  assert.equal(await at('.level-grid button').innerText(),level);
  await fit();
  const [id,form]=rows[Math.floor(rows.length/2)];
  await page.goto(new URL('?entry='+id,root).href);
  await at('.entryhead h2').waitFor();
  if(level==='N5'){
   for(const [word,mode] of [['猫','auto'],['猫','zh'],['cat','en']]){
    await page.goto(new URL('?q='+encodeURIComponent(word)+(mode==='auto'?'':'&meaning='+mode),root).href);
    await at('.hit strong').filter({hasText:'猫'}).first().waitFor();
   }
   await page.goto(new URL('?entry=1358280',root).href);
   await at('.entryhead h2').filter({hasText:'食べる'}).waitFor();
   await at('.language-buttons button').last().click();await at('.core-examples .example').first().waitFor();
   await at('.pitch-pattern').first().waitFor();
   await btn('Add to review').click();
   await at('.addcard [role=status]').filter({hasText:'Added to review'}).waitFor();
   await fit();
  }
  if(level==='N1'){
   await page.goto(new URL('?q='+encodeURIComponent('即使')+'&meaning=zh',root).href);
   await at('.hit strong').filter({hasText:'仮令'}).first().waitFor();
  }
  await page.goto(new URL('#learn',root).href);
  await at('.course-feature').waitFor();
  assert.equal(await at('.path-header button:enabled').count(),1);
  assert.equal(await at('.path-header button:enabled').innerText(),level);
  await at('.course-feature button').click();
  await at('.word-card .word-title').waitFor();await fit();
  await page.goto(new URL('#review',root).href);
  await at('.study-nav button').nth(1).click();
  assert.equal(await at('.practice-setup select').inputValue(),level);
  await at('.practice-modes button').nth(1).click();await btn('Start practice').click();
  await at('.gap-sentence').waitFor();await fit();
  results.push({level,entries:rows.length,bytes:saved.bytes,transfer:saved.downloaded,example:id,form});
 }
 await context.setOffline(false);
 await page.reload();
 await at('.study .metrics').waitFor();
 await at('.offline-panel summary').click();
 for(const level of ['N3','N1','N4','N2','N5']){
  const row=at('[data-pack='+level+']');
  await row.getByRole('button',{name:'Remove offline data'}).click();
  await row.getByRole('button',{name:'Confirm removal'}).click();
  await row.waitFor({state:'detached'});
  if(level==='N3'){
   const saved=await marker();
   assert.equal(saved.level,'N1');
   assert.deepEqual(saved.packs.map(p=>p.level),['N5','N4','N2','N1']);
  }
 }
 await btn('Download dictionary').waitFor();
 assert.equal(await at('.study .metrics strong').first().innerText(),'1');
 assert.equal(await page.evaluate(async()=>(await caches.keys()).filter(k=>k.includes(':catalog:')).length),0);
 assert.deepEqual(errors,[]);
 writeFileSync(resolve(out,'offline-levels.json'),JSON.stringify({results,errors},null,2)+'\n');
 console.log('Verified offline dictionaries, search, practice and study isolation',results);
}catch(error){
 console.log((await at('body').innerText()).slice(0,700),errors);await shot('offline-level-error');throw error;
}finally{await browser.close()}

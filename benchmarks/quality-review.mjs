/** Local release-catalog regression. Keep synthetic decisions in a temporary directory. */
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';

const [root,html,catalog,lock]=process.argv.slice(2);
if(!catalog)throw new Error('Usage: node benchmarks/quality-review.mjs URL HTML CATALOG [LOCK]');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const temp=mkdtempSync(resolve(tmpdir(),'jlpt-quality-review-'));
const page=await browser.newPage({viewport:{width:1280,height:900}});
const errors=[],requests=[];
page.on('pageerror',e=>errors.push(e.message));
page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
page.on('request',request=>{if(!request.url().startsWith('file:'))requests.push(request.url())});
const at=selector=>page.locator(selector);
const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
const selectTab=name=>page.getByRole('button',{name:new RegExp(name)}).click();
const upload=async json=>{
 await at('#file').setInputFiles({name:'test.json',mimeType:'application/json',buffer:Buffer.from(json)});
};
const exportFile=async()=>{
 const download=page.waitForEvent('download');
 await at('#export').click();
 const path=resolve(temp,'decisions.json');
 await (await download).saveAs(path);
 return JSON.parse(readFileSync(path,'utf8'));
};
try{
 await page.goto(pathToFileURL(resolve(html)).href);
 await fits();
 if(await at('#stage').count()&&await at('#stage').isVisible()){
  await at('#stage').selectOption('priority');
  assert.equal(await at('#list button').count(),13);
  await at('#query').fill('1177800');
  assert.match(await at('.assessment').innerText(),/Pending.*First pass[\s\S]+目が遠い[\s\S]+Automated assessment/);
  await at('#query').fill('');
  await selectTab('Pitch gaps');
  assert.equal(await at('#list button').count(),7);
  await at('#query').fill('1194480');
  assert.match(await at('.assessment').innerText(),/Seven spelling rows/);
  assert.equal(await at('#accents').inputValue(),'');
  await at('#query').fill('');
  await at('#stage').selectOption('');
  await selectTab('Example gaps');
 }
 await at('#level').selectOption('N1');
 await at('#query').fill('コゴラス');
 assert.match(await at('#info').innerText(),/1239000 · Sense 2/i);
 assert.ok(await at('.issue a').count());
 assert.equal(await at('#action option[value=accept]').count(),0);
 await at('#query').fill('1571470/2');
 assert.equal(await at('#list button').count(),0);
 await at('#query').fill('1239000');
 await at('#reviewer').fill('synthetic browser test');
 await at('#action').selectOption('defer');
 await at('#reason').fill('Fixture only. No editorial decision.');
 await at('[type=submit]').click();
 const file=await exportFile();
 assert.equal(file.decisions.length,1);
 assert.equal(file.decisions[0].key,'example/1239000/2');
 await page.reload();
 await upload(JSON.stringify(file));
 await page.getByText(/Imported 1 decisions/).waitFor();
 await at('#state').selectOption('saved');
 assert.equal(await at('#reason').inputValue(),file.decisions[0].reason);
 const record=file.decisions[0];
 for(const [patch,message] of [
  [{inventorySha256:'f'.repeat(64)},'inventory'],
  [{decisions:[{...record,evidenceHash:'bad'}]},'stale evidence'],
  [{decisions:[record,record]},'Duplicate decision'],
  [{decisions:[{...record,reason:'conflict'}]},'Conflicting decision'],
 ]){
  await upload(JSON.stringify({...file,...patch}));
  await at('#status').filter({hasText:message}).waitFor();
 }
 await upload(JSON.stringify(file).replace('"schema":1','"schema":1,"schema":1'));
 await at('#status').filter({hasText:'Duplicate JSON field'}).waitFor();
 assert.deepEqual(await exportFile(),file);
 await at('#state').selectOption('');
 await page.setViewportSize({width:390,height:844});
 await selectTab('Pitch gaps');
 await at('#pitchFilter').selectOption('scope');
 assert.match(await at('.issue').innerText(),/unverified[\s\S]*UniDic line \d+[\s\S]*Source accent \d/);
 assert.equal(await at('#accents').inputValue(),'');
 assert.equal(await at('#pronunciation').inputValue(),'');
 await fits();
 await at('#pitchFilter').selectOption('noPair');
 assert.match(await at('.issue').innerText(),/No matching pair/);
 await at('#action').selectOption('propose');
 await at('#pair').selectOption({index:1});
 await at('#reviewer').fill('fixture');
 await at('#source').fill('fixture');
 await at('#reason').fill('Must reject missing numbers');
 await at('#pronunciation').fill('いかにも');
 await at('#accents').fill('0,');
 await at('[type=submit]').click();
 assert.match(await at('#error').innerText(),/explicitly/);
 await fits();
 page.once('dialog',dialog=>dialog.accept());
 await at('[type=reset]').click();
 await selectTab('Learning notes');
 assert.ok(await at('#pitchFilter').isHidden());
 assert.match(await at('#info').innerText(),/AI-assisted, unreviewed/);
 await at('#next').click();
 assert.match(await at('#range').innerText(),/^26/);
 await fits();
 assert.deepEqual(requests,[]);

 await page.goto(new URL('?entry=1239000',root).href);
 const counter=at('.example-coverage strong');
 await counter.waitFor();
 assert.equal(await counter.innerText(),'1/2');
 await at('.example-coverage button').click();
 assert.equal(await page.evaluate(()=>document.activeElement.dataset.senseId),'2');
 for(const mode of ['en','ja','zh']){
  await at('.language-buttons button').nth({ja:0,zh:1,en:2}[mode]).click();
  const visible=await at('[data-sense-id]').count();
  const shown=await at('[data-sense-id]:has(.sense-examples)').count();
  assert.equal(await counter.innerText(),shown+'/'+visible);
  if(mode==='en'){
   await at('.example-coverage button').first().click();
   assert.equal(await at('.language-buttons button').first().getAttribute('aria-pressed'),'true');
  }
  await fits();
 }
 assert.deepEqual(errors,[]);
 await browser.close();
 const args=['-m','scripts.quality_review',catalog,'--check',resolve(temp,'decisions.json')];
 if(lock)args.push('--frozen-lock',lock);
 const summary=JSON.parse(execFileSync(process.env.PYTHON??'python3',args,{encoding:'utf8'}));
 assert.deepEqual(summary.localReview,{checked:1,pending:summary.tasks-1,decisions:{'example/defer':1},publicationChanges:0});
 console.log('Passed review import, conflicts, export validation, offline use, language counts and sense navigation.');
}finally{
 if(browser.isConnected())await browser.close();
 rmSync(temp,{recursive:true,force:true});
}

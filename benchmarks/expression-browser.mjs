/** Exercise the shipped sense UI using public dictionary IDs and a clean profile. */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,engine='chromium',mode='online']=process.argv.slice(2);
if(!root)throw Error('Usage: expression-browser.mjs URL [chromium|firefox|webkit] [online|full|retry]');
const playwright=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await playwright[engine].launch({headless:true});
const ctx=await browser.newContext({viewport:{width:1200,height:820}});
const page=await ctx.newPage();
page.setDefaultTimeout(35000);
const errors=[],writes=[];
ctx.on('weberror',e=>errors.push(e.error().name));
ctx.on('request',r=>{if(r.method()!=='GET')writes.push(r.method())});
const data=name=>readFileSync(new URL('../scripts/expression-examples/'+name,import.meta.url),'utf8');
const pairs=data('drafts.jsonl').trim().split('\n').map(line=>JSON.parse(line));
const warnings=JSON.parse(data('cautions.json'));
const at=selector=>page.locator(selector);
const section=id=>at('.detail [data-sense-id="'+id+'"]');
const go=async id=>{
 await page.goto(new URL('?entry='+id,root).href,{waitUntil:'domcontentloaded'});
 await at('.entryhead h2').waitFor();
};
let checks=0;
async function verify(id){
 const expected=pairs.filter(r=>r.id===id);
 await at('.detail [data-expression-example]').first().waitFor();
 assert.equal(await at('.detail [data-expression-example]').count(),expected.length);
 for(const r of expected){
  const example=section(r.sense).locator('[data-expression-example="'+r.sense+'"]');
  assert.equal(await example.getAttribute('data-target-hash'),r.targetHash);
  assert.equal(await example.getAttribute('data-review'),'unreviewed');
  assert.equal(await example.locator('.example [lang=ja]').textContent(),r.ja);
  assert.equal(await example.locator('.example [lang=zh]').textContent(),r.zh);
  assert.match(await example.locator('.expression-heading').textContent(),/未人工审校/);
  const warning=warnings.find(row=>row.id===id&&row.sense===r.sense);
  if(warning)assert.equal(await example.locator('.expression-caution span').textContent(),warning.reason);
  else assert.equal(await example.locator('.expression-caution').count(),0);
  checks++;
 }
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
}
try{
 if(mode==='full'){
  await page.goto(root);
  await at('.offline-panel summary').click();
  await at('.offline-choice select').selectOption('');
  await page.getByRole('button',{name:'下载词典',exact:true}).click();
  await at('.offline-current strong').filter({hasText:'完整词典'}).waitFor({timeout:480000});
  await at('.offline-actions .secondary').waitFor();
  await ctx.setOffline(true);
 }else if(mode==='retry'){
  let damaged=false;
  await ctx.route('**/expression-examples/*.json',route=>{
   if(damaged)return route.continue();
   damaged=true;return route.fulfill({contentType:'application/json',body:'[]'});
  });
  await go(2399890);
  await page.getByRole('button',{name:'重试',exact:true}).click();
  await verify(2399890);
  assert.ok(damaged);
 }
 await go(2399890);
 for(const name of ['日文优先','中文','英文']){
  await page.getByRole('button',{name,exact:true}).click();
  await verify(2399890);
 }
 await page.getByRole('button',{name:'中文',exact:true}).click();
 await go(1535180);
 await verify(1535180);
 assert.ok(await section(1).locator('.core-examples a').count());
 assert.equal(await section(1).locator('.expression-example').count(),0);
 for(const id of [2026630,1180830,1404640,2847320]){
  await page.setViewportSize({width:id===2026630?320:390,height:814});
  await go(id);
  await verify(id);
 }
 await page.setViewportSize({width:1250,height:850});
 await page.goto(new URL('?view=browse&kana=all&pos=expression',root).href);
 await at('.hit').first().waitFor();
 await at('.hit').filter({hasText:'ああしろこうしろ'}).first().click();
 await verify(2524390);
 await page.goto(root);
 await at('[data-context-toggle]').click();
 const field=at('#sentence-text');
 await field.fill('この話が父の耳に入る前に、自分で打ち明けよう。');
 await field.evaluate(el=>{
  const start=el.value.indexOf('耳に入る');
  el.setSelectionRange(start,start+4);
 });
 await at('[data-selected-lookup]').click();
 const linked=at('[data-context-id="2399890"]');
 await linked.locator('[data-expression-example="1"]').first().waitFor();
 assert.equal(await linked.locator('[data-evidence="example"]').count(),0);
 assert.equal(await linked.locator('[data-expression-example="1"] .example [lang=zh]').textContent(),
  pairs.find(r=>r.id===2399890&&r.sense===1).zh);
 assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
 console.log({engine,mode,checks,errors,writes});
}finally{await browser.close()}

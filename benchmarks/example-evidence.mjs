/** Built public UI with synthetic selections and a fresh browser. No API stubs. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [root,out,mode='current']=process.argv.slice(2);
if(!out||!['current','baseline','full'].includes(mode))throw Error('Usage: example-evidence.mjs URL OUT [baseline|full]');
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const ctx=await browser.newContext({viewport:{width:1150,height:880}});
const page=await ctx.newPage();
page.setDefaultTimeout(50000);
const at=s=>page.locator(s),button=name=>page.getByRole('button',{name,exact:true});
const baseline=mode==='baseline',full=mode==='full';
const levels=[['N5','バス',1098390],['N4','ステレオ',1070650],['N3','行けない',1000730],
 ['N2','うろうろ',1001060],['N1','きちっと',1003390]];
const rankings=[],examples=[],packs=[],errors=[];
const marker='LOCAL240PRIVACY';
let leaked=false,phase='startup';
function inspect(value){if(String(value).includes(marker))leaked=true}
ctx.on('request',r=>{inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()))});
page.on('console',m=>inspect(m.text()));
page.on('pageerror',e=>errors.push(e.name));
const lookup=async(text,span,name)=>{
 phase=name;
 const field=at('#sentence-text');
 await field.fill(text);
 await field.evaluate((el,word)=>{
  const i=el.value.indexOf(word);
  if(i<0)throw Error('Invalid synthetic span');
  el.setSelectionRange(i,i+word.length);
 },span);
 await at('[data-selected-lookup]').click();
 await at('[data-context-status]').waitFor();
};
const match=id=>at('[data-context-id="'+id+'"]').first();
const meaning=(container,n)=>container.locator('[data-meaning="'+n+'"]').first();
const capture=async name=>{
 const read=()=>at('.context-result').evaluateAll(nodes=>nodes.map(n=>({
  id:Number(n.dataset.contextId),reading:n.querySelector('h3').textContent,
  senses:[...n.querySelectorAll('[data-meaning]')].map(x=>Number(x.dataset.meaning)),
  clues:[...n.querySelectorAll('[data-evidence]')].map(x=>x.dataset.evidence)
 })));
 const before=await read();
 const status=await at('[data-context-status]').getAttribute('data-context-status');
 rankings.push({name,status,rows:before});
 return async()=>{
  assert.deepEqual(await read(),before,name);
  assert.equal(await at('[data-context-status]').getAttribute('data-context-status'),status);
 };
};
async function verify(container,id,sense){
 const box=meaning(container,sense);
 const supp=box.locator('[data-definition="jmdict_ja_supplement:'+id+':'+sense+'"]');
 await supp.waitFor();
 assert.equal(await supp.getAttribute('data-review'),'unreviewed');
 assert.match(await supp.locator('.example-badges').innerText(),/AI-assisted · no human review/);
 assert.match(await supp.innerText(),/Excluded from context ranking/);
 assert.ok((await supp.locator('[lang=ja]').first().innerText()).trim());
 assert.ok((await supp.locator('[lang=zh]').first().innerText()).trim());
 assert.equal(await supp.locator('.example-credit a').getAttribute('href'),'https://creativecommons.org/licenses/by-sa/4.0/');
 const source=await supp.getAttribute('data-source-hash'),note=await supp.getAttribute('data-note-hash');
 assert.match(source,/^[a-f0-9]{64}$/);assert.match(note,/^[a-f0-9]{64}$/);
 assert.equal(await box.locator('[data-review=reviewed]').count(),0);
 return {id,sense,source,note};
}
async function save(level){
 await at('.offline-panel summary').click();
 if(level)await at('.offline-choice select').selectOption(level);
 await button(level&&level!=='N5'?'Update dictionary':'Download dictionary').click();
 await at('.offline-current strong').filter({hasText:level||'Full dictionary'}).waitFor({timeout:full?480000:75000});
 await at('.offline-actions .secondary').waitFor();
 await ctx.setOffline(true);await page.reload();await at('[data-context-toggle]').waitFor();
}
const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
mkdirSync(out,{recursive:true});
try{
 await page.goto(root);await at('.ui-switch select').selectOption('en');
 await at('[data-context-toggle]').waitFor();
 if(full)await save('');
 await at('[data-context-toggle]').click();
 await lookup('料理の語彙が増えた。','語彙','both sources');
 const stable=await capture('both'),both=match(1271260);
 await both.locator('.context-example a').first().waitFor();
 if(!baseline){
  examples.push(await verify(both,1271260,1));
  assert.match(await both.locator('[data-example-source=core] .core-source').first().innerText(),/Original examples/);
  assert.match(await both.locator('.context-example a').first().getAttribute('href'),/\/123380$/);
  await fits();await both.screenshot({path:resolve(out,'example-both.png')});
  for(const [lang,label] of [['ja','人手未確認'],['zh','未人工审校'],['en','no human review']]){
   await at('.ui-switch select').selectOption(lang);
   assert.ok((await both.locator('.example-badges').first().innerText()).includes(label));
  }
 }else assert.equal(await both.locator('.supplement-examples').count(),0);
 await stable();
 await lookup(marker+'。先物でつなぐ。','つなぐ','supplement-only cue');
 const noClue=await capture('hedging'),hedge=match(1251900);
 await hedge.locator('details summary').first().click();
 if(!baseline){
  for(const sid of [5,6])examples.push(await verify(hedge,1251900,sid));
  assert.match(await meaning(hedge,5).locator('.paired-example [lang=ja]').first().innerText(),/先物/);
  assert.ok(!(await meaning(hedge,6).locator('.paired-example [lang=ja]').first().innerText()).includes('先物'));
  assert.equal(await meaning(hedge,5).locator('[data-evidence]').count(),0);
 }
 await noClue();
 assert.equal(await at('[data-context-status]').getAttribute('data-context-status'),'open');
 inspect(await page.evaluate(()=>JSON.stringify([location.href,history.state,{...localStorage},{...sessionStorage}])));
 await lookup('上手','上手','compare');
 const same=await capture('homographs');
 const variants=at('[data-context-id="1580400"]');
 const excluded=variants.filter({has:at('h3 span').filter({hasText:'うわて'})});
 const other=variants.filter({has:at('h3 span').filter({hasText:'かみて'})});
 if(!baseline){
  await excluded.scrollIntoViewIfNeeded();
  await excluded.locator('details summary').first().click();
  examples.push(await verify(excluded,1580400,5));
  assert.equal(await meaning(excluded,1).locator('[data-definition]').count(),0);
 }
 await other.locator('[data-context-compare]').click();
 const dialog=at('dialog[open]');
 await dialog.waitFor();
 if(!baseline){
  examples.push(await verify(dialog.locator('.comparison-entry').nth(1),1580400,1));
  assert.equal(await dialog.locator('[data-definition="jmdict_ja_supplement:1580400:1"] [data-example-reading]').innerText(),'上手（かみて）');
  await dialog.screenshot({path:resolve(out,'example-compare.png')});
  await page.setViewportSize({width:360,height:800});
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await page.setViewportSize({width:1150,height:880});
 }
 await page.keyboard.press('Escape');await same();
 await lookup('眼鏡をかけた。','かけた','core and rule');
 const unchanged=await capture('glasses');
 assert.equal(await at('.context-result').first().getAttribute('data-context-id'),'1207610');
 assert.equal(await at('.sense-evidence').first().getAttribute('data-meaning'),'3');
 if(!baseline){
  await match(1207610).locator('details summary').first().click();
  examples.push(await verify(match(1207610),1207610,13));
 }
 await unchanged();
 await lookup('凝らす','凝らす','unsupported sense');
 const unresolved=match(1239000);
 await unresolved.locator('details summary').first().click();
 if(!baseline){
  await at('[data-context-id="1239000"][data-example-layer=ready]').first().waitFor();
  assert.equal(await meaning(unresolved,2).locator('[data-definition],[data-example-source]').count(),0);
  await meaning(unresolved,2).locator('.no-example').waitFor();
 }
 if(!baseline){
  phase='shared gloss comparison';
  await page.goto(new URL('?entry=1271260',root).href);
  await at('[data-sense-id="1"] .related-words summary').first().click();
  await at('[data-compare-related="1417330"]').first().click();
  const shared=at('dialog[open]');
  await shared.waitFor();
  examples.push(await verify(shared.locator('.comparison-entry').first(),1271260,1));
  assert.equal(await shared.locator('[data-entry="1417330"]').count(),1);
  await shared.screenshot({path:resolve(out,'example-related.png')});
  await page.keyboard.press('Escape');
 }
 if(mode==='current')for(const [level,word,id] of levels){
  phase=level;await ctx.setOffline(false);await page.goto(root);await at('[data-context-toggle]').waitFor();
  await save(level);
  await at('[data-context-toggle]').click();await lookup(word,word,level);
  assert.ok((await at('[data-pack-scope]').innerText()).includes(level));
  const row=match(id);packs.push({level,...await verify(row,id,1)});
  if(level==='N5'){
   await page.setViewportSize({width:375,height:812});await fits();
   await row.screenshot({path:resolve(out,'example-mobile.png')});
   await page.setViewportSize({width:1150,height:880});
  }
 }
 assert.deepEqual(errors,[]);assert.equal(leaked,false);
 const result={root,mode,rankings,examples,packs,leaked,errors};
 writeFileSync(resolve(out,'example-evidence.json'),JSON.stringify(result,null,2)+'\n');
 console.log('Presentation checks passed',mode,examples.length,'example bindings,',packs.length,'level packs');
}catch(e){console.error('Failed at',phase);throw e}
finally{await browser.close()}

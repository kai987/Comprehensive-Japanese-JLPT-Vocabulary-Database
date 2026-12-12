import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {resolveLexical} from '../web/public/sdk/v1/lexical.mjs';
import {createVocabularyClient,DEFAULT_BASE} from '../web/public/sdk/v1/client.mjs';
import {readDictionaryRoute} from '../web/src/handoff.mjs';
const dir=resolve(process.argv[2]??'');
const registry=JSON.parse(await readFile(join(dir,'registry.json'),'utf8'));
const result={version:'1.8.9',catalog:registry.summary.catalog,sources:registry.summary.sources,checks:{},isolatedBrowser:true};
let browser,stage='published resolver bytes';
try{
 for(const f of ['lexical.mjs','lexical.d.mts','extension-data.mjs','context-data.mjs']){
  const response=await fetch(new URL('sdk/v1/'+f,DEFAULT_BASE),{cache:'no-store',signal:AbortSignal.timeout(30000)});
  assert.ok(response.ok,'Missing published SDK '+f);
  assert.equal(await response.text(),await readFile(new URL('../web/public/sdk/v1/'+f,import.meta.url),'utf8'),'Published resolver differs: '+f);
 }
 result.checks.publishedResolverBytes=true;
 const {chromium}=await import(pathToFileURL(resolve('consumer-it/node_modules/playwright/index.mjs')).href);
 browser=await chromium.launch({headless:true});
 const context=await browser.newContext({locale:'ja-JP',viewport:{width:1280,height:900}});
 const page=await context.newPage();page.setDefaultTimeout(60000);
 async function open(project,date,word,reading,scope){
  const row=registry.occurrences.find(x=>x.project===project&&x.date===date&&x.word===word&&x.reading===reading&&(!scope||x.scope===scope));
  assert.ok(row,'Missing historical source '+JSON.stringify([project,date,word,reading,scope]));
  const response=await page.goto(row.url,{waitUntil:'domcontentloaded',timeout:60000});assert.ok(response?.ok(),'Failed to load '+row.url);
  const boxes=page.locator('[data-shared-dictionary]');
  await boxes.first().waitFor({state:'attached'});
  const i=await boxes.evaluateAll((els,q)=>els.findIndex(x=>x.getAttribute('data-word')===q.word&&x.getAttribute('data-reading')===q.reading),{word,reading});
  assert.ok(i>=0,'Missing panel '+row.occurrenceKey);
  const box=boxes.nth(i);
  if(project==='it-daily')await box.locator('summary').click();else await box.getByRole('button',{name:'共通辞書で確認',exact:true}).click();
  return box;
 }
 async function link(box,id,form,reading){
  const a=box.locator('[data-review-handoff]');await a.waitFor({state:'visible'});
  const url=await a.getAttribute('href'),route=readDictionaryRoute(url);
  assert.equal(route.kind,'add');assert.equal(route.target.ent_seq,id);assert.equal(route.target.form,form);assert.equal(route.target.reading,reading);
 }
 async function association(box,relation){
  const el=box.locator('[data-lexical-association]');await el.waitFor({state:'visible'});assert.equal(await el.getAttribute('data-lexical-association'),relation);
 }
 // Both deployed projects changed their review selection. Verify the
 // historical pair against the live catalog, and exercise the same strict
 // suru-stem handoff on a review item still published by both consumers.
 stage='historical strict morphology';
 const snapshot=await createVocabularyClient({timeoutMs:30000}).openSnapshot();
 const historical=await resolveLexical(snapshot,{word:'検証する',reading:'けんしょうする'},{readingRole:'lemma'});
 assert.equal(historical.status,'morphology');
 assert.deepEqual(historical.candidates.map(c=>[c.id,c.form,c.reading,c.relation]),[[1257950,'検証','けんしょう','suru-stem']]);
 const original=await open('it-daily','2026-08-12','検証する','けんしょうする','new');
 await association(original,'suru-stem');await link(original,1257950,'検証','けんしょう');
 assert.equal(await original.getAttribute('data-reading'),'けんしょうする');
 result.checks.historicalMorphology=true;
 for(const project of ['it-daily','n1']){
  assert.ok(registry.occurrences.some(row=>row.project===project&&row.date==='2026-09-18'&&row.scope==='review'&&
   row.word==='検証する'&&row.reading==='けんしょうする'));
  stage=project+' strict morphology';
  let box=await open(project,'2026-12-06','派生する','はせいする','review');
  await association(box,'suru-stem');await link(box,1471150,'派生','はせい');
  assert.equal(await box.getAttribute('data-reading'),'はせいする');result.checks[project+'Morphology']=true;
  stage=project+' authored stem reading';
  box=await open(project,'2026-09-24','同期する','どうき','new');
  await association(box,'suru-stem-reading');await link(box,1452030,'同期','どうき');
  assert.ok((await box.innerText()).includes('どうきする'));assert.equal(await box.getAttribute('data-reading'),'どうき');result.checks[project+'ReadingAdaptation']=true;
  stage=project+' independent technical expression';
  box=await open(project,'2026-09-18','永続化','えいぞくか','new');
  const extension=box.locator('[data-lexical-extension]');await extension.waitFor({state:'visible'});assert.equal(await extension.getAttribute('data-lexical-extension'),'ext:m099');
  assert.ok((await extension.innerText()).includes('#1174230'));assert.ok((await extension.innerText()).includes('#2056760'));assert.equal(await box.locator('[data-review-handoff]').count(),0);result.checks[project+'IndependentExpression']=true;
  stage=project+' occurrence-specific contextual ambiguity';
  box=await open(project,'2026-10-22','まれ','まれ','new');
  const note=box.locator('[data-context-review]');await note.waitFor({state:'visible'});assert.equal(await note.getAttribute('data-context-review'),'1604280');
  await box.getByRole('button',{name:/#2839707/}).first().waitFor({state:'visible'});assert.equal(await box.locator('[data-review-handoff]').count(),0);
  await box.getByRole('button',{name:/#1604280/}).first().click();
  const a=box.locator('[data-review-handoff]');await a.waitFor({state:'visible'});const route=readDictionaryRoute(await a.getAttribute('href'));assert.equal(route.kind,'add');assert.equal(route.target.ent_seq,1604280);
  result.checks[project+'ContextRecommendationWithAlternatives']=true;
 }
 stage='IT observed surface reading';
 let box=await open('it-daily','2026-12-07','書き込む','かきこみます','reading');
 await association(box,'observed-verb-form');await link(box,1343730,'書き込む','かきこむ');
 assert.equal(await box.getAttribute('data-reading'),'かきこみます');assert.equal(await box.getAttribute('data-surface-form'),'書き込みます');result.checks.itSurfaceReadingPreserved=true;
 stage='IT homophone exclusion';
 box=await open('it-daily','2026-08-24','利用量','りようりょう','new');
 const ext=box.locator('[data-lexical-extension]');await ext.waitFor({state:'visible'});assert.equal(await ext.getAttribute('data-lexical-extension'),'ext:m180');
 assert.ok((await ext.innerText()).includes('#2254350'));assert.equal(await box.locator('[data-review-handoff]').count(),0);result.checks.itHomophoneNotMerged=true;
 assert.equal(Object.keys(result.checks).length,12);
 result.status='pass';console.log(JSON.stringify(result,null,2));
}catch(error){result.status='fail';result.stage=stage;result.error=String(error);console.error(JSON.stringify(result,null,2));throw error}
finally{await writeFile(join(dir,'lexical-live-smoke.json'),JSON.stringify(result,null,2)+'\n');if(browser)await browser.close()}

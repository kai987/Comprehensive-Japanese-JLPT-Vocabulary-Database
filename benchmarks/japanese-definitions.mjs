/** Actual sealed catalog and built UI; explicit failure cases inject sidecar faults. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [input,out]=process.argv.slice(2);
if(!input||!out)throw new Error('Usage: node benchmarks/japanese-definitions.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const root=new URL(input),base=new URL('data/',root);
const get=async path=>{const response=await fetch(new URL(path,base));assert.ok(response.ok,path);return Buffer.from(await response.arrayBuffer())};
const manifestBytes=await get('manifest.json'),inventory=JSON.parse((await get('catalog-integrity.json')).toString()),m=JSON.parse(manifestBytes.toString());
const proof=bytes=>({bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
assert.deepEqual(proof(manifestBytes),inventory.files['manifest.json']);assert.equal(m.japaneseIndex,1);assert.ok(m.entries>=200000);
async function source(path){const key=m.version+'/'+path,bytes=await get(key);assert.deepEqual(proof(bytes),inventory.files[key]);return JSON.parse(bytes.toString())}
const id=1279700,bucket=id%256,rows=await source('japanese/entries/'+bucket+'.json'),kamaeru=rows.find(row=>row.id===id);
assert.equal(kamaeru.definitions.length,7);assert.ok(kamaeru.definitions.every(d=>d.status==='supplement'&&d.method==='ai_assisted'&&d.reviewStatus==='unreviewed'));
assert.equal(m.japaneseLearning,1);
const learningPath=m.learningIndex===1?'learning/'+id%127+'.json':'japanese-learning.json';
const learningRows=await source('japanese-learning.json'),learning=learningRows.filter(row=>row.id===id);
assert.equal(learningRows.length,m.japaneseLearningNoteCount);assert.equal(new Set(learningRows.map(row=>row.id)).size,m.japaneseLearningEntryCount);
assert.ok(learning.length>0,'the selected project example must have learning supplements');
const sourceEntry=rows.find(row=>row.definitions.some(d=>d.status==='candidate')&&row.definitions.length<20);assert.ok(sourceEntry);
const known=new Set(rows.map(row=>row.id)),core=await source('entries/'+id%1024+'.json');
const missing=core.find(entry=>!known.has(entry.id)&&entry.senses.some(s=>s.glosses.length));assert.ok(missing);
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const context=await browser.newContext({viewport:{width:1400,height:1050}}),page=await context.newPage(),requests=[],errors=[];
page.on('request',r=>{if(r.url().includes('/data/'))requests.push(r.url())});page.on('pageerror',e=>errors.push(String(e)));
async function open(page,entry){const url=new URL(root);url.searchParams.set('entry',String(entry));await page.goto(url.href,{waitUntil:'domcontentloaded'});await page.locator('.entryhead h2').waitFor({timeout:60000});assert.ok((await page.locator('.entryhead .eyebrow').innerText()).includes('#'+entry))}
try{
 await open(page,id);
 assert.equal(await page.getByRole('button',{name:'日文优先',exact:true}).getAttribute('aria-pressed'),'true');
 assert.equal(await page.locator('[data-japanese-definition]').count(),7);
 const beforeRequests=requests.length,databases=await page.evaluate(async()=>await indexedDB.databases());
 for(const d of kamaeru.definitions){
  const target=page.locator(`.sense[data-sense-id="${d.sense}"] [data-japanese-definition][data-definition-key="${d.key}"]`);
  assert.equal(await target.count(),1);assert.ok((await target.innerText()).includes(d.text));
  const provenance=target.locator('[data-definition-source]');
  assert.equal(await provenance.getAttribute('open'),null,'definition sources start collapsed');
  await provenance.locator('summary').first().click();
  assert.ok((await provenance.innerText()).includes('未人工审校'),'full definition review status remains available in its own source disclosure');
 }
 assert.equal(await page.locator('[data-japanese-reference]').count(),0,'supplement must not be labelled as a dictionary quotation');
 assert.equal(await page.locator('[data-japanese-learning]').count(),learning.length);
 for(const note of learning){
  const parent=page.locator(`.sense[data-sense-id="${note.sense}"] [data-definition-key="${note.definitionKey}"]`),shown=parent.locator('[data-japanese-learning]');
  assert.equal(await shown.count(),1,'learning content belongs to its exact source definition');
  const usage=shown.locator('[data-learning-usage]'),summary=usage.locator('summary').first(),explanation=shown.locator('[data-learning-explanation]');
  assert.equal(await usage.getAttribute('open'),null,'learning details start collapsed');
  assert.equal(await summary.isVisible(),true);
  assert.ok((await summary.innerText()).includes('学习解读与用法'));assert.ok((await summary.innerText()).includes('AI辅助 · 未审校'));
  assert.equal(await explanation.isVisible(),false);
  await summary.click();
  assert.equal(await explanation.isVisible(),true);assert.equal(await explanation.innerText(),note.explanationZh);
  const expanded=await usage.innerText();
  assert.ok(expanded.includes('项目原创学习补充 · AI辅助 · 未审校'));
  assert.ok(expanded.includes(note.usageZh));assert.ok(expanded.includes(note.distinctionZh));
  for(const pair of note.collocations){assert.ok(expanded.includes(pair.ja));assert.ok(expanded.includes(pair.zh))}
  assert.equal(await usage.locator('details').count(),0,'learning content is readable after one expansion');
  const license=usage.locator('a').filter({hasText:'CC BY-SA 4.0'});
  assert.equal(await license.count(),1);assert.equal(await license.isVisible(),true);
  const translations=parent.locator('[data-learning-example-translation]');
  assert.deepEqual(await translations.allTextContents(),note.exampleTranslations.map(example=>example.zh));
 }
 await page.getByRole('button',{name:'中文',exact:true}).click();assert.equal(await page.locator('[data-japanese-definition]').count(),0);assert.ok(await page.locator('.sense .zh').count()>0);assert.equal(await page.locator('[data-japanese-learning]').count(),learning.length);
 for(const note of learning){
  const shown=page.locator(`.sense[data-sense-id="${note.sense}"] [data-japanese-learning]`),usage=shown.locator('[data-learning-usage]');
  assert.equal(await usage.getAttribute('open'),null,'language switching resets learning disclosures');
  assert.ok((await usage.locator('summary').first().innerText()).includes('AI辅助 · 未审校'));
  const translations=shown.locator('[data-learning-example-translation]');
  assert.deepEqual(await translations.allTextContents(),note.exampleTranslations.map(example=>example.zh));
  for(const translation of await translations.all())assert.equal(await translation.isVisible(),true,'Chinese examples stay visible with learning details collapsed');
 }
 await page.getByRole('button',{name:'英文',exact:true}).click();assert.equal(await page.locator('.sense .zh').count(),0);assert.equal(await page.locator('[data-japanese-learning]').count(),0);assert.ok((await page.locator('.sense[data-sense-id="1"] [data-original-gloss]').innerText()).includes('to set up'));
 await page.getByRole('button',{name:'日文优先',exact:true}).click();assert.equal(await page.locator('[data-japanese-definition]').count(),7);
 for(const usage of await page.locator('[data-learning-usage]').all())assert.equal(await usage.getAttribute('open'),null);
 assert.equal(requests.length,beforeRequests,'source/learning disclosures and language switching must not redownload sidecars');
 assert.deepEqual(await page.evaluate(async()=>await indexedDB.databases()),databases,'language preference must not create or replace study databases');
 await page.screenshot({path:resolve(out,'japanese-kamaeru-desktop.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(out,'japanese-kamaeru-mobile.png'),fullPage:true});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'mobile horizontal overflow');
 await open(page,sourceEntry.id);assert.ok(await page.locator('[data-japanese-reference]').count()>0);assert.equal(await page.locator('.sense [data-japanese-reference]').count(),0);
 assert.ok((await page.locator('[aria-label="日文辞典参考"]').innerText()).includes('待审校'));
 await open(page,missing.id);await page.locator('[data-japanese-missing]').waitFor();assert.ok(await page.locator('.sense [data-original-gloss]').count()>0);
 assert.equal(errors.length,0,errors.join('\n'));
 const fault=await browser.newContext(),faultPage=await fault.newPage();
 await fault.route('**/japanese/entries/*.json',route=>route.fulfill({status:503,body:'unavailable'}));
 await open(faultPage,id);assert.ok((await faultPage.locator('.detail > p.info[role="status"]').innerText()).includes('日文资料加载失败'));assert.ok(await faultPage.locator('.sense .zh').count()>0);assert.equal(await faultPage.locator('[data-japanese-definition]').count(),0);await fault.close();
 const original=await get(m.version+'/'+learningPath);
 assert.deepEqual(proof(original),inventory.files[m.version+'/'+learningPath]);
 const tampered=Buffer.from(original);
 // Change a single hash character without changing the body length or JSON type.
 const marker=Buffer.from('"contentHash":"'),offset=tampered.indexOf(marker);
 assert.ok(offset>=0);
 const at=offset+marker.length;
 tampered[at]=tampered[at]===48?49:48;
 for(const mode of ['http','checksum']){
  const learningFault=await browser.newContext(),learningPage=await learningFault.newPage(),learningRequests=[];
  learningPage.on('pageerror',error=>errors.push(String(error)));
  learningPage.on('request',request=>{if(request.url().includes('/data/'))learningRequests.push(request.url())});
  await learningFault.route('**/'+learningPath,route=>route.fulfill(mode==='http'?{status:503,body:'unavailable'}:{status:200,contentType:'application/json',body:tampered}));
  await open(learningPage,id);await learningPage.locator('[data-japanese-learning-error]').waitFor();
  assert.equal(await learningPage.locator('[data-japanese-definition]').count(),7);
  assert.ok(await learningPage.locator('[data-original-gloss]').count()>0);
  assert.equal(await learningPage.locator('[data-japanese-learning]').count(),0);
  const beforeRetry=learningRequests.length;
  await learningFault.unroute('**/'+learningPath);
  await learningPage.getByRole('button',{name:'重试学习补充',exact:true}).click();
  await learningPage.locator('[data-japanese-learning]').first().waitFor();
  assert.equal(await learningPage.locator('[data-japanese-definition]').count(),7);
  assert.equal(await learningPage.locator('[data-japanese-learning-error]').count(),0);
  assert.equal(learningRequests.slice(beforeRetry).filter(url=>url.endsWith('/'+learningPath)).length,1);
  assert.equal(learningRequests.slice(beforeRetry).some(url=>/\/japanese\//.test(url)),false,'learning retry must preserve cached successful Japanese');
  await learningFault.close();
 }
 assert.equal(errors.length,0,errors.join('\n'));
 const report={scope:'Built Chromium UI against the full sealed catalog; explicit HTTP and checksum fault cases intercept optional Japanese/learning sidecars.',catalog:{version:m.version,snapshot:m.snapshot,entries:m.entries,japaneseEntryCount:m.japaneseEntryCount,japaneseDefinitionCount:m.japaneseDefinitionCount,japaneseLearningEntryCount:m.japaneseLearningEntryCount,japaneseLearningNoteCount:m.japaneseLearningNoteCount},kamaeru:{id,supplements:7,learningNotes:learning.length,humanReviewed:0},referenceEntry:sourceEntry.id,missingEntry:missing.id,checks:['exact source-bound Japanese text','unreviewed provenance in independent source disclosures','collapsed learning details keep AI status visible','one learning expansion reveals explanation usage and license','language switching resets learning disclosures','Chinese examples stay visible outside collapsed learning details','three display languages','no requests during language switching','study database names and versions unchanged','mobile layout','references outside formal senses','missing fallback','optional-sidecar failure fallback','original learning notes and exact parent example translations','learning failure preserves Japanese and core','learning-only retry after HTTP and checksum faults'],browser:browser.version(),pageErrors:errors};
 writeFileSync(resolve(out,'japanese-definitions.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}catch(error){await page.screenshot({path:resolve(out,'japanese-definitions-failure.png'),fullPage:true}).catch(()=>{});throw error}
finally{await browser.close()}

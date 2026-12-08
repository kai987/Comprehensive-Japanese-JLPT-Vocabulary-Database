/** Actual sealed catalog and built UI; only the final failure case injects a fault. */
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
 for(const d of kamaeru.definitions){const target=page.locator(`.sense[data-sense-id="${d.sense}"] [data-japanese-definition]`);assert.ok((await target.innerText()).includes(d.text));assert.ok((await target.innerText()).includes('未人工审校'))}
 assert.equal(await page.locator('[data-japanese-reference]').count(),0,'supplement must not be labelled as a dictionary quotation');
 const beforeRequests=requests.length,databases=await page.evaluate(async()=>await indexedDB.databases());
 await page.getByRole('button',{name:'中文',exact:true}).click();assert.equal(await page.locator('[data-japanese-definition]').count(),0);assert.ok(await page.locator('.sense .zh').count()>0);
 await page.getByRole('button',{name:'英文',exact:true}).click();assert.equal(await page.locator('.sense .zh').count(),0);assert.ok((await page.locator('.sense[data-sense-id="1"] [data-original-gloss]').innerText()).includes('to set up'));
 await page.getByRole('button',{name:'日文优先',exact:true}).click();assert.equal(await page.locator('[data-japanese-definition]').count(),7);
 assert.equal(requests.length,beforeRequests,'language switching must not redownload sidecars');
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
 const report={scope:'Built Chromium UI against the full sealed catalog; final 503 fault case deliberately intercepts only the Japanese bucket.',catalog:{version:m.version,snapshot:m.snapshot,entries:m.entries,japaneseEntryCount:m.japaneseEntryCount,japaneseDefinitionCount:m.japaneseDefinitionCount},kamaeru:{id,supplements:7,humanReviewed:0},referenceEntry:sourceEntry.id,missingEntry:missing.id,checks:['exact source-bound Japanese text','unreviewed provenance','three display languages','no requests during language switching','study database names and versions unchanged','mobile layout','references outside formal senses','missing fallback','optional-sidecar failure fallback'],browser:browser.version(),pageErrors:errors};
 writeFileSync(resolve(out,'japanese-definitions.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}catch(error){await page.screenshot({path:resolve(out,'japanese-definitions-failure.png'),fullPage:true}).catch(()=>{});throw error}
finally{await browser.close()}

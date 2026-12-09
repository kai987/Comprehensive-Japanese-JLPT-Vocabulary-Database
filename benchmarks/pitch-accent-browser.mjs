/** Real built UI and sealed complete catalog; no invented successful accent data. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [input,out]=process.argv.slice(2);
if(!input||!out)throw new Error('Usage: node benchmarks/pitch-accent-browser.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const root=new URL(input),base=new URL('data/',root);
const get=async path=>{const response=await fetch(new URL(path,base));assert.ok(response.ok,path);return Buffer.from(await response.arrayBuffer())};
const manifestBytes=await get('manifest.json'),m=JSON.parse(manifestBytes),inventory=JSON.parse(await get('catalog-integrity.json'));
const proof=bytes=>({bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
assert.deepEqual(proof(manifestBytes),inventory.files['manifest.json']);assert.equal(m.pitchAccent,1);assert.ok(m.entries>=200000);
async function source(path){const key=m.version+'/'+path,bytes=await get(key);assert.deepEqual(proof(bytes),inventory.files[key]);return JSON.parse(bytes)}
const levels=['N1','N2','N3','N4','N5'];
const [accents,sources,...levelRows]=await Promise.all([source('pitch-accent.json'),source('pitch-accent-sources.json'),...levels.map(level=>source('levels/'+level+'.json'))]);
const ids=Object.fromEntries(levels.map((level,i)=>[level,new Set(levelRows[i].map(r=>r[0]))]));
assert.equal(accents.length,m.pitchAccentEntryCount);assert.equal(sources[0].version,'2025.12');
assert.deepEqual(sources[0].scope,levels);
const byId=new Map(accents.map(row=>[row.id,row])),coreCache=new Map();
async function entry(id){const bucket=id%1024;if(!coreCache.has(bucket))coreCache.set(bucket,await source('entries/'+bucket+'.json'));return coreCache.get(bucket).find(e=>e.id===id)}
const selected=[];
for(const level of levels){
 const row=accents.find(r=>ids[level].has(r.id)&&r.patterns.some(p=>p.accentTypes.length>1&&p.morae.length<=7));assert.ok(row);
 selected.push({level,row,entry:await entry(row.id)});
}
let pairSwitch;
for(const row of accents.filter(r=>r.patterns.length<8).slice(0,100)){
 const e=await entry(row.id),actual=new Set(e.forms.length?e.forms:e.readings);
 const missing=e.pairs.find(p=>actual.has(p.form)&&!row.patterns.some(q=>p.form===q.form&&p.reading===q.reading));
 if(missing){pairSwitch={row,entry:e,missing};break}
}
assert.ok(pairSwitch,'a real unrecorded spelling/reading is required');
const missingId=[...ids.N2].find(id=>!byId.has(id));assert.ok(missingId);
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const context=await browser.newContext({viewport:{width:1400,height:1000}}),page=await context.newPage(),errors=[],requests=[];
page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>{if(r.url().includes('/pitch-accent'))requests.push(r.url())});
async function open(p,id){const url=new URL(root);url.searchParams.set('entry',String(id));await p.goto(url.href,{waitUntil:'domcontentloaded'});await p.locator('.entryhead h2').waitFor({timeout:60000});assert.ok((await p.locator('.entryhead .eyebrow').innerText()).includes('#'+id));assert.ok(await p.title());assert.equal(await p.locator('vite-error-overlay').count(),0)}
try{
 for(const {level,row} of selected){
  await open(page,row.id);const section=page.getByRole('region',{name:'日语音调'});
  assert.equal(await section.getAttribute('data-pitch-status'),'available');
  const pattern=row.patterns.find(p=>p.accentTypes.length>1&&p.morae.length<=7),picker=page.getByRole('combobox',{name:'音调的表记与读音'});
  if(await picker.count())await picker.selectOption(JSON.stringify([pattern.form,pattern.reading]));
  const expected=row.patterns.filter(p=>p.form===pattern.form&&p.reading===pattern.reading);
  assert.equal(await section.locator('[data-pitch-pattern]').count(),expected.length);
  assert.deepEqual(await section.locator('[data-pitch-accent]').evaluateAll(nodes=>nodes.map(node=>Number(node.getAttribute('data-pitch-accent')))),expected.flatMap(p=>p.accentTypes),'every nucleus must retain the exact source order');
  for(const accent of pattern.accentTypes)assert.ok((await section.innerText()).includes('['+accent+']'));
  await page.getByRole('button',{name:'英文',exact:true}).click();assert.equal(await section.getAttribute('data-pitch-status'),'available');
  await section.locator('.pitch-source > summary').click();assert.ok((await section.innerText()).includes('BSD-3-Clause'));assert.ok((await section.innerText()).includes('National Institute for Japanese Language and Linguistics'));
  await page.screenshot({path:resolve(out,`pitch-${level.toLowerCase()}-desktop.png`),fullPage:true});
 }
 await open(page,pairSwitch.row.id);const picker=page.getByRole('combobox',{name:'音调的表记与读音'}),before=requests.length;
 await picker.selectOption(JSON.stringify([pairSwitch.missing.form,pairSwitch.missing.reading]));assert.ok(await page.locator('[data-pitch-missing]').isVisible());assert.equal(await page.locator('[data-pitch-pattern]').count(),0);
 const found=pairSwitch.row.patterns[0];await picker.selectOption(JSON.stringify([found.form,found.reading]));assert.ok(await page.locator('[data-pitch-pattern]').count()>0);assert.equal(requests.length,before,'pair selection must not refetch the shared accent file');
 await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'pitch causes horizontal page overflow');
 await page.screenshot({path:resolve(out,'pitch-pair-switch-mobile.png'),fullPage:true});
 await open(page,missingId);assert.equal(await page.locator('.pitch-section').getAttribute('data-pitch-status'),'missing');assert.ok(await page.locator('[data-pitch-missing]').isVisible());assert.ok(await page.locator('.sense').count()>0);
 const fault=await browser.newContext(),faultPage=await fault.newPage();faultPage.on('pageerror',e=>errors.push(String(e)));
 await fault.route('**/pitch-accent.json',route=>route.fulfill({status:503,body:'unavailable'}));
 await open(faultPage,selected[0].row.id);assert.equal(await faultPage.locator('.pitch-section').getAttribute('data-pitch-status'),'error');assert.ok(await faultPage.locator('.sense').count()>0);await fault.close();
 assert.equal(errors.length,0,errors.join('\n'));
 const report={scope:'Built Chromium UI with real SHA-verified full-catalog accents; one explicit HTTP failure interception.',catalog:{version:m.version,snapshot:m.snapshot,entries:m.entries,pitchAccentEntryCount:m.pitchAccentEntryCount,pitchAccentPatternCount:m.pitchAccentPatternCount,pitchAccentTargetCount:m.pitchAccentTargetCount},examples:selected.map(({level,row})=>({level,id:row.id})),pairSwitch:{id:pairSwitch.row.id,missing:pairSwitch.missing},missingId,browser:browser.version(),pageErrors:errors,checks:[...levels.map(level=>level+' real multiple accents'),'source order and exact pair selection','English mode preserves pronunciation data','visible source and BSD attribution','missing pair is not replaced by another reading','pair switching makes no new requests','390px responsive overflow check','missing entry preserves senses','accent failure preserves senses','no framework error overlay','no page runtime errors']};
 writeFileSync(resolve(out,'pitch-accent-browser.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}catch(error){await page.screenshot({path:resolve(out,'pitch-accent-failure.png'),fullPage:true}).catch(()=>{});throw error}
finally{await browser.close()}

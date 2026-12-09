/** Real published-format examples from the three newly completed JLPT levels. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [input,out]=process.argv.slice(2);
if(!input||!out)throw new Error('Usage: node benchmarks/jlpt-examples-browser.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const root=new URL(input),base=new URL('data/',root);
const get=async path=>{const r=await fetch(new URL(path,base));assert.ok(r.ok,path);return Buffer.from(await r.arrayBuffer())};
const manifestBytes=await get('manifest.json'),m=JSON.parse(manifestBytes),inventory=JSON.parse(await get('catalog-integrity.json'));
const proof=b=>({bytes:b.length,sha256:createHash('sha256').update(b).digest('hex')});
assert.deepEqual(proof(manifestBytes),inventory.files['manifest.json']);assert.equal(m.japaneseLearning,1);
async function source(path){const key=m.version+'/'+path,bytes=await get(key);assert.deepEqual(proof(bytes),inventory.files[key]);return JSON.parse(bytes)}
const levels=['N3','N4','N5'];
const [notes,...levelRows]=await Promise.all([source('japanese-learning.json'),...levels.map(level=>source('levels/'+level+'.json'))]);
assert.equal(notes.length,m.japaneseLearningNoteCount);
const targets=levels.map((level,i)=>{
 const ids=new Set(levelRows[i].map(r=>r[0]));
 const note=notes.find(row=>ids.has(row.id)&&row.exampleTranslations.length===1);
 assert.ok(note,'missing new bilingual learning layer for '+level);return {level,note};
});
const yuderu=notes.find(row=>row.id===1571470&&row.sense===2);
assert.ok(yuderu,'the independently confirmed historical sense of 茹でる must have an example');
targets.push({level:'N2',note:yuderu});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const context=await browser.newContext({viewport:{width:1400,height:1000}}),page=await context.newPage(),errors=[],checked=[];
page.on('pageerror',e=>errors.push(String(e)));
try{
 for(const {level,note} of targets){
  const url=new URL(root);url.searchParams.set('entry',String(note.id));
  await page.goto(url.href,{waitUntil:'domcontentloaded'});
  await page.locator('.entryhead h2').waitFor({timeout:60000});
  await page.getByRole('button',{name:'中文',exact:true}).click();
  const sense=page.locator('[data-sense-id="'+note.sense+'"]'),pair=note.exampleTranslations[0];
  await sense.getByText(pair.ja,{exact:true}).waitFor();await sense.getByText(pair.zh,{exact:true}).waitFor();
  assert.ok((await sense.innerText()).includes('AI辅助，未审校'));
  const pitch=page.getByRole('region',{name:'日语音调'});assert.ok(await pitch.isVisible());
  assert.ok(['available','missing'].includes(await pitch.getAttribute('data-pitch-status')));
  assert.equal(await page.locator('vite-error-overlay').count(),0);
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'new example causes horizontal overflow');
  await page.screenshot({path:resolve(out,`examples-${level.toLowerCase()}-${note.id}-mobile.png`),fullPage:true});
  checked.push({level,id:note.id,sense:note.sense,exampleJa:pair.ja,exampleZh:pair.zh,contentHash:note.contentHash});
  await page.setViewportSize({width:1400,height:1000});
 }
 assert.equal(errors.length,0,errors.join('\n'));
 const report={scope:'Real sealed full catalog and built Chromium UI; all three new levels plus the confirmed 茹でる sense.',
  catalog:{version:m.version,snapshot:m.snapshot,learningNotes:m.japaneseLearningNoteCount,pitchTargets:m.pitchAccentTargetCount},
  browser:browser.version(),checked,pageErrors:errors,
  checks:['N3 exact-sense Japanese and Chinese example','N4 exact-sense Japanese and Chinese example','N5 exact-sense Japanese and Chinese example','confirmed 茹でる historical sense','AI/unreviewed status retained','pitch and examples coexist','390px responsive layout','no framework overlay or runtime error']};
 writeFileSync(resolve(out,'jlpt-examples-browser.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}catch(error){await page.screenshot({path:resolve(out,'jlpt-examples-failure.png'),fullPage:true}).catch(()=>{});throw error}
finally{await browser.close()}

/** Run with an isolated browser context and the built public catalog.
 * Usage: node benchmarks/offline-library.mjs URL OUTPUT [chromium|webkit|firefox]
 */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,out,engine='chromium']=process.argv.slice(2);
if(!root||!out)throw Error('Expected the site URL and report directory');
const playwright=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await playwright[engine].launch({headless:true,
 executablePath:engine==='chromium'?process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:undefined});
mkdirSync(out,{recursive:true});
const context=await browser.newContext({hasTouch:true,viewport:{width:390,height:844},permissions:[]});
const page=await context.newPage();
const at=s=>page.locator(s),row=level=>at('[data-pack="'+level+'"]');
const btn=(name,locator=page)=>locator.getByRole('button',{name,exact:true});
const panel=()=>at('.offline-panel summary').click();
const marker=()=>page.evaluate(async()=> (await caches.match(new URL('./offline-version',location.href))).json());
const levels=['N5','N4','N3','N2','N1'];
const errors=[],widths=[],startup=[],switches=[],checks=[];
const report={engine,browser:browser.version(),root,emulatedTouch:true,widths,startup,switches,checks,errors};
const shot=name=>page.screenshot({path:resolve(out,'library-'+engine+'-'+name+'.png')});
page.setDefaultTimeout(60000);
page.on('pageerror',e=>errors.push(e.name));
async function fit(selector){
 const metrics=await page.evaluate(selector=>{
  const rects=Array.from(document.querySelectorAll(selector)).filter(el=>el.getClientRects().length)
   .map(el=>el.getBoundingClientRect());
  const body=document.querySelector('.offline-body'),bounds=body.getBoundingClientRect();
  return {width:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
   fits:!bounds.width||bounds.left>=0&&bounds.right<=innerWidth+1&&body.scrollWidth<=body.clientWidth+1,
   count:rects.length,minWidth:Math.min(...rects.map(r=>r.width)),minHeight:Math.min(...rects.map(r=>r.height))};
 },selector);
 assert.ok(metrics.overflow<=1&&metrics.fits&&metrics.count>0&&metrics.minWidth>=44&&metrics.minHeight>=44,JSON.stringify(metrics));
 return metrics;
}
async function open(level){
 await panel();
 const use=btn('Open offline',row(level));
 await Promise.all([page.waitForEvent('framenavigated'),use.click()]);
 await at('.hit').first().waitFor();
 assert.equal(await at('.level-grid button').count(),1);
 assert.equal(await at('.level-grid button').innerText(),level);
 assert.equal((await marker()).level,level);
 switches.push(level);
}
async function install(level){
 await at('.offline-choice select').selectOption(level);
 await btn('Download dictionary').click();
 await at('.offline-current strong').filter({hasText:level}).waitFor({timeout:180000});
 await at('.offline-actions .secondary').waitFor();
}
try{
 await page.goto(root);await at('.hit').first().waitFor();
 await at('.ui-switch select').selectOption('en');
 await panel();
 assert.equal(await page.evaluate(async()=> (await caches.keys()).some(k=>k.includes(':catalog:'))),false);
 for(const level of levels){
  await install(level);
  assert.deepEqual((await marker()).packs.map(p=>p.level),levels.slice(0,levels.indexOf(level)+1));
 }
 checks.push('Five independent packs');
 for(const width of [320,375,390,430,768]){
  await page.setViewportSize({width,height:844});
  const data=await fit('.header-controls select,.offline-panel summary,.offline-body button,.offline-choice select,.tabs button');
  widths.push(data);
  if(width===320||width===768)await shot(width);
 }
 await page.setViewportSize({width:390,height:844});
 await context.setOffline(true);
 for(const level of levels){
  const start=performance.now();
  // A new document, with a registered worker and warm browser process.
  await page.goto(root,{waitUntil:'domcontentloaded'});await at('.hit').first().waitFor();
  const elapsed=Math.round(performance.now()-start);
  const from=(await marker()).level;
  startup.push({from,ms:elapsed,within3000:elapsed<=3000});
  await open(level);
 }
 assert.deepEqual(switches,levels);
 await panel();await btn('Verify',row('N4')).click();
 await row('N4').locator('[data-inspection]').filter({hasText:'Files verified'}).waitFor();
 await btn('Remove offline data',row('N4')).click();
 await btn('Confirm removal',row('N4')).click();
 await row('N4').waitFor({state:'detached'});
 const state=await marker();
 assert.equal(state.level,'N1');assert.deepEqual(state.packs.map(p=>p.level),['N5','N3','N2','N1']);
 checks.push('Offline verification and selective removal');
 await panel();await open('N5');
 await page.goto(root+'#review/exam');await at('.exam-config').waitFor();await btn('Start set').click();
 await at('.exam-question').waitFor();
 for(const data of widths){
  await page.setViewportSize({width:data.width,height:844});
  data.exam=await fit('.exam .answer-grid button,.exam-tools button,.exam-map button,.exam .round-nav button');
 }
 await btn('Flag question').click();await at('.answer-grid button').first().click();
 await page.reload();await btn('Remove flag').waitFor();
 assert.equal(await at('.answer-grid [aria-pressed=true]').count(),1);
 checks.push('Offline exam answer and flag after reload');
 // Inject absence of speech support for one offline navigation. Never
 // request microphone access or attempt synthesis in this test.
 await page.addInitScript(()=>Object.defineProperty(window,'speechSynthesis',{value:undefined}));
 await page.goto(root+'#review');await page.reload();await btn('Practice').click();
 await at('.practice-modes button').filter({hasText:'Dictation and shadowing'}).click();
 await btn('Start practice').click();await at('[data-audio-source=unavailable]').waitFor();
 assert.equal(await btn('Play sentence').count(),0);
 await btn('Reveal transcript and repeat').click();await at('[data-transcript]').waitFor();
 assert.equal(await at('.feedback').count(),0);
 for(const data of widths){
  await page.setViewportSize({width:data.width,height:844});
  data.transcript=await fit('.dictation-answer button,.pitch-contour button');
 }
 checks.push('Offline transcript route with synthesis unavailable and no scored response');
 assert.deepEqual(errors,[]);
 report.entry=await at('script[type=module]').getAttribute('src');
 writeFileSync(resolve(out,'offline-library-'+engine+'.json'),JSON.stringify(report,null,2)+'\n');
 console.log(engine,report.browser,checks,startup);
}catch(e){
 console.error(engine,checks,switches,errors,await at('.offline-body').textContent({timeout:1000}).catch(()=>''));
 await shot('failure').catch(()=>{});throw e;
}finally{await browser.close()}

import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,out,flag]=process.argv.slice(2);
const requireSupplement=['--require-supplement','--require-revision'].includes(flag);
const {chromium}=await import(pathToFileURL(resolve('consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1400,height:1050}}),page=await context.newPage(),errors=[];
page.on('pageerror',e=>errors.push(String(e)));
async function open(id,word){
 await page.goto(root+'?entry='+id,{waitUntil:'domcontentloaded'});
 await page.locator('.entryhead h2').waitFor({timeout:60000});
 assert.equal(await page.locator('.entryhead h2').innerText(),word);
}
try{
 await open(1575660,'愛想');
 const old=page.locator('.sense[data-sense-id="1"] .zh').first();await old.waitFor();
 const font=await old.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color}));
 await page.screenshot({path:resolve(out,'aligned-desktop.png'),fullPage:true});
 await open(1400800,'相');
 const refs=page.locator('[data-chinese-reference]');await refs.first().waitFor();
 const candidate=page.locator('.sense[data-sense-id="1"] [data-chinese-candidate]');
 if(flag==='--require-candidate')assert.equal(await candidate.count(),1);
 const reference=(await candidate.count())?candidate:refs.first();
 assert.ok((await reference.innerText()).includes('互；相；共；同'));
 assert.equal(await page.locator('.info[data-chinese-reference]').count(),0);
 assert.deepEqual(await reference.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color})),font);
 assert.ok(await reference.evaluate(e=>{const title=e.closest('.detail').querySelector('.section-title');return Boolean(title.compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING)}));
 if(await candidate.count()){
  assert.ok(await candidate.evaluate(e=>{const gloss=e.closest('.sense').querySelector('[data-original-gloss]');return Boolean(e.compareDocumentPosition(gloss)&Node.DOCUMENT_POSITION_FOLLOWING)}));
  assert.equal(await page.locator('.sense[data-sense-id="2"] [data-chinese-reference]').count(),0);
  assert.ok((await candidate.innerText()).includes('待审校'));
 }
 if(requireSupplement){
  const supplement=page.locator('.sense[data-sense-id="2"] [data-chinese-supplement]');await supplement.waitFor();
  assert.equal(await supplement.count(),1);assert.ok((await supplement.innerText()).includes('增添庄重、郑重或正式的语气'));
  assert.ok((await supplement.innerText()).includes('JMdict 补充译文 · AI 辅助 · 待审校'));
  assert.deepEqual(await supplement.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color})),font);
  assert.ok(await supplement.evaluate(e=>Boolean(e.compareDocumentPosition(e.closest('.sense').querySelector('[data-original-gloss]'))&Node.DOCUMENT_POSITION_FOLLOWING)));
  const first=page.locator('.sense[data-sense-id="1"] [data-chinese-supplement]');await first.waitFor();
  assert.equal(await first.count(),1);assert.ok((await first.innerText()).includes('相互；共同；彼此；同等地'));
  assert.deepEqual(await first.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color})),font);
  assert.ok(await first.evaluate(e=>Boolean(e.compareDocumentPosition(e.closest('.sense').querySelector('[data-original-gloss]'))&Node.DOCUMENT_POSITION_FOLLOWING)));
  assert.equal(await candidate.count(),0);
  assert.equal(await page.locator('[data-unassigned-references] [data-chinese-reference]').count(),1);
 }
 assert.ok((await page.locator('.detail').innerText()).includes('正式、郑重用语'));
 await page.screenshot({path:resolve(out,'reference-desktop.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});
 await page.locator('[data-chinese-reference]').first().scrollIntoViewIfNeeded();
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 await page.screenshot({path:resolve(out,'reference-mobile.png'),fullPage:true});
 assert.deepEqual(errors,[]);
 const report={supplement_in_sense_1:requireSupplement,supplement_in_sense_2:requireSupplement,url:page.url(),candidate_in_sense_1:!!(await candidate.count()),same_typography_as_aligned:font,reference_after_section_heading:true,reference_before_english:!!(await candidate.count()),no_top_reference_panel:true,no_reference_in_sense_2:true,mobile_no_overflow:true,pageErrors:errors};
 if(flag==='--require-revision'){
  await open(1245370,'虚しい・空しい');
  const revised=page.locator('.sense[data-sense-id="3"] [data-chinese-revision]');await revised.waitFor();
  assert.ok((await revised.innerText()).includes('无生命的；已死去的'));
  assert.ok((await revised.innerText()).includes('修订译文 · AI 辅助 · 待审校'));
  const original=page.locator('.sense[data-sense-id="3"] [data-original-chinese]');
  await original.locator('summary').click();
  assert.ok((await original.innerText()).includes('了无生气的；毫无生机的'));
  assert.ok((await original.innerText()).includes('核查资料'));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'revision-mobile.png'),fullPage:true});
  await page.setViewportSize({width:1400,height:1050});
  assert.deepEqual(await revised.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color})),font);
  await page.screenshot({path:resolve(out,'revision-desktop.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  Object.assign(report,{revision_in_sense_3:true,original_chinese_expandable:true,revision_mobile_no_overflow:true,revision_url:page.url()});
 }
 writeFileSync(resolve(out,'chinese-reference-layout.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}finally{await browser.close()}

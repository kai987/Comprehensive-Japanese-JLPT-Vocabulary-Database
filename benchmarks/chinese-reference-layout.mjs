import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [root,out,...flags]=process.argv.slice(2);
const requires=name=>flags.includes(name);
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const context=await browser.newContext({viewport:{width:1400,height:1050}}),page=await context.newPage(),errors=[];
page.on('pageerror',e=>errors.push(String(e)));
async function open(id,word){
 await page.goto(root+'?entry='+id,{waitUntil:'domcontentloaded'});
 await page.locator('.entryhead h2').waitFor({timeout:60000});
 assert.equal(await page.locator('.entryhead h2').innerText(),word);
 // Compare equivalent primary Chinese meanings. Japanese mode intentionally
 // gives the Chinese reference less emphasis when an assigned Japanese exists.
 await page.getByRole('button',{name:'中文',exact:true}).click();
}
try{
 await open(1575660,'愛想');
 const old=page.locator('.sense[data-sense-id="1"] .zh').first();await old.waitFor();
 const font=await old.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color}));
 await page.setViewportSize({width:390,height:844});
 const mobileFont=await old.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color}));
 const primaryFonts=new Map([[1400,font],[390,mobileFont]]);
 await page.setViewportSize({width:1400,height:1050});
 await page.screenshot({path:resolve(out,'aligned-desktop.png'),fullPage:true});
 await open(1400800,'相');
 const refs=page.locator('[data-chinese-reference]');await refs.first().waitFor();
 const candidate=page.locator('.sense[data-sense-id="1"] [data-chinese-candidate]');
 if(requires('--require-candidate'))assert.equal(await candidate.count(),1);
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
 if(requires('--require-supplement')){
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
 const report={supplement_in_sense_1:requires('--require-supplement'),supplement_in_sense_2:requires('--require-supplement'),url:page.url(),candidate_in_sense_1:!!(await candidate.count()),same_typography_as_aligned:font,reference_after_section_heading:true,reference_before_english:!!(await candidate.count()),no_top_reference_panel:true,no_reference_in_sense_2:true,mobile_no_overflow:true,pageErrors:errors};
 if(requires('--require-corrections')){
  await open(1325680,'主人公');
  const revised=page.locator('.sense[data-sense-id="1"] .zh').first();await revised.waitFor();
  const text=await revised.innerText();assert.ok(text.includes('男主角'));assert.ok(!text.includes('英雄'));
  assert.ok(text.includes('AI复核修订，未人工审校'));
  await page.screenshot({path:resolve(out,'revised-aligned-mobile.png'),fullPage:true});
  await open(1348370,'小数');
  const revisedRef=page.locator('[data-chinese-reference]').filter({hasText:'AI复核修订'});await revisedRef.first().waitFor();
  const refText=await revisedRef.innerText();assert.ok(refText.includes('小数'));assert.ok(!refText.includes('分数'));assert.ok(refText.includes('待审校')||refText.includes('未人工审校'));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'revised-reference-mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  report.corrections={aligned_entry:1325680,reference_entry:1348370,revised_glosses:true,ai_unreviewed_labels:true,mobile_no_overflow:true};
 }
 if(requires('--require-matching')){
  const checks=[];
  async function candidateAt(sense,method,meaning,label){
   const row=page.locator(`.sense[data-sense-id="${sense}"] [data-chinese-candidate][data-candidate-method="${method}"]`);
   await row.waitFor();assert.equal(await row.count(),1);
   const text=await row.innerText();assert.ok(text.includes(meaning));assert.ok(text.includes(label));
   assert.deepEqual(await row.evaluate(e=>({fontSize:getComputedStyle(e).fontSize,fontWeight:getComputedStyle(e).fontWeight,color:getComputedStyle(e).color})),primaryFonts.get(page.viewportSize().width));
   assert.ok(await row.evaluate(e=>Boolean(e.compareDocumentPosition(e.closest('.sense').querySelector('[data-original-gloss]'))&Node.DOCUMENT_POSITION_FOLLOWING)));
   return row;
  }
  await page.setViewportSize({width:1400,height:1050});
  await open(1004690,'この間・此の間');
  const restricted=await candidateAt(2,'restricted_exact','与此同时；在此期间','限定用法待审校');
  const scope=page.locator('.sense[data-sense-id="2"] [data-sense-restrictions]');
  assert.ok((await scope.innerText()).includes('读音 このかん'));
  assert.equal(await page.locator('.sense[data-sense-id="1"] [data-chinese-candidate]').count(),0);
  await page.screenshot({path:resolve(out,'restricted-candidate-desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await restricted.scrollIntoViewIfNeeded();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'restricted-candidate-mobile.png'),fullPage:true});
  checks.push({entry:1004690,sense:2,method:'restricted_exact',scope_visible:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await open(1004780,'こら');
  await candidateAt(1,'notes_equal','训斥、责备','用法说明一致，待审校');
  await candidateAt(2,'notes_equal','招呼人','用法说明一致，待审校');
  assert.equal(await page.locator('[data-unassigned-references]').count(),0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'notes-candidates-mobile.png'),fullPage:true});
  checks.push({entry:1004780,senses:[1,2],method:'notes_equal',distinct_notes_preserved:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await open(1276110,'口紅');
  await candidateAt(1,'metadata_review','口红','英文释义一致，词性／用法标记待审校');
  assert.equal(await page.locator('[data-unassigned-references]').count(),0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'metadata-candidate-mobile.png'),fullPage:true});
  checks.push({entry:1276110,sense:1,method:'metadata_review',review_label_visible:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await open(1424270,'中国・中國');
  await candidateAt(2,'metadata_review','中国地区（本州西部地区','英文释义一致，词性／用法标记待审校');
  assert.equal(await page.locator('.sense[data-sense-id="1"] [data-chinese-candidate]').count(),0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'metadata-region-mobile.png'),fullPage:true});
  checks.push({entry:1424270,sense:2,method:'metadata_review',region_not_country:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await page.setViewportSize({width:1400,height:1050});
  await open(1143850,'ルームサービス');
  const spelling=await candidateAt(1,'spelling_review','客房服务','英文拼写形式对应，待审校');
  assert.equal(await page.locator('[data-unassigned-references]').count(),0);
  await page.screenshot({path:resolve(out,'spelling-candidate-desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await spelling.scrollIntoViewIfNeeded();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'spelling-candidate-mobile.png'),fullPage:true});
  checks.push({entry:1143850,sense:1,method:'spelling_review',review_label_visible:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await open(1104090,'ヒューマンインタフェース');
  await candidateAt(1,'spelling_review','人机界面','英文拼写形式对应，待审校');
  checks.push({entry:1104090,sense:1,method:'spelling_review',unchanged_anchor_preserved:true});

  await open(5743419,'孫子の兵法');
  await candidateAt(1,'spelling_review','《孙子兵法》','英文拼写形式对应，待审校');
  const original=page.locator('.sense[data-sense-id="1"] [data-original-gloss]');
  const disclosure=page.locator('.sense[data-sense-id="1"] .original-definition');
  // Japanese/Chinese display keeps the English original behind a disclosure.
  if(await disclosure.count()&&await disclosure.getAttribute('open')===null)await disclosure.locator('summary').click();
  await original.waitFor({state:'visible'});
  assert.ok((await original.innerText()).includes('ca. 5th century BCE'));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:resolve(out,'spelling-date-mobile.png'),fullPage:true});
  checks.push({entry:5743419,sense:1,method:'spelling_review',century_and_era_preserved:true,same_typography:true,before_english:true,mobile_no_overflow:true});

  await open(1597790,'付き合う・つき合う・付きあう・付合う');
  assert.equal(await page.locator('[data-chinese-candidate]').count(),0);
  const split=page.locator('[data-unassigned-references] [data-chinese-reference]');await split.first().waitFor();
  assert.equal(await split.count(),2);assert.ok((await split.first().innerText()).includes('谈恋爱'));
  await page.screenshot({path:resolve(out,'split-sense-references-mobile.png'),fullPage:true});
  checks.push({entry:1597790,split_senses_stay_unassigned:true});

  await open(1339160,'出し・出汁');
  assert.equal(await page.locator('.sense[data-sense-id="2"] [data-chinese-candidate]').count(),0);
  assert.equal(await page.locator('[data-unassigned-references] [data-chinese-reference]').filter({hasText:'幌子'}).count(),1);
  checks.push({entry:1339160,incompatible_restricted_pair_stays_unassigned:true});

  await open(1251750,'継ぐ・嗣ぐ・続ぐ・襲ぐ');
  for(const sense of [2,3,4]){
   assert.equal(await page.locator(`.sense[data-sense-id="${sense}"] [data-chinese-candidate]`).count(),0);
   assert.equal(await page.locator(`.sense[data-sense-id="${sense}"] [data-chinese-supplement]`).count(),1);
  }
  assert.ok(await page.locator('[data-unassigned-references] [data-chinese-reference]').count()>=3);
  checks.push({entry:1251750,supplement_priority_preserved:true});
  assert.deepEqual(errors,[]);report.matching={checks,pageErrors:errors};
 }
 writeFileSync(resolve(out,'chinese-reference-layout.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}finally{await browser.close()}

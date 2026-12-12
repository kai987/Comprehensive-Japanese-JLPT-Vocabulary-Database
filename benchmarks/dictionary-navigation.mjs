/** Real-browser navigation checks against the built UI and a deterministic API fixture. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {dirname,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {learningFixtureEntry} from '../web/tests/fixtures/japanese-learning.mjs';
const [base='http://127.0.0.1:8765/',output='dictionary-navigation.json']=process.argv.slice(2);
mkdirSync(dirname(resolve(output)),{recursive:true});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const snapshot='a'.repeat(64),version='b'.repeat(20);
const entries=new Map([[1,'紙','かみ','paper'],[2,'火','ひ','fire']].map(([id,form,reading,text])=>[id,
 {id,forms:[form],readings:[reading],pairs:[{form,reading}],senses:[{id:1,pos:['n'],restrictions:[],notes:[],glosses:[{lang:'eng',kind:null,text}]}]}]));
// Synthetic presentation cases, distinct from the sealed-catalog acceptance.
const readability={id:3,forms:['表示試験'],readings:['ひょうじしけん'],pairs:[{form:'表示試験',reading:'ひょうじしけん'}],
 senses:[1,2,3,4,5].map(id=>({id,pos:['n'],restrictions:[],notes:[],glosses:id===2?[{lang:'eng',kind:null,text:'readable definition'}]:[]})),
 translations:[{master_sense:4,glosses:[{text:'仅中文测试说明'}],review_status:'source_unreviewed'}],
 examples:[{sense:3,ja:'例文だけを表示する。',en:'Display the example.',source_type:'fixture',source_id:'1',target:''}],
 japaneseStatus:'available',japaneseDefinitions:[],japaneseSources:[]};
for(const [status,count] of [['reference',14],['candidate',13]])for(let i=1;i<=count;i++)readability.japaneseDefinitions.push({
 key:status+':'+i,source:'wordnet',sourceEntry:'fixture',sourceSense:String(i),pairs:readability.pairs,
 text:'表示試験用の説明 '+status+' '+i,examples:[],status,reviewStatus:'unreviewed',
 ...(status==='candidate'?{candidates:[{sense:2}]}:{})});
entries.set(3,readability);
const learning=await learningFixtureEntry(4),learningFailure=await learningFixtureEntry(5);
entries.set(4,{...learning.enriched,translations:[{master_sense:2,glosses:[{text:' \t '}],review_status:'source_unreviewed'}]});
entries.set(5,{...learningFailure.enriched,japaneseLearningNotes:learningFailure.notes.map((note,i)=>i?note:{...note,explanationZh:'Tampered synthetic learning text'})});
const hit=id=>({id,form:entries.get(id).forms[0],reading:entries.get(id).readings[0]});
const meta={mode:'local',snapshot,version,created:'2026-12-08',entries:5,sources:['dictionary','levels'],credits:{},license:'fixture',kanaIndex:true,posIndex:true,levelCount:2};
const fingerprint=entry=>createHash('sha256').update(JSON.stringify({id:entry.id,forms:entry.forms,readings:entry.readings,pairs:entry.pairs,senses:entry.senses})).digest('hex');
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})}),errors=[],checks={},learningVisuals=[];
let context;
try{
 context=await browser.newContext({viewport:{width:1200,height:900}});
 await context.addInitScript(()=>{
  window.__navigationScrolls=[];
  const original=Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView=function(...args){
   if(this.matches('.detail'))window.__navigationScrolls.push({hasEntry:!!this.querySelector('.entryhead'),
    top:this.getBoundingClientRect().top,height:this.getBoundingClientRect().height,scrollY,visibility:document.visibilityState});
   return original.apply(this,args);
  };
 });
 await context.route('**/api/**',async route=>{
  const url=new URL(route.request().url());let value;
  if(url.pathname==='/api/manifest')value=meta;
  else if(url.pathname.startsWith('/api/entry/'))value=entries.get(Number(url.pathname.split('/').at(-1)));
  else if(url.pathname==='/api/search')value=url.searchParams.get('q')==='火'?[hit(2)]:[hit(1),hit(2)];
  else if(url.pathname==='/api/kana'){
   const page=Math.min(3,Math.max(1,Number(url.searchParams.get('page')||1)));
   value={items:[hit(page===2?2:1)],total:121,page,pageSize:60};
  }
  if(!value){await route.fulfill({status:404,body:'not found'});return}
  await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
 });
 const page=await context.newPage();page.on('pageerror',error=>errors.push(String(error)));
 await page.goto(new URL('?entry=1',base).href);await page.locator('.entryhead h2').filter({hasText:'紙'}).waitFor();
 await page.getByLabel('日语表记',{exact:true}).fill('火');await page.getByRole('button',{name:'检索词汇',exact:true}).click();
 await page.locator('.hit-list .hit').filter({hasText:'火'}).click();await page.locator('.entryhead h2').filter({hasText:'火'}).waitFor();
 assert.equal(new URL(page.url()).searchParams.get('entry'),'2');
 await page.reload();await page.locator('.entryhead h2').filter({hasText:'火'}).waitFor();checks.selected_entry_url_and_reload=true;
 const language=page.locator('.ui-switch select');
 const selectedEntry=page.url();
 await language.selectOption('en');
 await page.getByRole('button',{name:'English',exact:true}).click();
 await language.selectOption('ja');
 assert.equal(await page.locator('.entryhead h2').innerText(),'火');
 assert.equal(await page.locator('.language-buttons [aria-pressed=true]').innerText(),'英語');
 assert.equal(page.url(),selectedEntry);
 await page.reload();
 await page.getByRole('button',{name:'復習に追加',exact:true}).waitFor();
 assert.equal(await language.inputValue(),'ja');
 assert.equal(await page.locator('.language-buttons [aria-pressed=true]').innerText(),'英語');
 assert.equal(await page.locator('html').getAttribute('lang'),'ja');
 await language.selectOption('zh');
 await page.getByRole('button',{name:'日文优先',exact:true}).click();
 checks.ui_language_independent_of_definitions_and_persistent=true;
 await page.goBack();await page.waitForFunction(()=>document.querySelector('.result-heading h2')?.textContent==='检索：火');
 assert.equal(new URL(page.url()).searchParams.get('q'),'火');
 await page.goBack();await page.locator('.entryhead h2').filter({hasText:'紙'}).waitFor();
 await page.goForward();await page.waitForFunction(()=>document.querySelector('.result-heading h2')?.textContent==='检索：火');checks.back_forward_restores_view=true;
 const formField=page.getByLabel('日语表记',{exact:true}),readingField=page.getByLabel('读音（可选）',{exact:true});
 const priorUrl=page.url();
 await formField.fill('紙');await readingField.fill('かみ');
 assert.equal(page.url(),priorUrl,'typing must not navigate before submission');
 await page.getByRole('button',{name:'智能复习',exact:true}).click();
 await page.locator('.study').waitFor();
 await page.getByRole('button',{name:'词汇浏览',exact:true}).click();
 assert.equal(await formField.inputValue(),'紙');assert.equal(await readingField.inputValue(),'かみ');
 await page.getByRole('button',{name:'N1',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('.result-heading h2')?.textContent==='检索：紙');
 assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams),{q:'紙',reading:'かみ',level:'N1'});
 await page.getByRole('button',{name:'重置',exact:true}).click();
 assert.equal(await formField.inputValue(),'');assert.equal(await readingField.inputValue(),'');
 checks.draft_survives_review_and_filter_then_resets=true;
 await page.getByRole('button',{name:'全部读音',exact:true}).click();await page.getByRole('button',{name:'N2',exact:true}).click();
 await page.getByRole('button',{name:'动词',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.kana-pagination span')?.textContent==='1 / 3');
 await page.getByRole('button',{name:'下一页',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.kana-pagination span')?.textContent==='2 / 3');
 assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams),{view:'browse',kana:'all',level:'N2',pos:'verb',page:'2'});
 await page.reload();await page.waitForFunction(()=>document.querySelector('.kana-pagination span')?.textContent==='2 / 3');checks.filters_and_page_round_trip=true;
 const target={entry:'2',form:'火',reading:'ひ',snapshot,version,fingerprint:fingerprint(entries.get(2)),source:'n1'};
 await page.evaluate(hash=>{location.hash=hash},'#review-add?'+new URLSearchParams(target));
 await page.locator('[data-shared-review-confirmation]').waitFor();await page.locator('.entryhead h2').filter({hasText:'火'}).waitFor();checks.same_document_handoff_verified=true;
 await page.evaluate(hash=>{location.hash=hash},'#review-add?'+new URLSearchParams({...target,fingerprint:'d'.repeat(64)}));
 await page.getByRole('alert').filter({hasText:'未写入任何复习记录'}).waitFor();assert.equal(await page.locator('.entryhead h2').count(),0);checks.changed_handoff_rejected=true;
 await page.evaluate(()=>{location.hash='#review'});await page.getByRole('heading',{name:'智能复习 · FSRS-6',exact:true}).waitFor();checks.same_document_review_home=true;
 const mobile=await context.newPage();await mobile.setViewportSize({width:390,height:844});mobile.on('pageerror',error=>errors.push(String(error)));
 await mobile.goto(new URL('?entry=2',base).href);await mobile.locator('.entryhead h2').filter({hasText:'火'}).waitFor();
 await mobile.waitForFunction(()=>{
  const box=document.querySelector('.detail')?.getBoundingClientRect(),title=document.querySelector('.entryhead h2')?.getBoundingClientRect();
  const atEnd=scrollY+innerHeight>=document.documentElement.scrollHeight-2;
  // A short entry may reach the document end before block:start can place the
  // detail at the viewport top. It must still reveal the complete heading.
  return !!box&&!!title&&box.top>=-2&&(box.top<80||atEnd)&&title.top>=0&&title.bottom<=innerHeight;
 });checks.mobile_direct_entry_revealed=true;
 const mobileScrolls=await mobile.evaluate(()=>window.__navigationScrolls);
 assert.ok(mobileScrolls.some(row=>row.hasEntry),'mobile detail must be revealed after its entry is committed');
 const readingPage=await context.newPage(),readingRequests=[];
 readingPage.on('pageerror',error=>errors.push(String(error)));
 readingPage.on('request',request=>{if(/\/(api|data)\//.test(request.url()))readingRequests.push(request.url())});
 await readingPage.goto(new URL('?entry=3',base).href);await readingPage.locator('.entryhead h2').waitFor();
 assert.deepEqual(await readingPage.locator('.sense[data-sense-id]').evaluateAll(rows=>rows.map(row=>Number(row.dataset.senseId))),[2,3,4]);
 assert.ok((await readingPage.locator('[data-empty-senses] summary').innerText()).includes('2 个义项'));
 assert.ok((await readingPage.locator('[data-sense-id="3"]').innerText()).includes('例文だけを表示する。'));
 assert.equal(await readingPage.locator('[data-sense-id="3"] [data-original-gloss]').count(),0);
 const requestCount=readingRequests.length;
 for(const [status,count] of [['reference',14],['candidate',13]]){
  const group=readingPage.locator(`[data-japanese-group="${status}"]`);
  assert.equal(await group.getAttribute('open'),null);
  assert.ok((await group.locator('summary').first().innerText()).includes(`（${count} 条）`));
  await group.locator('summary').first().click();
  assert.equal(await group.locator('[data-japanese-reference]').count(),12);
  await group.getByRole('button',{name:`显示其余 ${count-12} 条来源`,exact:true}).click();
  assert.equal(await group.locator('[data-japanese-reference]').count(),count);
  await group.getByRole('button',{name:'收起其余来源',exact:true}).click();
  assert.equal(await group.locator('[data-japanese-reference]').count(),12);
 }
 await readingPage.getByRole('button',{name:'英文',exact:true}).click();
 assert.deepEqual(await readingPage.locator('.sense[data-sense-id]').evaluateAll(rows=>rows.map(row=>Number(row.dataset.senseId))),[2,3]);
 assert.ok((await readingPage.locator('[data-empty-senses] summary').innerText()).includes('3 个义项'));
 await readingPage.getByRole('button',{name:'日文优先',exact:true}).click();
 assert.equal(await readingPage.locator('[data-japanese-group="reference"]').getAttribute('open'),null);
 assert.equal(readingRequests.length,requestCount,'reading controls must not request catalog data again');
 checks.empty_senses_and_standalone_examples=true;checks.source_groups_expand_all_without_requests=true;
 const learningPage=await context.newPage(),learningRequests=[];
 learningPage.on('pageerror',error=>errors.push(String(error)));
 learningPage.on('request',request=>{if(/\/(api|data)\//.test(request.url()))learningRequests.push(request.url())});
 await learningPage.goto(new URL('?entry=4',base).href);await learningPage.locator('.entryhead h2').waitFor();
 assert.equal(await learningPage.locator('[data-japanese-learning]').count(),2,'flat notes for one entry must retain both senses');
 assert.equal(await learningPage.locator('[data-japanese-definition]').count(),2);
 assert.equal(await learningPage.locator('[data-learning-example-translation]').count(),3,'all parent examples have exactly one learning translation');
 assert.equal(await learningPage.locator('[data-sense-id="1"] > .example [data-learning-example-translation]').count(),0,'an independent core example must not receive the parent supplement translation');
 const independentExample=learningPage.locator('[data-sense-id="1"] .example').filter({hasText:learning.entry.examples[0].en});
 assert.equal(await independentExample.count(),1,'the separate core example must retain its own source container');
 assert.equal(await independentExample.locator('[data-learning-example-translation]').count(),0,'equal Japanese text must not attach a supplement translation to a core example');
 const learningRequestCount=learningRequests.length;
 for(const note of learning.notes){
  const parent=learningPage.locator(`[data-definition-key="${note.definitionKey}"]`),shown=parent.locator('[data-japanese-learning]');
  assert.equal(await shown.count(),1,'each learning note stays within its exact parent definition');
  assert.deepEqual(await parent.locator('[data-learning-example-translation]').allTextContents(),note.exampleTranslations.map(example=>example.zh));
  const usage=shown.locator('[data-learning-usage]'),summary=usage.locator('summary').first(),explanation=shown.locator('[data-learning-explanation]');
  assert.equal(await usage.getAttribute('open'),null,'learning details start collapsed');
  assert.equal(await summary.isVisible(),true);
  assert.ok((await summary.innerText()).includes('学习解读与用法'));
  assert.ok((await summary.innerText()).includes('AI辅助 · 未审校'),'AI status remains visible before opening learning details');
  assert.equal(await explanation.isVisible(),false,'Japanese priority keeps the secondary learning explanation folded');
  await summary.focus();
  assert.equal(await summary.evaluate(node=>node===document.activeElement),true);
  await summary.press('Enter');
  assert.notEqual(await usage.getAttribute('open'),null,'Enter expands the focused learning disclosure');
  assert.equal(await explanation.isVisible(),true);assert.equal(await explanation.innerText(),note.explanationZh);
  const expanded=await usage.innerText();
  assert.ok(expanded.includes('项目原创学习补充 · AI辅助 · 未审校'));
  assert.ok(expanded.includes(note.usageZh));assert.ok(expanded.includes(note.distinctionZh));
  for(const pair of note.collocations){assert.ok(expanded.includes(pair.ja));assert.ok(expanded.includes(pair.zh))}
  assert.equal(await usage.locator('details').count(),0,'learning content should not require another disclosure');
  const license=usage.locator('a').filter({hasText:'CC BY-SA 4.0'});
  assert.equal(await license.count(),1);assert.equal(await license.isVisible(),true);
 }
 await learningPage.getByRole('button',{name:'中文',exact:true}).click();
 assert.equal(await learningPage.locator('[data-japanese-definition]').count(),0);
 assert.equal(await learningPage.locator('[data-japanese-learning]').count(),2);
 assert.equal(await learningPage.locator('[data-learning-example-translation]').count(),3);
 assert.equal(await learningPage.locator('[data-sense-id="1"] > [data-original-gloss]').count(),0,'Chinese learning content must not be preceded by an English fallback');
 for(const note of learning.notes){
  const sense=learningPage.locator(`[data-sense-id="${note.sense}"]`),shown=sense.locator('[data-japanese-learning]'),usage=shown.locator('[data-learning-usage]');
  assert.equal(await usage.getAttribute('open'),null,'switching language resets learning disclosure state');
  assert.ok((await usage.locator('summary').first().innerText()).includes('AI辅助 · 未审校'));
  const explanation=sense.locator('[data-learning-explanation]');
  assert.equal(await explanation.count(),1);assert.equal(await explanation.isVisible(),true,'learning-only Chinese meaning remains visible while usage is collapsed');
  assert.equal(await explanation.innerText(),note.explanationZh);
  const translations=shown.locator('[data-learning-example-translation]');
  assert.deepEqual(await translations.allTextContents(),note.exampleTranslations.map(example=>example.zh));
  for(const translation of await translations.all())assert.equal(await translation.isVisible(),true,'Chinese examples remain visible outside the learning disclosure');
 }
 await learningPage.getByRole('button',{name:'英文',exact:true}).click();
 assert.equal(await learningPage.locator('[data-japanese-learning]').count(),0);
 assert.equal(await learningPage.locator('[data-sense-id="1"] > [data-original-gloss]').count(),1);
 assert.equal(await learningPage.locator('[data-sense-id="2"]').count(),0,'learning-only sense is not an English definition');
 await learningPage.getByRole('button',{name:'日文优先',exact:true}).click();
 assert.equal(await learningPage.locator('[data-japanese-learning]').count(),2);
 for(const usage of await learningPage.locator('[data-learning-usage]').all())assert.equal(await usage.getAttribute('open'),null);
 const themeControl=learningPage.getByLabel('显示主题',{exact:true}),originalTheme=await themeControl.inputValue(),originalViewport=learningPage.viewportSize();
 async function captureLearningView(name,width,theme){
  await learningPage.setViewportSize({width,height:900});
  await themeControl.selectOption(theme);
  await learningPage.waitForFunction(value=>document.documentElement.dataset.theme===value,theme);
  const firstUsage=learningPage.locator('[data-sense-id="1"] [data-learning-usage]');
  await firstUsage.locator('summary').first().click();
  const expandedLearning=await firstUsage.evaluate(node=>({
   bodySizes:[...node.querySelectorAll('p:not(.learning-source),li')].map(item=>parseFloat(getComputedStyle(item).fontSize)),
   documentWidth:document.documentElement.scrollWidth,
  }));
  assert.ok(expandedLearning.bodySizes.length>0);
  assert.ok(expandedLearning.bodySizes.every(size=>size>=16),`${name}: expanded explanations, usage and collocations must stay readable`);
  assert.ok(expandedLearning.documentWidth<=width+1,`${name}: expanded learning content must not overflow horizontally`);
  await firstUsage.locator('summary').first().click();
  const cropHeight=await learningPage.evaluate(()=>{
   const title=document.querySelector('.detail .definition-toolbar').getBoundingClientRect();
   const sense=document.querySelector('.sense[data-sense-id="1"]').getBoundingClientRect();
   return Math.ceil(sense.bottom-title.top)+32;
  });
  if(cropHeight>900)await learningPage.setViewportSize({width,height:cropHeight});
  await learningPage.evaluate(()=>{
   const title=document.querySelector('.detail .definition-toolbar').getBoundingClientRect();
   window.scrollTo({left:0,top:Math.max(0,title.top+scrollY-12),behavior:'instant'});
  });
  const visual=await learningPage.evaluate(()=>{
   const detail=document.querySelector('.detail'),box=detail.getBoundingClientRect();
   const title=detail.querySelector('.definition-toolbar').getBoundingClientRect();
   const sense=detail.querySelector('[data-sense-id="1"]'),senseBox=sense.getBoundingClientRect();
   const typography=selector=>{const style=getComputedStyle(sense.querySelector(selector));return {size:parseFloat(style.fontSize),weight:Number(style.fontWeight)}};
   const left=Math.max(0,Math.floor(box.left)),top=Math.max(0,Math.floor(title.top-12));
   return {viewport:{width:innerWidth,height:innerHeight},documentWidth:document.documentElement.scrollWidth,
    detailWidth:detail.clientWidth,detailScrollWidth:detail.scrollWidth,firstSenseBottom:senseBox.bottom,colorScheme:getComputedStyle(document.documentElement).colorScheme,
    meaning:typography('.ja-definition'),example:typography('.sense-examples .example>div'),translation:typography('[data-learning-example-translation]'),
    clip:{x:left,y:top,width:Math.min(innerWidth-left,Math.ceil(box.right)-left),height:Math.min(innerHeight-top,Math.ceil(senseBox.bottom+12)-top)}};
  });
  assert.ok(visual.documentWidth<=width+1,`${name}: document must not overflow horizontally`);
  assert.ok(visual.detailScrollWidth<=visual.detailWidth+1,`${name}: detail content must not overflow horizontally`);
  assert.ok(visual.meaning.size>=20,`${name}: main meaning must retain its larger reading size on mobile and desktop`);
  assert.ok(visual.example.size>=18,`${name}: Japanese examples must retain their larger reading size`);
  assert.ok(visual.translation.size>=16,`${name}: translations must retain their larger reading size`);
  assert.ok(visual.meaning.size>visual.translation.size,`${name}: main meaning must be larger than the example translation`);
  assert.ok(visual.meaning.weight>visual.translation.weight,`${name}: main meaning must be heavier than the example translation`);
  assert.ok(visual.firstSenseBottom<=visual.viewport.height,`${name}: the crop must include the complete first sense`);
  if(theme==='dark')assert.ok(visual.colorScheme.includes('dark'));
  await learningPage.screenshot({path:resolve(dirname(output),name),clip:visual.clip});
  learningVisuals.push({screenshot:name,theme,...visual,expandedLearning});
 }
 try{
  await captureLearningView('learning-desktop-light.png',1200,'light');
  await captureLearningView('learning-mobile-light.png',360,'light');
  await captureLearningView('learning-mobile-dark.png',360,'dark');
 }finally{
  await themeControl.selectOption(originalTheme);
  if(originalViewport)await learningPage.setViewportSize(originalViewport);
 }
 assert.equal(learningRequests.length,learningRequestCount,'learning and language controls must not reload entry data');
 const damaged=await context.newPage();damaged.on('pageerror',error=>errors.push(String(error)));
 await damaged.goto(new URL('?entry=5',base).href);await damaged.locator('[data-japanese-learning-error]').waitFor();
 assert.equal(await damaged.locator('[data-japanese-definition]').count(),2);
 assert.ok(await damaged.locator('[data-original-gloss]').count()>0);
 assert.equal(await damaged.locator('[data-japanese-learning]').count(),0);
 entries.set(5,learningFailure.enriched);
 await damaged.getByRole('button',{name:'重试学习补充',exact:true}).click();
 await damaged.locator('[data-japanese-learning]').first().waitFor();
 assert.equal(await damaged.locator('[data-japanese-definition]').count(),2);
 assert.equal(await damaged.locator('[data-japanese-learning-error]').count(),0);
 checks.learning_notes_keep_multiple_senses=true;checks.learning_examples_are_bound_to_the_parent=true;
 checks.learning_disclosure_keeps_ai_status_visible=true;checks.learning_expansion_reveals_explanation_usage_and_license=true;
 checks.learning_disclosure_resets_on_language_change=true;checks.learning_only_chinese_meaning_and_examples_remain_visible=true;
 checks.learning_keyboard_enter_reveals_content=true;checks.learning_desktop_mobile_dark_no_overflow=true;checks.learning_meaning_has_visual_priority=true;
 checks.learning_language_switch_has_no_requests=true;checks.learning_tamper_preserves_core_and_japanese_then_retries=true;
 assert.deepEqual(errors,[]);
 const report={scope:'Actual Chromium against the built UI with a local API fixture; no production learning records.',checks,mobileScrolls,learningVisuals,pageErrors:errors};
 writeFileSync(output,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}catch(error){
 const pages=[];
 for(const [index,page] of (context?.pages()??[]).entries()){
  const diagnostic=await page.evaluate(()=>({url:location.href,viewport:{width:innerWidth,height:innerHeight},scrollY,
   height:document.documentElement.scrollHeight,visibility:document.visibilityState,
   detail:document.querySelector('.detail')?.getBoundingClientRect().toJSON(),
   title:document.querySelector('.entryhead h2')?.getBoundingClientRect().toJSON(),
   scrolls:window.__navigationScrolls,alerts:[...document.querySelectorAll('[role="alert"]')].map(node=>node.textContent)})).catch(e=>({error:String(e)}));
  const screenshot=resolve(dirname(output),`navigation-failure-${index}.png`);
  await page.screenshot({path:screenshot,fullPage:true}).catch(()=>{});pages.push({...diagnostic,screenshot});
 }
 writeFileSync(resolve(dirname(output),'dictionary-navigation-failure.json'),JSON.stringify({error:String(error),checks,pages,pageErrors:errors},null,2)+'\n');
 throw error;
}finally{await browser.close()}

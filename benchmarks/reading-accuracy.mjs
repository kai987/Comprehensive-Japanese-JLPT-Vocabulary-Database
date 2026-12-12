/** V2.0.1 public UI smoke test. Isolated browser, real catalog, no request overrides. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {norm} from '../web/src/catalog.ts';
import variants from '../web/src/reading-variants.json' with {type:'json'};

const [root,out]=process.argv.slice(2);
if(!out)throw Error('Usage: reading-accuracy.mjs SITE_URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const page=await browser.newPage();
page.setDefaultTimeout(45000);
const at=selector=>page.locator(selector);
const errors=[],lessons=[],practice=[];
page.on('pageerror',e=>errors.push(e.message));
const button=name=>page.getByRole('button',{name,exact:true});
const goto=hash=>page.goto(new URL(hash,root).href);
const choices=()=>at('.answer-grid button').evaluateAll(buttons=>buttons.map(b=>b.lastChild.textContent.trim()));
const step=()=>at('.lesson-view .round-nav button').last().click();
function verify(form,answer,options){
 const valid=new Set(variants.find(row=>row[0]===norm(form))?.slice(1)??[norm(answer)]);
 assert.equal(new Set(options.map(norm)).size,4);
 assert.deepEqual(options.filter(v=>valid.has(norm(v))),[answer],form);
}
try{
 await goto('#learn/N5');
 await at('.course-feature').waitFor();
 await at('.ui-switch select').selectOption('en');
 for(const [level,lesson,index,form,answer] of [
  ['N5',2,1,'朝','あさ'],['N5',6,4,'一','いち'],['N4',21,7,'子','こ'],['N1',33,1,'乙','おつ']
 ]){
  await goto('#learn/'+level+'/'+lesson);
  for(let i=1;i<=10;i++){
   await at('.step-head h2').filter({hasText:'Study words · '+i+' / 10'}).waitFor();
   if(i===index)assert.equal(await at('.word-title h3').innerText(),form);
   await step();
  }
  for(let i=1;i<index;i++){
   await at('.step-head h2').filter({hasText:'Knowledge check · '+i+' / 10'}).waitFor();
   if(await at('.answer-grid button').count()){
    await at('.answer-grid button').first().click();await step();
   }else{
    await button('Show reading and meaning').click();await button('Practice again').click();
   }
  }
  await at('.step-head h2').filter({hasText:'Knowledge check · '+index+' / 10'}).waitFor();
  assert.equal(await at('.practice-word').innerText(),form);
  const options=await choices();
  verify(form,answer,options);
  await at('.answer-grid button').nth(options.indexOf(answer)).click();
  await at('.answer-grid button[data-state=right][aria-pressed=true]').waitFor();
  await at('.question-body').screenshot({path:resolve(out,level+'-'+lesson+'.png')});
  lessons.push({level,lesson,index,form,answer,options});
  console.log(lessons.at(-1));
 }
 await goto('#review/practice/N5');
 await at('.practice-modes button').first().click();
 await button('Start practice').click();
 for(let i=1;i<=5;i++){
  await at('.practice-round .section-head span').filter({hasText:i+' / 5'}).waitFor();
  const form=await at('.practice-word').innerText(),options=await choices();
  await at('.answer-grid button').first().click();
  await at('.feedback').waitFor();
  const right=await at('.answer-grid button').evaluateAll(buttons=>buttons.findIndex(b=>b.dataset.state==='right'));
  assert.ok(right>=0);
  verify(form,options[right],options);
  practice.push({form,options,answer:options[right]});
  await at('.question-body .round-nav').getByRole('button').last().click();
 }
 await at('.practice-report').waitFor();
 assert.deepEqual(errors,[]);
 writeFileSync(resolve(out,'reading-accuracy.json'),JSON.stringify({root,lessons,practice,errors},null,2)+'\n');
 console.log('Four lesson regressions and five standalone questions passed.');
}catch(error){
 console.log(page.url(),(await at('body').innerText()).slice(0,850),errors);
 throw error;
}finally{await browser.close()}

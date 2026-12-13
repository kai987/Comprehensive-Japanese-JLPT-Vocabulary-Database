/** Public entry points only. Disposable profiles, synthetic canaries and count-only reports. */
import assert from 'node:assert/strict';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {createHash,randomUUID} from 'node:crypto';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import sample from '../web/tests/fixtures/context-v230.json' with {type:'json'};
const [root,out,engine='chromium']=process.argv.slice(2);
if(!root||!out)throw Error('Expected URL OUTPUT [engine]');
mkdirSync(out,{recursive:true});
const pw=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await pw[engine].launch({headless:true,executablePath:engine==='chromium'?process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:undefined});
const settings={permissions:[],viewport:{width:390,height:844},hasTouch:true};
const context=await browser.newContext(settings);
const page=await context.newPage();
page.setDefaultTimeout(26000);
const at=s=>page.locator(s),dialog=at('dialog.notebook'),inside=s=>dialog.locator(s);
const open=()=>at('[data-bookmark=browse]').click();
const close=()=>inside('.book-head button').click();
const checks=[],widths=[],canary=randomUUID(),literal='<b>'+canary+'</b>';
const fields=sample.contexts.filter(x=>['glasses','call','duration','seat'].includes(x.name));
const hash=data=>createHash('sha256').update(JSON.stringify(data)).digest('hex');
let phase='startup',leaks=0,unexpected=0,pageErrors=0,privatePhase=false;
function inspect(value){
 const s=String(value);
 if(s.includes(canary)||s.includes(encodeURIComponent(canary)))leaks++;
}
function monitor(ctx,p){
 ctx.on('request',r=>{
  inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()));
  if(!r.url().startsWith('http'))return;
  const url=new URL(r.url());
  if(url.origin!==new URL(root).origin||r.method()!=='GET'||privatePhase&&url.pathname.includes('/data/'))unexpected++;
 });
 p.on('console',m=>inspect(m.text()));p.on('framenavigated',f=>inspect(f.url()));
 p.on('pageerror',e=>{inspect(e.message);pageErrors++});
}
monitor(context,page);
const measure=async kind=>{
 for(const width of [320,375,390,430,768]){
  await page.setViewportSize({width,height:844});
  const data=await dialog.evaluate(el=>{
   const visible=[...el.querySelectorAll('button,select,summary,.book-check,input:not([type="checkbox"],[type="file"])')].filter(n=>n.getClientRects().length);
   const rects=visible.map(n=>n.getBoundingClientRect());
   return {width:innerWidth,count:visible.length,excess:Math.max(document.documentElement.scrollWidth-innerWidth,el.scrollWidth-el.clientWidth),
    minWidth:Math.min(...rects.map(r=>r.width)),minHeight:Math.min(...rects.map(r=>r.height))};
  });
  assert.ok(data.count>0&&data.minWidth>=44&&data.minHeight>=44&&data.excess<=1,JSON.stringify(data));
  widths.push({kind,...data});
 }
 await page.setViewportSize({width:390,height:844});
};
async function download(p,scope,selector){
 const [event]=await Promise.all([p.waitForEvent('download'),scope.locator(selector).click()]);
 return JSON.parse(readFileSync(await event.path(),'utf8'));
}
const upload=(scope,data)=>scope.locator('.progress-backup input[type=file]').setInputFiles({name:'fixture.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
async function apply(scope){
 await scope.locator('[data-confirm]').click();
 await scope.locator('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
}
async function exportFrom(p){
 return download(p,p.locator('dialog.notebook'),'[data-export-private]');
}
try{
 await page.goto(root);await at('.hit').first().waitFor();await at('.ui-switch select').selectOption('en');
 const entry=await at('script[type=module]').getAttribute('src');
 await at('[data-context-toggle]').click();
 for(const [i,fixture] of fields.entries()){
  phase='context '+i;privatePhase=false;
  const field=at('#sentence-text');
  await field.fill(fixture.sentence);await field.evaluate((el,span)=>{
   const start=el.value.indexOf(span);el.setSelectionRange(start,start+span.length);
  },fixture.span);
  await at('[data-selected-lookup]').click();await at('[data-context-status=likely]').waitFor();
  await at('.context-heading [data-bookmark]').first().click();
  await inside('[data-word-note]').waitFor();
  assert.equal(await inside('[data-sense-choice]').inputValue(),String(fixture.sense));
  assert.ok((await inside('.book-identity').innerText()).includes(fixture.form));
  privatePhase=true;
  if(!i){
   await measure('editor');
   await inside('[data-word-note]').fill(literal);
   for(const suffix of ['A','B']){
    await inside('[data-new-list]').fill(canary+suffix);
    await inside('fieldset fieldset button').click();
   }
  }
  await inside('[data-sense-note]').fill(canary+'-'+fixture.sense);
  await inside('[data-save-word]').click();await inside('.book-row').waitFor();
  assert.equal(await inside('.book-row').count(),1);
  assert.equal(await inside('.personal-note').count(),i+2);
  assert.equal(await inside('.personal-note').first().locator('b').count(),0);
  assert.ok(await inside('.personal-note').first().textContent()===literal);
  await close();
 }
 checks.push('Four context senses isolated, literal text and one bookmark');
 phase='filters';await open();await inside('.book-row').waitFor();await measure('library');
 const query=inside('.book-query');
 for(const value of ['掛ける','カケル',canary+'-11']){
  await query.fill(value);assert.equal(await inside('.book-row').count(),1);
 }
 await query.fill('');await inside('[data-level-filter]').selectOption('N1');assert.equal(await inside('.book-row').count(),0);
 await inside('[data-level-filter]').selectOption('N5');await inside('[data-available-filter]').selectOption('ready');
 await inside('[data-card-filter]').selectOption('no');
 for(const index of [1,2]){
  await inside('[data-list-filter]').selectOption({index});assert.equal(await inside('.book-row').count(),1);
 }
 await inside('[data-manage-lists] summary').click();
 await inside('[data-manage-lists] .book-actions').nth(1).locator('button').first().click();
 await inside('[data-manage-lists] input').fill(canary+'C');
 await inside('[data-manage-lists] .book-actions').first().locator('button').first().click();
 await inside('[data-list-filter] option').filter({hasText:canary+'C'}).waitFor({state:'attached'});
 await inside('[data-remove=list]').first().click();await inside('[data-remove-confirm]').click();
 await page.waitForFunction(()=>document.querySelectorAll('dialog [data-list-filter] option').length===2);
 assert.equal(await inside('.personal-note').count(),5);
 checks.push('Search, filters, two memberships, rename, collection-only deletion');
 phase='export';await inside('[data-book-backup] summary').click();
 const ordinary=await download(page,dialog,'[data-export-all]');
 assert.equal(ordinary.schema,1);assert.equal(ordinary.data.review.cards.length,0);
 assert.ok(!JSON.stringify(ordinary).includes(canary));assert.ok(!ordinary.data.notebook);
 const saved=await exportFrom(page),word=saved.data.notebook.words[0];
 assert.equal(saved.schema,2);assert.equal(word.senses.length,4);assert.equal(word.lists.length,1);
 assert.equal(word.form,'掛ける');assert.equal(word.reading,'かける');assert.equal(word.entryId,1207610);
 assert.ok(!JSON.stringify(saved).includes(fields[0].sentence));
 checks.push('Explicit private export and ordinary backup isolation');
 phase='review';await inside('[data-card-filter]').selectOption('');
 await inside('[data-notebook-review]').click();await inside('[data-notebook-review]').waitFor({state:'detached'});
 await inside('[data-card-filter]').selectOption('yes');assert.equal(await inside('.book-row').count(),1);
 const added=await download(page,dialog,'[data-export-all]');
 assert.equal(added.data.review.cards.length,1);assert.equal(added.data.review.cards[0].reviews.length,0);
 await inside('[data-remove=word]').click();await inside('[data-remove-confirm]').click();
 await inside('.book-row').waitFor({state:'detached'});
 assert.equal(hash(await download(page,dialog,'[data-export-all]')),hash(added));
 checks.push('Explicit review creation, removal preserves the study backup');
 inspect(await page.evaluate(()=>JSON.stringify([history.state,location.href,{...localStorage},{...sessionStorage}])));
 privatePhase=false;
 phase='fresh restore';
 const fresh=await browser.newContext(settings),p=await fresh.newPage();monitor(fresh,p);p.setDefaultTimeout(30000);
 await p.goto(root+'?entry=1207610');await p.locator('.ui-switch select').selectOption('en');
 await p.locator('.entryhead [data-bookmark]').waitFor();await p.waitForLoadState('networkidle');
 await p.locator('[data-bookmark=browse]').click();
 const box=p.locator('dialog.notebook');
 await box.locator('[data-book-backup] summary').click();privatePhase=true;
 await upload(box,saved);await box.locator('[data-confirm]').waitFor();
 assert.equal(await box.locator('.book-row').count(),0);
 await apply(box);await box.locator('[data-availability=check]').waitFor();
 assert.equal(hash((await exportFrom(p)).data.notebook),hash(saved.data.notebook));
 await upload(box,saved);await box.locator('[data-confirm]').waitFor();
 assert.equal(await box.locator('[data-state=conflict]').count(),0);await apply(box);
 const changed=structuredClone(saved);changed.data.notebook.words[0].note='changed '+canary;
 await upload(box,changed);await box.locator('.progress-backup [role=alert]').waitFor();
 assert.equal(hash((await exportFrom(p)).data.notebook),hash(saved.data.notebook));
 changed.sha256=hash(changed.data);
 await upload(box,changed);await box.locator('[data-state=conflict]').waitFor();
 assert.ok(!await box.locator('.replace-record input').isChecked());await apply(box);
 assert.equal(hash((await exportFrom(p)).data.notebook),hash(saved.data.notebook));
 await upload(box,changed);await box.locator('.replace-record input').check();await apply(box);
 assert.equal(hash((await exportFrom(p)).data.notebook),hash(changed.data.notebook));
 checks.push('Private round-trip, duplicate, damage, default keep and explicit replacement');
 phase='interruption';
 await upload(box,saved);await box.locator('.replace-record input').check();
 await p.evaluate(()=>{
  const put=IDBObjectStore.prototype.put;
  IDBObjectStore.prototype.put=function(value,key){
   if(key!=='personal-notebook-v1')return put.apply(this,arguments);
   IDBObjectStore.prototype.put=put;
   const result=put.call(this,value,key);this.transaction.abort();return result;
  };
 });
 await box.locator('[data-confirm]').click();await box.locator('.progress-backup [role=alert]').waitFor();
 assert.equal(hash((await exportFrom(p)).data.notebook),hash(changed.data.notebook));
 checks.push('Interrupted browser write rolled back');
 phase='migration';
 const prior=structuredClone(saved);
 const old=prior.data.notebook.words[0];old.snapshot='f'.repeat(64);old.signature='e'.repeat(64);
 old.senses.forEach(s=>{s.number+=100});prior.sha256=hash(prior.data);
 await upload(box,prior);await box.locator('.replace-record input').check();await apply(box);
 await box.locator('[data-edit-word]').click();await box.locator('[data-save-word]').click();
 await box.locator('[data-availability=ready]').waitFor();
 await box.locator('[data-book-backup] summary').click();
 const migrated=(await exportFrom(p)).data.notebook.words[0];
 assert.ok(migrated.id===word.id&&migrated.snapshot===word.snapshot);
 assert.equal(hash(migrated.senses),hash(word.senses));
 const altered=structuredClone(saved);altered.data.notebook.words[0].senses[0].fingerprint='d'.repeat(64);altered.sha256=hash(altered.data);
 await upload(box,altered);await box.locator('.replace-record input').check();await apply(box);
 await box.locator('[data-edit-word]').click();await box.locator('.book-binding').waitFor();
 assert.ok(await box.locator('[data-save-word]').isDisabled());
 assert.equal(await box.locator('.book-binding select').first().inputValue(),'0');
 await box.locator('.book-binding select').first().selectOption('3');await box.locator('.book-binding input').check();
 await box.locator('.book-binding button').first().click();await box.locator('[data-save-word]').click();
 await box.locator('[data-availability=ready]').waitFor();
 checks.push('Four reordered sense fingerprints verified, changed meaning explicitly reassigned');
 inspect(await p.evaluate(()=>JSON.stringify([history.state,location.href,{...localStorage},{...sessionStorage}])));
 assert.equal(leaks+unexpected+pageErrors,0);
 const report={entry,engine,version:browser.version(),root,checks,widths,leaks,unexpected,pageErrors,synthetic:true,
  privateDataInReport:false,sourceEntry:1207610,senseNumbers:fields.map(f=>f.sense)};
 writeFileSync(resolve(out,'notebook-'+engine+'.json'),JSON.stringify(report,null,2)+'\n');
 console.log(engine,checks.length,'notebook checks passed');
}catch(e){
 // Never print locator text, form values, URLs with input or exported records.
 console.error(engine,phase,e.name,e.stack?.match(/personal-vocabulary.mjs:\d+:\d+/)?.[0],{leaks,unexpected,pageErrors});process.exitCode=1;
}finally{await browser.close()}

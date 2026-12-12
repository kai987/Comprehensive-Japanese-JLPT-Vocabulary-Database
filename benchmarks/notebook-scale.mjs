/** Synthetic records bound to the supplied sealed catalog. Never emit notebook text or the private backup. */
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {createHash,randomUUID} from 'node:crypto';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import courses from '../web/src/progress-courses.json' with {type:'json'};
import legacy from '../web/tests/fixtures/progress-v201.json' with {type:'json'};
const [root,out,directory,engine='chromium']=process.argv.slice(2);
if(!directory)throw Error('Expected URL OUTPUT SEALED_CATALOG [engine]');
const hash=raw=>createHash('sha256').update(raw).digest('hex');
const digest=value=>hash(JSON.stringify(value));
const input=name=>readFileSync(resolve(directory,name));
const inventory=JSON.parse(input('catalog-integrity.json'));
const read=name=>{
 const file=input(name);assert.equal(hash(file),inventory.files[name].sha256);
 return JSON.parse(file);
};
const meta=read('manifest.json');
assert.equal(meta.snapshot,courses[0].snapshot);
const secret=randomUUID(),ids=new Map(),words=[];
const uid=n=>'00000000-0000-4000-9000-'+String(n).padStart(12,'0');
for(const c of courses)for(const [entryId,form,reading] of c.rows.slice(0,Math.ceil(c.rows.length*.65))){
 if(ids.size<5000)ids.set(entryId,{form,reading,level:c.level});
}
for(let i=0;i<1024;i++){
 for(const entry of read(meta.version+'/entries/'+i+'.json')){
  const pair=ids.get(entry.id);
  if(!pair)continue;
  // Course labels may be normalized. Seed only exact dictionary pairs.
  const {level}=pair;
  const {form,reading}=entry.pairs.find(p=>p.form===pair.form&&p.reading===pair.reading)??entry.pairs[0];
  assert.ok(entry.pairs.some(p=>p.form===form&&p.reading===reading));
  const {id,forms,readings,pairs,senses}=entry;
  words.push({id:uid(words.length+1),entryId:id,form,reading,snapshot:meta.snapshot,
   signature:digest({id,forms,readings,pairs,senses}),levels:[level],note:secret+'-'+String(words.length).padStart(5,'0'),
   senses:[],lists:[uid(7000+words.length%3)]});
 }
}
assert.equal(words.length,5000);
const lists=[0,1,2].map(n=>({id:uid(7000+n),name:secret+'-'+n}));
const createdAt=1700000000000;
const norm=s=>s.trim().normalize('NFKC').replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96));
const cards=words.slice(0,150).map(({entryId,form,reading,snapshot,signature})=>({entryId,form,reading,
 key:JSON.stringify([entryId,norm(form),norm(reading)]),createdAt,bindings:[{at:createdAt,snapshot,signature,reason:'created'}],reviews:[]}));
cards.sort((a,b)=>a.key<b.key?-1:a.key>b.key?1:0); // IndexedDB key iteration order
const data={review:{...legacy.review,cards:[]},courses:[],lessons:[],settings:{},notebook:{lists,words}};
const backup={format:'jlpt-progress',schema:2,data,sha256:digest(data)};
const pw=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await pw[engine].launch({headless:true,executablePath:engine==='chromium'?process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:undefined});
const ctx=await browser.newContext({hasTouch:true,viewport:{width:390,height:844},permissions:[]});
const page=await ctx.newPage(),at=s=>page.locator(s);
const dialog=at('dialog.notebook');
let phase='setup',leaks=0,requests=0,watch=false,errors=0;
const inspect=v=>{if(String(v).includes(secret))leaks++};
page.on('pageerror',e=>{inspect(e.message);errors++});page.on('console',m=>inspect(m.text()));
page.on('framenavigated',frame=>inspect(frame.url()));
ctx.on('request',r=>{
 inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()));
 if(watch&&r.url().startsWith('http'))requests++;
});
page.setDefaultTimeout(75000);
async function restore(scope,content){
 await scope.locator('.progress-backup input[type=file]').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(content))});
 await scope.locator('[data-confirm]').click();
 await scope.locator('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
}
const count=async(n)=>page.waitForFunction(n=>document.querySelector('[data-word-count]')?.innerText===n+' / 5000',n);
try{
 await page.goto(root+'#review');await at('.ui-switch select').selectOption('en');
 await restore(page,{...legacy.review,cards});
 const library=at('[data-review-library]');
 await library.locator('summary').click();
 for(let i=0;i<7;i++)await library.locator('.book-pages button').last().click();
 assert.equal(await library.locator('[data-saved-card]').count(),10);
 assert.ok((await library.locator('[data-saved-card]').last().innerText()).includes(cards.at(-1).form));
 await library.locator('input').fill(cards.at(-1).reading);
 assert.ok(await library.locator('[data-saved-card]').filter({hasText:cards.at(-1).form}).count()>0);
 await at('[data-bookmark=browse]').click();
 await at('[data-word-count]').filter({hasText:'0 / 0'}).waitFor();
 await dialog.locator('[data-book-backup] summary').click();
 phase='large import';await page.waitForLoadState('networkidle');watch=true;
 const start=performance.now();await restore(dialog,backup);await count(5000);
 const importMs=Math.round(performance.now()-start);
 await dialog.locator('[data-book-backup] summary').click();
 phase='search';
 const query=at('.book-query'),latencies=[];
 for(const i of [4999,0,3876,42,1201,2210,4000,1657,815,4800]){
  const time=performance.now();
  await query.fill(words[i].note);await count(1);
  assert.ok(await dialog.locator('.personal-note').textContent()===words[i].note);
  latencies.push(Math.round(performance.now()-time));
  await query.fill('');await count(5000);
 }
 assert.ok(Math.max(...latencies)<1000,'Search exceeded one second');
 await dialog.locator('[data-card-filter]').selectOption('yes');await count(150);
 await dialog.locator('[data-card-filter]').selectOption('no');await count(4850);
 await dialog.locator('[data-card-filter]').selectOption('');
 await dialog.locator('[data-list-filter]').selectOption({index:1});await count(1667);
 await dialog.locator('[data-list-filter]').selectOption('');
 for(const level of ['N5','N4','N3','N2','N1']){
  const expected=words.filter(w=>w.levels.includes(level)).length;
  assert.ok(expected>0);
  await dialog.locator('[data-level-filter]').selectOption(level);await count(expected);
 }
 await dialog.locator('[data-level-filter]').selectOption('');await count(5000);
 await dialog.locator('.book-pages button').last().click();
 assert.equal(await dialog.locator('.book-row').count(),20);
 assert.ok(await dialog.locator('.personal-note').first().textContent()===words[20].note);
 assert.equal(await dialog.locator('[data-notebook-review]:enabled').count(),0);
 phase='backup';
 await dialog.locator('[data-book-backup] summary').click();
 const [event]=await Promise.all([page.waitForEvent('download'),dialog.locator('[data-export-private]').click()]);
 const again=JSON.parse(readFileSync(await event.path(),'utf8')).data;
 assert.equal(again.notebook.words.length,5000);assert.equal(again.review.cards.length,150);
 assert.ok(again.notebook.words.every((w,i)=>w.id===words[i].id&&w.note===words[i].note));
 assert.ok(again.review.cards.every(c=>!c.reviews.length));
 inspect(await page.evaluate(()=>JSON.stringify([location.href,history.state,localStorage,sessionStorage])));
 assert.equal(leaks+requests+errors,0);
 const report={root,entry:await at('script[type=module]').getAttribute('src'),engine,version:browser.version(),syntheticBookmarks:5000,levels:5,
  existingCards:150,implicitlyBookmarked:0,reviewPage:8,pageSize:20,pages:250,importMs,searchMs:latencies,leaks,requests,errors,unchangedCards:true};
 mkdirSync(out,{recursive:true});
 writeFileSync(resolve(out,'notebook-scale-'+engine+'.json'),JSON.stringify(report,null,2)+'\n');
 console.log(engine,'5000 rows, worst lookup ms',Math.max(...latencies));
}catch(e){
 console.error(engine,phase,e.name,e.stack?.match(/notebook-scale.mjs:\d+:\d+/)?.[0],{leaks,requests,errors});process.exitCode=1;
}finally{await browser.close()}

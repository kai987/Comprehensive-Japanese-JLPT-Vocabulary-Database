/** Isolated profiles only. All test content is synthetic. Only aggregate
 * counts and invariant results leave this process. No downloads are archived. */
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import courses from '../web/src/progress-courses.json' with {type:'json'};
import legacy from '../web/tests/fixtures/progress-v201.json' with {type:'json'};

const [root,out,run='chromium']=process.argv.slice(2);
if(!root||!out)throw Error('Expected URL OUTPUT [chromium|all]');
const pw=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
mkdirSync(out,{recursive:true});
const browsers=new Map(),pairs=run==='all'?[['chromium','firefox'],['firefox','webkit'],['webkit','chromium']]:[['chromium','chromium']];
const secret=randomUUID()+'日本語',marker=randomUUID(),list=randomUUID(),pending=randomUUID();
const cases=[],widths=[];
let phase='start',leaks=0,unexpected=0,errors=0,entry;
const check=ok=>{if(!ok)throw Error('Invariant failed')};
const inspect=s=>{for(const value of [marker,list,pending,secret.slice(0,30)])if(String(s).includes(value))leaks++};
const at=(p,s)=>p.locator(s),box=p=>at(p,'dialog.transfer-dialog'),inside=(p,s)=>box(p).locator(s);
const button=(p,label)=>p.getByRole('button',{name:label,exact:true});
const runButton=p=>inside(p,'[data-run-transfer]');
const wait=async(p,selector)=>{await inside(p,selector).waitFor()};
const close=p=>inside(p,'[data-transfer-close]').click();
async function fresh(engine,offline){
 if(!browsers.has(engine))browsers.set(engine,await pw[engine].launch({headless:true,executablePath:engine==='chromium'?process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:undefined}));
 const browser=browsers.get(engine);
 const context=await browser.newContext({permissions:[],viewport:{width:390,height:844},hasTouch:true});
 context.setDefaultTimeout(60000);
 const p=await context.newPage();
 p.watch=false;
 context.on('request',r=>{
  inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()));
  if(!r.url().startsWith('http'))return;
  const url=new URL(r.url());
  if(url.origin!==new URL(root).origin||r.method()!=='GET'||(p.watch&&!offline&&!(url.pathname.includes('/assets/')&&!url.search)))unexpected++;
 });
 p.on('framenavigated',f=>inspect(f.url()));p.on('console',m=>inspect(m.text()));
 p.on('pageerror',e=>{inspect(e.message);errors++});
 await p.goto(root+'#review');await at(p,'.ui-switch select').selectOption('en');
 await at(p,'[data-open-transfer]').waitFor();
 const script=await at(p,'script[type=module]').getAttribute('src');
 entry??=script;check(entry===script);
 if(offline){
  await at(p,'.offline-panel summary').click();await at(p,'.offline-choice select').selectOption('N5');
  await button(p,'Download dictionary').click();await at(p,'[data-pack=N5]').waitFor({timeout:150000});
  await context.setOffline(true);await p.reload();await at(p,'[data-open-transfer]').waitFor();
  check(!await p.evaluate(()=>navigator.onLine));
 }
 return p;
}
async function dbState(p){
 const value=await p.evaluate(async()=>{
  const req=r=>new Promise((ok,no)=>{r.onsuccess=()=>ok(r.result);r.onerror=()=>no()});
  async function read(dbName,stores){
   const db=await req(indexedDB.open(dbName));
   try{
    const t=db.transaction(stores);
    return await Promise.all(stores.map(k=>req(t.objectStore(k).getAll())));
   }finally{db.close()}
  }
  const [cards,lessons,courses,held,settings]=await read('comprehensive-japanese-jlpt-study-v1',['cards','lessons','courses','held','settings']);
  const [active,history]=await read('jlpt-reading-exams-v1',['active','history']);
  const book=settings.find(v=>v?.words)??{words:[],lists:[]};
  const hash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(data,(_k,v)=>
   v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v))))).join(',');
  const edit=sessionStorage.getItem('jlpt-pending-exam-edits-v1');
  const prefs=['jlpt-study-goal-v1','jlpt-learning-level-v1','vocab-definition-language-v1','jlpt-dictionary-ui-language-v1','jlpt-vocab-theme','jlpt-search-hints'].map(key=>localStorage.getItem(key));
  const portable={lists:book.lists,words:book.words.map(({verified,...word})=>word)};
  return {study:await hash([cards,lessons,courses,held,prefs]),ratings:await hash(cards),exam:await hash([active,history,edit]),
   active:active.length,history:history.length,lessons:lessons.length,rated:cards[0]?.reviews.length??0,
   words:book.words.length,notes:book.words.filter(w=>w.note).length,senses:book.words[0]?.senses.length??0,
   book:await hash(portable),trusted:book.words.some(w=>w.verified),pending:!!edit};
 });
 return value;
}
async function exams(p){
 await button(p,'Exam practice').click();await button(p,'Start set').click();
 await button(p,'Submit set').click();await button(p,'Confirm submission').click();
 await at(p,'[data-exam-result]').waitFor();await button(p,'Back to sets').click();
 await button(p,'Start set').click();await button(p,'Flag question').click();
 await at(p,'.answer-grid button').first().click();await button(p,'Remove flag').waitFor();
 await at(p,'.answer-grid [aria-pressed=true]').waitFor();
 await p.waitForLoadState('networkidle');
 await button(p,'Due cards').click();
 await at(p,'[data-open-transfer]').waitFor();
 // An opaque stand-in makes any unintended session-storage write observable.
 await p.evaluate(v=>sessionStorage.setItem('jlpt-pending-exam-edits-v1',v),pending);
}
async function seed(p){
 await p.waitForLoadState('networkidle');
 await p.goto(root+'?entry=1207610');
 await at(p,'.addcard select').selectOption({label:'掛ける（かける）'});
 await at(p,'.entryhead [data-bookmark=new]').click();
 await at(p,'[data-word-note]').fill('<img src=x onerror=alert(1)>'+marker);
 for(const n of [3,4,5,11]){
  await at(p,'[data-sense-choice]').selectOption(String(n));await at(p,'[data-sense-note]').fill(marker+n);
 }
 await at(p,'[data-new-list]').fill(list);await at(p,'.book-editor fieldset button').click();
 await at(p,'[data-save-word]').click();await at(p,'.book-row').waitFor();await at(p,'.book-head button').click();
 await p.evaluate(async({courses,legacy,marker})=>{
  const req=r=>new Promise((ok,no)=>{r.onsuccess=()=>ok(r.result);r.onerror=()=>no()});
  const db=await req(indexedDB.open('comprehensive-japanese-jlpt-study-v1'));
  const t=db.transaction(['settings','lessons','cards','courses'],'readwrite');
  const done=new Promise((ok,no)=>{t.oncomplete=ok;t.onabort=no});
  const book=await req(t.objectStore('settings').get('personal-notebook-v1'));
  for(const course of courses){
   t.objectStore('courses').put(course);
   t.objectStore('lessons').put({...legacy.lessons.lessons[0],key:course.key});
   for(const [entryId,form,reading] of course.rows){
    if(entryId===1207610||book.words.length===5000)continue;
    book.words.push({id:crypto.randomUUID(),entryId,form,reading,snapshot:course.snapshot,signature:'c'.repeat(64),
     note:marker+book.words.length,senses:[],lists:[book.lists[0].id],levels:[course.level]});
   }
  }
  t.objectStore('settings').put(book,'personal-notebook-v1');
  for(const card of legacy.review.cards)t.objectStore('cards').put(card);
  await done;db.close();
 },{courses,legacy,marker});
 await p.waitForLoadState('networkidle');
 await p.goto(root+'#review');await at(p,'[data-open-transfer]').waitFor();
}
async function prepareDevice(p,source){
 if(source)await seed(p);
 await exams(p);
 if(source)await p.evaluate(()=>{
  for(const [k,v] of [['jlpt-study-goal-v1','23'],['jlpt-learning-level-v1','N5'],['vocab-definition-language-v1','ja'],['jlpt-vocab-theme','dark'],['jlpt-search-hints','off']])localStorage.setItem(k,v);
 });
 await p.waitForLoadState('networkidle');p.watch=true;
 await at(p,'[data-open-transfer]').click();await box(p).waitFor();
}
async function measure(p,engine,view){
 for(const width of [320,375,390,430,768]){
  await p.setViewportSize({width,height:844});
  const result=await box(p).evaluate(d=>{
   const controls=[...d.querySelectorAll('button,input:not([type=checkbox]),summary,.replace-record,.transfer-options label')].filter(e=>e.getClientRects().length);
   const rects=controls.map(e=>e.getBoundingClientRect());
   return {width:innerWidth,overflow:Math.max(d.scrollWidth-d.clientWidth,document.documentElement.scrollWidth-innerWidth),
    count:rects.length,minHeight:Math.min(...rects.map(r=>r.height)),minWidth:Math.min(...rects.map(r=>r.width))};
  });
  check(result.count>0&&result.minHeight>=44&&result.minWidth>=44&&result.overflow<=1);
  widths.push({engine,view,...result});
 }
 await p.setViewportSize({width:390,height:844});
}
async function create(p,includeBook=false,notes=false){
 check(!await inside(p,'[data-option=notebook]').isChecked());
 check(!await inside(p,'[data-option=notes]').isChecked()&&await inside(p,'[data-option=notes]').isDisabled());
 if(includeBook)await inside(p,'[data-option=notebook]').check();
 if(notes)await inside(p,'[data-option=notes]').check();
 await inside(p,'[data-passphrase]').fill(secret);await inside(p,'[data-passphrase-confirm]').fill(secret);
 const [download]=await Promise.all([p.waitForEvent('download'),runButton(p).click()]);
 check(download.suggestedFilename()==='jlpt-transfer.jlptx');
 const data=readFileSync(await download.path());await download.delete();
 check(data.subarray(0,8).toString()==='JLPTXFER'&&!data.includes(secret)&&!data.includes(marker)&&!data.includes(list));
 check(await inside(p,'[data-passphrase]').inputValue()===''&&await inside(p,'[data-passphrase-confirm]').inputValue()==='');
 return data;
}
async function choose(p,buffer,password=secret){
 await inside(p,'[data-transfer-input]').setInputFiles({name:'synthetic.jlptx',mimeType:'application/octet-stream',buffer});
 await inside(p,'[data-passphrase]').fill(password);
 await runButton(p).click();
}
async function preview(p,data){
 await choose(p,data);await wait(p,'[data-confirm]');
 check(await inside(p,'[data-state=conflict] .replace-record input:checked').count()===0);
 check(!await inside(p,'img,script').count());
}
async function confirm(p){
 await inside(p,'[data-confirm]').click();
 await wait(p,'[data-transfer-result]');
}
async function failure(p,file,password=secret){
 const before=await dbState(p);
 await choose(p,file,password);await wait(p,'[role=alert]');
 check(!await inside(p,'[data-confirm]').count()&&await inside(p,'[data-passphrase]').inputValue()==='');
 check(JSON.stringify(before)===JSON.stringify(await dbState(p)));
}
async function checkPrivate(p){
 const safe=await p.evaluate(async ({marker,secret,list})=>{
  const raw=JSON.stringify([location.href,history.state,localStorage,sessionStorage,await caches.keys()]);
  return !raw.includes(marker)&&!raw.includes(secret)&&!raw.includes(list)&&!globalThis.injected;
 },{marker,secret,list});
 check(safe);
}
const defenses=[];
async function recovery(basic,full,initial){
 const p=await fresh('chromium',false);
 try{
  const peer=await p.context().newPage();
  await peer.goto(root+'#review');await at(peer,'.daily-goal').waitFor();await peer.waitForLoadState('networkidle');
  await prepareDevice(p,false);
  phase='unsupported and oversized';
  await inside(p,'[data-transfer-mode=import]').click();
  await p.evaluate(()=>{
   const derive=SubtleCrypto.prototype.deriveKey;
   window.kdfCalls=0;
   SubtleCrypto.prototype.deriveKey=function(...args){window.kdfCalls++;return derive.apply(this,args)};
  });
  const blocked=Buffer.from(basic);blocked.writeUInt32BE(0xffffffff,10);
  await failure(p,blocked);await failure(p,Buffer.from('<script>throw Error()</script>'));
  const before=await dbState(p);
  await inside(p,'[data-transfer-input]').evaluate(input=>{
   const data=new DataTransfer();data.items.add(new File([new Uint8Array(16*1024*1024+64)],'oversized.jlptx'));
   input.files=data.files;input.dispatchEvent(new Event('change',{bubbles:true}));
  });
  await inside(p,'[data-passphrase]').fill(secret);await runButton(p).click();await wait(p,'[role=alert]');
  check(await p.evaluate(()=>window.kdfCalls===0));
  check(JSON.stringify(before)===JSON.stringify(await dbState(p)));
  defenses.push('Malformed and oversized files and out-of-policy KDF rejected before derivation');
  phase='interrupted';
  await preview(p,full);
  await p.evaluate(()=>{
   const put=IDBObjectStore.prototype.put;
   window.sawNotebook=false;window.interrupted=false;
   IDBObjectStore.prototype.put=function(value,key){
    if(key==='personal-notebook-v1')window.sawNotebook=true;
    if(this.name==='cards'){
     IDBObjectStore.prototype.put=put;window.interrupted=true;this.transaction.abort();
     throw Error('simulated interruption');
    }
    return put.apply(this,arguments);
   };
  });
  await inside(p,'[data-confirm]').click();await wait(p,'[role=alert]');
  check(await p.evaluate(()=>window.interrupted&&window.sawNotebook));
  check(JSON.stringify(before)===JSON.stringify(await dbState(p)));
  defenses.push('Interrupted mixed restore rolled back after notebook write');
  phase='concurrent';
  await preview(p,basic);
  await button(peer,'Edit goal').click();await at(peer,'.daily-goal input').fill('31');await button(peer,'Save goal').click();
  await p.waitForFunction(()=>localStorage.getItem('jlpt-study-goal-v1')==='31');
  const changed=await dbState(p);
  await inside(p,'[data-confirm]').click();await wait(p,'[role=alert]');
  check(JSON.stringify(changed)===JSON.stringify(await dbState(p))&&changed.study!==before.study);
  defenses.push('Separate tab edit invalidated preview');
  await peer.close();
  phase='rating conflict';
  await p.evaluate(async card=>{
   card.reviews[1].grade=1;
   const db=await new Promise((ok,no)=>{const r=indexedDB.open('comprehensive-japanese-jlpt-study-v1');r.onsuccess=()=>ok(r.result);r.onerror=()=>no()});
   await new Promise((ok,no)=>{const tx=db.transaction('cards','readwrite');tx.oncomplete=ok;tx.onabort=no;tx.objectStore('cards').put(card)});
   db.close();
  },legacy.review.cards[0]);
  const alternate=await dbState(p);
  await preview(p,basic);await confirm(p);
  const kept=await dbState(p);check(kept.ratings===alternate.ratings&&kept.ratings!==initial.ratings);
  await preview(p,basic);await inside(p,'[data-filter=conflict]').click();
  const rating=inside(p,'[data-state=conflict]').filter({hasText:legacy.review.cards[0].form});
  await rating.locator('input[type=checkbox]').check();await confirm(p);
  const result=await dbState(p);check(result.ratings===initial.ratings&&result.rated===initial.rated&&result.exam===before.exam);
  defenses.push('Local rating branch kept by default, explicit replacement retained exactly one history');
  phase='no crypto';
  await close(p);
  await p.evaluate(()=>Object.defineProperty(crypto,'subtle',{value:undefined,configurable:true}));
  await at(p,'[data-open-transfer]').click();await wait(p,'[role=alert]');
  check(!await runButton(p).count()&&!await inside(p,'a').count());
  defenses.push('Missing Web Crypto disabled encrypted actions without a plaintext fallback');
 }finally{await p.context().close()}
}
async function derived(p){
 await close(p);p.watch=false;
 await p.goto(root+'#learn/N5');await at(p,'[data-daily-plan]').waitFor();
 const plan=await at(p,'.daily-queue li').evaluateAll(rows=>rows.map(r=>[r.dataset.reason,r.querySelector('.queue-line > div').textContent]));
 await at(p,'[data-mastery-tab]').click();
 const counts=(await at(p,'.mastery-counts strong').allInnerTexts()).map(Number);
 check(plan.length>0&&counts.length===5&&counts.reduce((a,b)=>a+b,0)===courses.find(c=>c.level==='N5').rows.length);
 return JSON.stringify({counts,plan});
}
async function trial(from,to,offline){
 phase=from+' to '+to+' '+(offline?'offline':'online');
 const source=await fresh(from,offline),destination=await fresh(to,offline);
 try{
  phase='seed';await prepareDevice(source,true);await prepareDevice(destination,false);
  const initial=await dbState(source),empty=await dbState(destination);
  check(initial.words===5000&&initial.lessons===5&&initial.senses===4&&initial.rated===2);
  check(initial.active===1&&initial.history===1&&empty.active===1&&empty.history===1&&initial.pending&&empty.pending);
  if(!offline)await measure(source,from,'create');
  phase='export';
  const basic=await create(source),redacted=await create(source,true),full=await create(source,true,true);
  check(!basic.subarray(18,34).equals(full.subarray(18,34))&&!basic.subarray(34,46).equals(full.subarray(34,46)));
  check(JSON.stringify(initial)===JSON.stringify(await dbState(source)));
  await inside(destination,'[data-transfer-mode=import]').click();
  if(!offline)await measure(destination,to,'open');
  if(!offline&&from==='chromium')await recovery(basic,full,initial);
  phase='rejections';
  await failure(destination,full,randomUUID());
  const tampered=Buffer.from(basic);tampered[tampered.length-1]^=255;
  await failure(destination,tampered);await failure(destination,basic.subarray(0,-1));
  const future=Buffer.from(basic);future[8]=255;await failure(destination,future);
  phase='default';await preview(destination,basic);check(JSON.stringify(empty)===JSON.stringify(await dbState(destination)));
  if(!offline)await measure(destination,to,'preview');
  await confirm(destination);
  const plain=await dbState(destination);
  check(plain.words===0&&plain.study===initial.study&&plain.ratings===initial.ratings);
  phase='withheld';await preview(destination,redacted);await confirm(destination);
  const metadata=await dbState(destination);
  check(metadata.words===5000&&metadata.notes===0&&metadata.senses===0&&!metadata.trusted);
  phase='private';await preview(destination,full);
  check(await inside(destination,'[data-filter=conflict]').innerText().then(v=>v.includes('5000')));
  await inside(destination,'[data-filter=conflict]').click();
  check(!await inside(destination,'.progress-preview img,.progress-preview script').count());
  check((await inside(destination,'.progress-preview').textContent()).includes('<img src=x'));
  await inside(destination,'[data-cancel]').click();
  check(JSON.stringify(metadata)===JSON.stringify(await dbState(destination)));
  // A second clean destination avoids approving thousands of intentional
  // conflicts just to test a full private transfer.
  const clean=await fresh(to,offline);
  try{
   await prepareDevice(clean,false);
   const before=await dbState(clean);
   await inside(clean,'[data-transfer-mode=import]').click();
   await preview(clean,full);await confirm(clean);
   const copied=await dbState(clean);
   check(copied.book===initial.book&&copied.study===initial.study&&copied.senses===4&&!copied.trusted);
   check(copied.exam===before.exam&&copied.notes===5000);
   phase='repeated';await preview(clean,full);
   check((await inside(clean,'[data-confirm]').innerText()).endsWith(' 0'));
   await confirm(clean);await preview(clean,basic);await confirm(clean);
   await preview(clean,redacted);await confirm(clean);
   check(JSON.stringify(copied)===JSON.stringify(await dbState(clean)));
   phase='return leg';
   await inside(clean,'[data-transfer-mode=export]').click();
   const roundTrip=await create(clean,true,true);
   check(!roundTrip.equals(full));
   await inside(source,'[data-transfer-mode=import]').click();
   await preview(source,roundTrip);
   check((await inside(source,'[data-confirm]').innerText()).endsWith(' 0'));
   await confirm(source);
   check(JSON.stringify(initial)===JSON.stringify(await dbState(source)));
   await checkPrivate(clean);
   phase='derived learning';
   check(await derived(source)===await derived(clean));
   check((await dbState(clean)).exam===before.exam&&(await dbState(source)).exam===initial.exam);
  }finally{await clean.context().close()}
  check((await dbState(destination)).exam===empty.exam);
  await checkPrivate(source);await checkPrivate(destination);
  check(!leaks&&!unexpected&&!errors);
  cases.push({from,to,offline,levels:5,bookmarks:5000,senseNotes:4,reviewHistoryEqual:true,sourceUnchanged:true,
   examsUnchanged:true,defaultNotebookOmitted:true,metadataNotesOmitted:true,explicitPrivateRoundTrip:true,
   returnedToSource:true,derivedLearningEqual:true,repeatedNoOp:true,negativeCases:4,excludedPendingEdits:true});
  console.log('Passed',from,to,offline?'offline':'online');
 }finally{await source.context().close();await destination.context().close()}
}
try{
 for(const offline of [false,true])for(const [from,to] of pairs)await trial(from,to,offline);
 writeFileSync(resolve(out,'encrypted-transfer.json'),JSON.stringify({entry,root,cases,widths,leaks,unexpected,errors,defenses,
  engines:Object.fromEntries([...browsers].map(([k,b])=>[k,b.version()])),synthetic:true,emulated:true},null,2)+'\n');
}catch(e){
 console.error('Transfer check failed',phase,e.name,e.stack?.match(/transfer-browser.mjs:\d+:\d+/g),{leaks,unexpected,errors});
 process.exitCode=1;
}finally{for(const b of browsers.values())await b.close()}

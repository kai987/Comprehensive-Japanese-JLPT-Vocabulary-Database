/** Isolated browser test. Optionally serve a candidate under the public origin for real R2 CORS. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import roots from '../web/src/morioki-packs.json' with {type:'json'};

const [engine='chromium',candidate]=process.argv.slice(2);
const root='https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/';
const r2='https://jlpt-morioki-audio.kai987.workers.dev/v1/';
const pw=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await pw[engine].launch({headless:true});
const context=await browser.newContext({viewport:{width:375,height:812}});
const read=name=>readFileSync(new URL('../'+name,import.meta.url),'utf8');
const examples=read('scripts/expression-examples/drafts.jsonl').trim().split('\n').map(line=>JSON.parse(line)).filter(r=>r.id===2399890);
const urlRequests=[],errors=[];
const sha=text=>createHash('sha256').update(text).digest('hex');
function expected(kind,text){
 const key=sha((kind==='dictation'?'reading':kind)+'\n'+text);
 const ids=roots[kind];
 const index=ids[Math.floor(parseInt(key.slice(0,3),16)*ids.length/4096)];
 const {clips}=JSON.parse(read('web/public/morioki/v1/'+index+'.json'));
 return clips[key][2];
}
if(candidate){
 assert.equal(new URL(candidate).hostname,'127.0.0.1');
 await context.route(root+'**',async route=>{
  const path=route.request().url().slice(root.length);
  await route.fulfill({response:await context.request.get(candidate+path)});
 });
}
context.on('request',request=>{
 if(request.url().startsWith('http'))urlRequests.push(request);
});
await context.addInitScript(()=>{
 const make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);
 const state=window.audioProof={ended:[],started:[],active:0};
 URL.createObjectURL=blob=>{
  if(blob.type==='audio/mpeg'){
   state.active++;
   state.sha=blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b))
    .then(raw=>Array.from(new Uint8Array(raw),v=>v.toString(16).padStart(2,'0')).join(''));
  }
  return make(blob);
 };
 URL.revokeObjectURL=url=>{state.active--;drop(url)};
 const play=HTMLMediaElement.prototype.play;
 HTMLMediaElement.prototype.play=function(){
  state.started.push({rate:this.playbackRate,pitch:this.preservesPitch});
  this.addEventListener('ended',()=>state.ended.push(this.duration),{once:true,capture:true});
  return play.call(this);
 };
});
const page=await context.newPage();
page.on('pageerror',error=>errors.push(error.name));
const at=s=>page.locator(s),btn=(name,where=page)=>where.getByRole('button',{name,exact:true});
const heard=[];
async function play(scope,kind,text,slow=false){
 const before=urlRequests.length;
 const n=await page.evaluate(()=>window.audioProof.ended.length);
 const button=slow?'Play slowly':kind==='reading'?'Play reading':'Play sentence';
 assert.equal(await scope.locator('.playback').getAttribute('data-delivery'),'r2');
 await btn(button,scope).click();
 await page.waitForFunction(n=>window.audioProof.ended.length>n||document.querySelector('.listen [role=alert]'),n,{timeout:45000});
 assert.equal(await scope.locator('.listen [role=alert]').count(),0,await scope.locator('.listen').innerText());
 const result=await page.evaluate(async()=>({...window.audioProof,sha:await window.audioProof.sha}));
 assert.equal(result.sha,expected(kind,text));
 const media=urlRequests.slice(before).filter(r=>r.url().endsWith('.bin'));
 assert.equal(media.length,1);
 assert.ok(media[0].url().startsWith(r2));
 assert.equal((await media[0].response()).status(),206);
 assert.equal(result.active,0);
 assert.ok(result.ended.at(-1)>.1);
 assert.equal(result.started.at(-1).rate,slow ? .65 : 1);
 assert.ok(result.started.at(-1).pitch);
 heard.push([kind,slow?'slow':'normal',result.ended.at(-1)]);
}
try{
 await page.goto(root+'?entry=1514320');
 await at('.ui-switch select').selectOption('en');
 await at('.entryhead .listen').waitFor();
 assert.equal(urlRequests.filter(r=>r.url().includes('/morioki/')||r.url().startsWith(r2)).length,0);
 await play(at('.entryhead'),'reading','あるく');
 await play(at('.entryhead'),'reading','あるく',true);
 // Both readings here used to require a local helper.
 await page.goto(root+'?entry=1034240');
 const pair=at('.entryhead .addcard select');
 for(const [i,reading] of ['オクターブ','オクターヴ'].entries()){
  await pair.selectOption(String(i));
  await play(at('.entryhead'),'reading',reading,i===1);
 }
 await page.goto(root+'?entry=2399890');
 await at('[data-expression-example="1"]').waitFor();
 await play(at('.entryhead'),'reading','みみにはいる');
 for(const ex of examples){
  const section=at('[data-expression-example="'+ex.sense+'"]');
  assert.equal(await section.locator('.example [lang=ja]').textContent(),ex.ja);
  await play(section,'sentence',ex.ja,ex.sense===2);
 }
 assert.equal(examples.length,2);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.goto(root+'#review');
 await btn('Practice').click();
 await at('.practice-modes button').filter({hasText:'Dictation and shadowing'}).click();
 await btn('Start practice').click();
 const marker='PRIVATE-MORIOKI-31415';
 await at('.dictation-answer input').fill(marker);
 await btn('Play sentence').click();
 await btn('Stop playback').click();
 assert.ok(await btn('Check kana').isDisabled());
 await play(at('[data-dictation]'),'dictation','かれはあるくのがはやい。');
 assert.ok(await btn('Check kana').isEnabled());
 if(process.env.ALL_DICTATION==='1'){
  const prompts=JSON.parse(read('web/src/dictation.json'));
  for(const level of ['N5','N4','N3','N2','N1']){
   if(level!=='N5'){
    await at('.practice-setup select').selectOption(level);
    await btn('Start practice').click();
   }
   for(const [i,row]of prompts.filter(x=>x.level===level).entries()){
    await at('[data-dictation="'+row.source+'"]').waitFor();
    if(level!=='N5'||i>0)await play(at('[data-dictation]'),'dictation',row.kana,i===2);
    await at('.dictation-answer input').fill(row.reading);
    await btn('Check kana').click();
    await at('.feedback').filter({hasText:'Correct'}).waitFor();
    await btn(i===4?'Back to practice':'Next question').click();
   }
  }
  assert.equal(heard.filter(([kind])=>kind==='dictation').length,25);
 }
 assert.ok(urlRequests.every(r=>r.method()==='GET'&&!r.url().includes(marker)&&
  (new URL(r.url()).origin===new URL(root).origin||r.url().startsWith(r2))));
 const external=urlRequests.filter(r=>r.url().startsWith(r2));
 // An immediately stopped dictation attempt can be cancelled before or after fetch.
 assert.ok(external.length===heard.length||external.length===heard.length+1);
 for(const req of external){
  assert.match(req.url().slice(r2.length),/^[a-f0-9]{64}\.bin$/);
  const headers=await req.allHeaders();
  assert.match(headers.range,/^bytes=\d+-\d+$/);
  assert.ok(!headers.referer&&!headers.cookie);
  const response=await req.response();
  if(response)assert.equal(response.status(),206);
  else assert.ok(req.failure());
 }
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({engine,version:browser.version(),target:candidate?'preview':'live',heard,errors}));
}finally{await browser.close()}

/** Real catalog and app, isolated synthetic speech and microphone. Never call a hardware input. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import prompts from '../web/src/dictation.json' with {type:'json'};
import fixture from '../web/tests/fixtures/progress-v201.json' with {type:'json'};

const [root,out,mode='online']=process.argv.slice(2);
if(!out||!['online','packs','full'].includes(mode))throw Error('Usage: listening-pronunciation.mjs URL OUTPUT [online|packs|full]');
mkdirSync(out,{recursive:true});
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,args:['--use-fake-device-for-media-stream'],
 executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
const desktop={width:1240,height:900},mobile={width:375,height:812};
const context=await browser.newContext({viewport:desktop});
await context.addInitScript(()=>{
 const calls=[],streams=[],urls=new Set(),NativeAudio=window.AudioContext;
 const state=window.testAudio={mode:'ok',calls,tracks:[],streams,urls,cancelled:0,mic:'deny',requests:0,queries:[]};
 Object.defineProperty(window,'speechSynthesis',{get(){throw Error('Browser voice used')}});
 const original=window.fetch.bind(window);
 window.fetch=async(url,options)=>{
  if(url!=='http://127.0.0.1:18101/v1/morioki')return original(url,options);
  const data=JSON.parse(options.body);
  if(options.method!=='POST'||options.redirect!=='error'||options.credentials!=='omit'||options.referrerPolicy!=='no-referrer'||
     options.cache!=='no-store'||Object.keys(data).sort().join()!=='rate,reading')throw Error('Unexpected playback request');
  state.queries.push(data);
  if(state.mode==='throw')throw Error('Helper unavailable');
  if(state.mode==='missing')return new Response(null,{status:409});
  if(state.mode==='engine')return new Response(null,{status:503});
  if(state.mode==='loading')await new Promise(resolve=>{state.release=resolve});
  return new Response(new Uint8Array(64),{headers:{'Content-Type':'audio/wav','Content-Length':'64'}});
 };
 class TestAudio{
  async resume(){}
  async close(){state.cancelled++}
  async decodeAudioData(){
   if(state.mode==='error')throw Error('Invalid audio');
   return {duration:.012,...state.queries.at(-1)};
  }
  createBufferSource(){
   return {connect(){},start(){
    calls.push({rate:this.buffer.rate,text:this.buffer.reading,time:performance.now()});
    if(state.mode==='hold'){state.held=this;return}
    setTimeout(()=>this.onended(),12);
   }};
  }
 }
 state.TestAudio=window.AudioContext=TestAudio;
 // An unconnected stream can produce only a WebM header. Feed a synthetic tone to the test stream.
 Object.defineProperty(navigator,'mediaDevices',{value:{async getUserMedia(){
  state.requests++;
  if(state.mic==='deny')throw new DOMException('Denied','NotAllowedError');
  if(state.mic==='wait')await new Promise(resolve=>{state.grant=resolve});
  const ctx=state.ctx??=new NativeAudio(),node=ctx.createMediaStreamDestination();
  const tone=ctx.createOscillator(),gain=ctx.createGain();
  gain.gain.value=.02;
  tone.connect(gain).connect(node);
  tone.start();tone.stop(ctx.currentTime+7);
  streams.push(node);
  state.tracks.push(...node.stream.getTracks());
  return node.stream;
 }}});
 const make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);
 URL.createObjectURL=blob=>{const url=make(blob);if(blob.type.startsWith('audio/'))urls.add(url);return url};
 URL.revokeObjectURL=url=>{urls.delete(url);drop(url)};
});
const page=await context.newPage(),at=s=>page.locator(s),btn=name=>page.getByRole('button',{name,exact:true});
page.setDefaultTimeout(35000);
const marker='PRIVATE-DICT-250-923',hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const errors=[],checks=[],levels=['N5','N4','N3','N2','N1'],completed=[];
let leaks=0,posts=0,external=0,probes=0,phase='start';
function inspect(s){if(String(s).includes(marker))leaks++}
page.on('console',m=>{
 inspect(m.text());
 if(['warning','error'].includes(m.type())){
  if(m.location().url.endsWith('/api/manifest'))probes++;
  else errors.push(m.type());
 }
});
page.on('pageerror',e=>{inspect(e.message);errors.push(e.name)});
page.on('framenavigated',frame=>inspect(frame.url()));
context.on('request',r=>{
 inspect(r.url());inspect(r.postData());inspect(JSON.stringify(r.headers()));
 if(!r.url().startsWith('http'))return;
 if(r.method()!=='GET')posts++;
 if(new URL(r.url()).origin!==new URL(root).origin)external++;
});
const set=spec=>page.evaluate(spec=>{Object.assign(window.testAudio,spec)},spec);
const calls=()=>page.evaluate(()=>window.testAudio.calls);
const voice=local=>page.evaluate(local=>{
 window.AudioContext=local?window.testAudio.TestAudio:undefined;
},local);
const proof=async(name,locator=at('.practice-round'))=>{
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert.equal(await at('vite-error-overlay').count(),0);
 await locator.screenshot({path:resolve(out,name+'.png')});
};
const idle=async()=>page.waitForFunction(()=>window.testAudio.tracks.every(t=>t.readyState==='ended')&&!window.testAudio.urls.size);
const practice=async()=>{
 await page.goto(new URL('#review',root).href);
 await btn('Practice').click();
 await at('.practice-setup').waitFor();
};
const start=async(level='N5')=>{
 await at('.practice-modes button').filter({hasText:'Dictation and shadowing'}).click();
 await at('.practice-setup select').selectOption(level);
 await btn('Start practice').click();
 await at('[data-dictation]').waitFor();
};
async function backup(){
 const wait=page.waitForEvent('download');
 await at('[data-export-all]').click();
 const raw=readFileSync(await (await wait).path(),'utf8');
 inspect(raw);
 return JSON.parse(raw).data;
}
async function snapshot(){
 const value=await page.evaluate(async()=>{
  const data={};
  for(const {name} of await indexedDB.databases()){
   const db=await new Promise((ok,no)=>{
    const req=indexedDB.open(name);req.onsuccess=()=>ok(req.result);req.onerror=no;
   });
   const stores=[...db.objectStoreNames];
   data[name]=await Promise.all(stores.map(key=>new Promise((ok,no)=>{
    const req=db.transaction(key).objectStore(key).getAll();
    req.onsuccess=()=>ok(req.result);req.onerror=no;
   })));
   db.close();
  }
  return {data,local:{...localStorage},session:{...sessionStorage},history:history.state,url:location.href};
 });
 inspect(JSON.stringify(value));
 return hash(value);
}
const input=at('.dictation-answer input');
// Exercise the optional local transport with the same deterministic failures and
// controlled stop/end events even when a hosted clip is available.
async function chooseLocal(){
 const setup=at('.voice-setup');
 await setup.locator('summary').click();
 await setup.locator('input').check();
 await setup.locator('summary').click();
 assert.equal(await at('.playback').getAttribute('data-delivery'),'local');
}
async function exercise(level){
 const rows=prompts.filter(r=>r.level===level);
 await start(level);
 for(const [index,row] of rows.entries()){
  phase=mode+' '+level+' #'+(index+1);
  await at('[data-dictation="'+row.source+'"]').waitFor();
  assert.equal(await at('[data-transcript]').count(),0);
  assert.equal(await input.inputValue(),'');
  await input.fill(index%2?row.reading:row.reading.replace(/[ぁ-ゖ]/g,c=>String.fromCharCode(c.charCodeAt(0)+96)));
  assert.ok(await btn('Check kana').isDisabled());
  await chooseLocal();
  await btn(index%2?'Play slowly':'Play sentence').click();
  await btn('Check kana').click();
  const last=(await calls()).at(-1);
  assert.equal(last.text,row.kana);assert.equal(last.rate,index%2 ? .65 : 1);
  await at('.feedback').filter({hasText:'Correct'}).waitFor();
  assert.equal(await at('.gap-sentence').textContent(),row.ja);
  assert.match(await at('[data-transcript] a').getAttribute('href'),new RegExp('/'+row.source+'$'));
  assert.ok((await at('[data-transcript]').innerText()).includes('#'+row.id+' · Sense '+row.sense));
  assert.ok(await at('[data-pitch-source=dictionary] [data-pitch-pattern]').count()>0);
  assert.equal(await at('[data-review]').count(),0);
  assert.match(await at('.speech-label').innerText(),/morioki.*AivisSpeech.*synthesized/);
  if(!index){
   await at('.pitch-contour button').first().click();
   assert.match(await at('.pitch-contour button').first().innerText(),/1 · /);
  }
  await btn(index===4?'Back to practice':'Next question').click();
  completed.push(row.source);
 }
}
async function media(){
 phase='visual route';
 await voice(false);await start();
 await at('[data-audio-source=unavailable]').waitFor();
 assert.equal(await btn('Play sentence').count(),0);
 await btn('Reveal transcript and repeat').click();
 await at('[data-transcript]').waitFor();assert.equal(await at('.feedback').count(),0);
 await proof('read-without-audio');
 await voice(true);
 await btn('Next question').click();
 await at('[data-audio-source=morioki]').waitFor();
 await chooseLocal();
 checks.push('no Web Audio, visual route, restored playback');
 phase='failure and privacy';
 const initial=await snapshot();
 await input.fill(marker);
 await page.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
 assert.equal(await input.inputValue(),'');
 await input.fill(marker);
 for(const mode of ['throw','missing','engine','error']){
  await set({mode});await btn(mode==='throw'?'Play sentence':'Retry · Play sentence').click();
  await at('.listen [role=alert]').waitFor();
  assert.ok(await btn('Check kana').isDisabled());
  if(mode==='missing')assert.match(await at('.listen [role=alert]').innerText(),/Install morioki/);
  if(mode==='engine')assert.match(await at('.listen [role=alert]').innerText(),/Start AivisSpeech/);
 }
 await set({mode:'loading'});await btn('Retry · Play sentence').click();
 await page.waitForFunction(()=>!!window.testAudio.release);
 const normal=at('.listen button[data-rate="1"]'),slow=at('.listen button[data-rate="0.65"]');
 assert.equal(await normal.innerText(),'Loading');
 assert.equal(await slow.innerText(),'Play slowly');
 assert.equal(await at('.listen button').count(),2);
 await btn('Stop playback').click();await page.evaluate(()=>window.testAudio.release());
 assert.ok(await btn('Check kana').isDisabled());
 await set({mode:'hold'});await btn('Play sentence').click();await page.waitForFunction(()=>!!window.testAudio.held);await btn('Stop playback').click();
 await page.evaluate(()=>window.testAudio.held.onended());
 assert.ok(await btn('Check kana').isDisabled());
 assert.equal(await at('.feedback').count(),0);
 await set({mode:'ok'});await btn('Play slowly').click();await btn('Check kana').click();
 await at('.dictation-answer [role=status]').filter({hasText:'Listen again'}).waitFor();
 assert.equal(await snapshot(),initial);
 assert.ok((await calls()).every(c=>!c.text.includes(marker)));
 checks.push('failure, stale end, retry, response absent from speech and storage');
 phase='replay';
 await input.fill('');
 const count=(await calls()).length;
 const requests=await page.evaluate(()=>window.testAudio.queries.length);
 await at('.repeat-controls select').first().selectOption('2');
 await at('.repeat-controls select').last().selectOption('1');
 await btn('Play slowly').click();
 await page.waitForFunction(n=>window.testAudio.calls.length===n+2,count);
 assert.equal(await page.evaluate(()=>window.testAudio.queries.length),requests+1);
 const [first,second]=(await calls()).slice(-2);
 assert.ok(second.time-first.time>=990&&first.rate===.65&&second.rate===.65&&first.text===second.text);
 await btn('Play sentence').click();
 await at('.listen [role=status]').filter({hasText:'Your turn'}).waitFor();
 assert.equal(await normal.innerText(),'Your turn');
 await btn('Stop playback').click();
 await page.waitForTimeout(1100);
 assert.equal((await calls()).length,count+3);
 await proof('dictation-desktop');
 await page.setViewportSize(mobile);
 await proof('dictation-mobile');
 await btn('Reveal transcript and repeat').click();
 await at('[data-transcript]').waitFor();
 await proof('shadowing-mobile');await page.setViewportSize(desktop);
 checks.push('normal and slow, repeat interval, stop in pause');
 phase='microphone';
 const record=btn('Record pronunciation'),cancel=btn('Cancel recording');
 assert.equal(await page.evaluate(()=>window.testAudio.requests),0);
 await record.click();
 await at('.recorder [role=alert]').waitFor();
 await set({mic:'wait'});await btn('Retry · Record pronunciation').click();await cancel.click();
 await page.evaluate(()=>window.testAudio.grant());
 await page.waitForFunction(()=>window.testAudio.tracks.length>0);await idle();
 await set({mic:'allow'});await record.click();await btn('Stop recording').waitFor();
 assert.ok(await btn('Play sentence').isDisabled());
 await cancel.click();await idle();
 await record.click();await btn('Stop recording').waitFor();
 await page.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
 await idle();assert.equal(await at('.recorder audio').count(),0);
 await record.click();await btn('Stop recording').waitFor();await page.waitForTimeout(1200);
 await btn('Stop recording').click();await btn('Play recording').waitFor();
 assert.match(await at('.recorder audio').getAttribute('src'),/^blob:/);
 const playback=at('.recording-player'),media=at('.recording-player audio');
 const geometry=()=>at('.recorder .listen-control').evaluateAll(nodes=>nodes.map(n=>[n.offsetLeft,n.offsetTop,n.offsetWidth,n.offsetHeight]));
 const recordedBounds=await geometry();
 assert.deepEqual(recordedBounds.map(row=>row[3]),[44,44,44,44]);
 assert.equal(await media.evaluate(el=>el.controls),false);
 const beforeReplay=await page.evaluate(()=>window.testAudio.queries.length);
 await btn('Play recording').click();
 await playback.locator('[data-state=playing][data-rate="1"]').waitFor();
 assert.deepEqual(await geometry(),recordedBounds);
 await btn('Replay slowly').click();
 await playback.locator('[data-state=playing][data-rate="0.65"]').waitFor();
 assert.equal(await media.evaluate(el=>el.playbackRate),.65);
 assert.deepEqual(await geometry(),recordedBounds);
 await btn('Stop playback').press('Enter');
 assert.ok(await media.evaluate(el=>el.paused));
 await page.getByRole('slider',{name:'Recording position'}).press('ArrowRight');
 assert.ok(await media.evaluate(el=>el.currentTime>0));
 await page.getByRole('slider',{name:'Recording volume'}).press('ArrowLeft');
 assert.equal(await media.evaluate(el=>el.volume),.99);
 await btn('Play recording').click();
 await playback.locator('[data-state=playing]').waitFor();
 await btn('Play recording').waitFor();
 assert.equal(await page.evaluate(()=>window.testAudio.queries.length),beforeReplay);
 await set({mode:'hold'});
 await btn('Play sentence').click();
 await at('.playback > .listen [data-state=playing]').waitFor();
 await btn('Replay slowly').click();
 await playback.locator('[data-state=playing]').waitFor();
 assert.equal(await btn('Play sentence').count(),1);
 await btn('Play sentence').click();
 await at('.playback > .listen [data-state=playing]').waitFor();
 assert.ok(await media.evaluate(el=>el.paused));
 await btn('Stop playback').click();await set({mode:'ok'});
 await btn('Play recording').click();await playback.locator('[data-state=playing]').waitFor();
 await btn('Delete recording').click();await idle();
 assert.equal(await playback.count(),0);
 checks.push('recording playback, slow speed, stable controls, keyboard stop, seeking and mutual exclusion');
 const startTime=Date.now();
 await record.click();await btn('Play recording').waitFor({timeout:11000});
 assert.ok(Date.now()-startTime>=5900);
 await btn('Play recording').click();await playback.locator('[data-state=playing]').waitFor();
 await btn('Next question').click();await idle();
 await btn('Reveal transcript and repeat').click();await record.click();await btn('Stop recording').waitFor();
 await btn('End practice').click();await idle();
 checks.push('denied, cancelled, late grant, stop, six-second cap, URL revocation, release on pagehide and exit');
 phase='word listening';
 await at('.practice-modes button').filter({hasText:'Listen and repeat'}).click();await btn('Start practice').click();
 await chooseLocal();
 await set({mode:'error'});await btn('Play reading').click();await at('.listen [role=alert]').waitFor();
 assert.equal(await at('.answer-grid button:enabled').count(),0);
 await set({mode:'ok'});await btn('Retry · Play reading').click();await at('.answer-grid button:enabled').first().waitFor();
 await set({mode:'error'});await btn('Play slowly').click();await at('.listen [role=alert]').waitFor();
 assert.equal(await at('.answer-grid button:enabled').count(),0);
 await btn('Switch to reading').click();
 assert.equal(await at('.practice-modes button').first().getAttribute('aria-pressed'),'true');
 await set({mode:'ok'});
 checks.push('word answer enabled only after successful playback');
}
try{
 await page.goto(new URL('#review',root).href);
 await at('.ui-switch select').selectOption('en');
 await at('.metrics').waitFor();
 const title=await page.title();
 assert.match(title,/Japanese Vocabulary Database/);
 assert.equal(page.url(),new URL('#review',root).href);
 const catalog=await page.evaluate(async()=> (await (await fetch('./data/manifest.json')).json()).version);
 for(const value of [fixture.review,fixture.lessons]){
  await at('.progress-backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(value))});
  await at('[data-confirm]').click();
  await at('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
 }
 await page.reload();
 const original=await backup();
 assert.equal(original.lessons[0].best,9);
 assert.deepEqual(original.review.cards,fixture.review.cards);
 if(mode==='online'){
  phase='dictionary';
  await page.goto(root);
  await at('.offline-panel summary').click();
  await btn('Download dictionary').waitFor();
  await at('.offline-choice select').selectOption('');
  await btn('Download dictionary').waitFor();
  checks.push('full download action survives reselect');
  await page.goto(new URL('?entry=1514320',root).href);
  await at('.entryhead .listen').waitFor();
  assert.equal(await page.evaluate(()=>window.testAudio.queries.length),0);
  await at('.voice-setup summary').click();
  assert.equal(await at('.voice-setup [download]').getAttribute('href'),'./morioki.py');
  await at('.voice-setup summary').click();
  assert.equal(await page.evaluate(()=>window.testAudio.queries.length),0);
  await chooseLocal();
  const controls=at('.entryhead .listen-control');
  const bounds=()=>controls.evaluateAll(items=>items.map(x=>[x.offsetLeft,x.offsetTop,x.offsetWidth,x.offsetHeight]));
  const idleBounds=await bounds();
  assert.deepEqual(idleBounds.map(b=>b[3]),[44,44,44]);
  await set({mode:'hold'});
  await btn('Play reading').click();
  await page.waitForFunction(()=>window.testAudio.calls.length===1);
  assert.equal(await btn('Stop playback').innerText(),'Playing');
  assert.deepEqual(await bounds(),idleBounds);
  assert.equal((await calls()).at(-1).text,'あるく');
  await btn('Play slowly').click();await page.waitForFunction(()=>window.testAudio.calls.length===2);
  assert.equal((await calls()).at(-1).rate,.65);
  assert.equal(await btn('Stop playback').getAttribute('data-rate'),'0.65');
  assert.deepEqual(await bounds(),idleBounds);
  await btn('Stop playback').press('Enter');
  assert.deepEqual(await bounds(),idleBounds);
  assert.equal(await btn('Play slowly').count(),1);
  await set({mode:'ok'});
  checks.push('equal-height buttons, in-place state, switching speed and Enter to stop');
  await proof('dictionary-voice',at('.entryhead'));
  phase='lesson';
  await page.goto(new URL('#learn/N5/1',root).href);
  await at('.word-title').waitFor();
  await chooseLocal();
  const previous=(await calls()).length;
  await btn('Play slowly').click();
  await page.waitForFunction(n=>window.testAudio.calls.length>n,previous);
  assert.equal((await calls()).at(-1).rate,.65);
  checks.push('dictionary and lesson playback');
  await practice();await media();
  await at('.practice-setup').waitFor();
  for(const level of levels)await exercise(level);
 }else{
  for(const pack of mode==='full'?['']:levels){
   phase='download '+(pack||'full');
   await context.setOffline(false);
   await page.goto(root);await page.reload();
   await at('.offline-panel summary').click();
   await at('.offline-choice select').selectOption(pack);
   await btn('Download dictionary').click();
   await at('.offline-current strong').waitFor({timeout:850000});
   await at('.offline-actions .secondary').waitFor({timeout:850000});
   if(pack)await at('.offline-current strong').filter({hasText:pack}).waitFor();
   await context.setOffline(true);await page.reload();await practice();
   assert.ok(await page.evaluate(async()=> (await fetch('./morioki.py')).ok));
   if(pack)assert.equal(await at('.practice-setup select option:enabled').count(),1);
   for(const level of pack?[pack]:levels)await exercise(level);
   checks.push((pack||'full')+' offline with real download');
  }
 }
 assert.deepEqual(completed,prompts.map(row=>row.source));
 await btn('Due cards').click();
 assert.deepEqual(await backup(),original);
 assert.deepEqual(errors,[]);
 inspect(JSON.stringify(await page.evaluate(()=>window.testAudio.queries)));
 assert.equal(leaks+external+posts,0);
 const report={root,title,mode,catalog,browser:browser.version(),desktop,mobile,completed,checks,
  media:'Simulated local morioki helper, Web Audio test tone and browser recording replay. No hardware microphone or audible test.',
  unchangedBackup:hash(original),leaks,external,posts,errors,localApiProbes:probes};
 writeFileSync(resolve(out,'listening-'+mode+'.json'),JSON.stringify(report,null,2)+'\n');
 console.log('Passed',mode,completed.length,'source prompts',checks);
}catch(e){console.error('Stage',phase);throw e}finally{await browser.close()}

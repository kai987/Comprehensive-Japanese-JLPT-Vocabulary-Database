import assert from 'node:assert/strict';
import {performance} from 'node:perf_hooks';
import {readFile,writeFile,mkdtemp,rm,readdir,stat} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {tmpdir} from 'node:os';
import {createRequire} from 'node:module';
const [catalogDir,output]=process.argv.slice(2);
const root=resolve(catalogDir),base=resolve('baseline');
const old=await import(pathToFileURL(join(base,'web/src/review.ts')).href);
const cur=await import('../web/src/review.ts');
const {createRequestQueue}=await import('../web/src/request-queue.ts');
const sdk=await import('../web/public/sdk/v1/client.mjs');
const now=Date.parse('2026-12-07T00:00:00Z'),hash='a'.repeat(64);
const entry={id:1,forms:['甲'],readings:['こう'],pairs:[{form:'甲',reading:'こう'}],senses:[{id:1,pos:['n'],glosses:[{lang:'eng',kind:null,text:'first'}],restrictions:[],notes:[]}]};
const original=await cur.makeCard(entry,entry.pairs[0],hash,now);
const histories=[];
for(let k=0;k<4;k++){let c=original;for(let i=0;i<8;i++)c=cur.appendReview(c,1+(i+k)%4,cur.replay(c).due.getTime());histories.push(c)}
const cards=Array.from({length:2000},(_,i)=>({...histories[i%4],key:cur.cardKey(i+1,'甲','こう'),entryId:i+1}));
const ticks=Array.from({length:12},(_,i)=>now+i*86400000*30);
const measure=async fn=>{const t=performance.now();const value=await fn();return {ms:Math.round((performance.now()-t)*100)/100,value}};
const oldQueue=await measure(()=>ticks.map(t=>old.dueCards(cards,t).map(c=>c.key)));
const newQueue=await measure(()=>{const s=cur.scheduleCards(cards);return ticks.map(t=>cur.dueFromSchedule(s,t).map(c=>c.key))});
assert.deepEqual(newQueue.value,oldQueue.value);
const samples=cards.slice(0,64);
const oldPreview=await measure(()=>samples.map(c=>old.preview(c,old.replay(c).due.getTime())));
const newPreview=await measure(()=>samples.map(c=>cur.preview(c,cur.replay(c).due.getTime())));
assert.deepEqual(newPreview.value,oldPreview.value);
const require=createRequire(resolve('web/package.json'));await import(pathToFileURL(require.resolve('fake-indexeddb/auto')).href);
const first=await measure(()=>cur.importCards(cur.backup(cards)));
assert.equal(first.value,cards.length);
const again=await measure(()=>cur.importCards(cur.backup(cards)));
assert.equal(again.value,cards.length);
const persisted=await cur.loadCards();
assert.deepEqual(persisted.slice().sort((a,b)=>a.key.localeCompare(b.key)),cards.slice().sort((a,b)=>a.key.localeCompare(b.key)));
const q=createRequestQueue(3,32);let ran=0,peak=0,active=0;
for(let group=0;group<50;group++){
 const controllers=Array.from({length:25},()=>new AbortController());
 const pending=controllers.map((c,i)=>q.run(async()=>{ran++;active++;peak=Math.max(peak,active);await new Promise(r=>setTimeout(r,1));active--;return i},c.signal).then(v=>({v}),e=>({error:e.name})));
 // Half the bursts cancel before work starts; half allow the three active
 // slots to begin so cancellation cannot accidentally release those slots.
 if(group%2===1)await Promise.resolve();
 controllers.slice(0,-1).forEach(c=>c.abort());
 const result=await Promise.all(pending);
 assert.ok(result.slice(0,-1).every(x=>x.error==='AbortError'));assert.equal(result.at(-1).v,24);
}
await Promise.resolve();
assert.equal(peak,3);assert.equal(q.stats().queued,0);assert.equal(q.stats().active,0);
// SDK prefix candidate is experimental only. Pinned shared v1 bytes stay unchanged.
const temp=await mkdtemp(join(tmpdir(),'sdk-prefix-'));
let sdkReport;
try{
 let source=await readFile('web/public/sdk/v1/client.mjs','utf8');
 const before='return {rows,words};',after='return {rows,words,sorted:rows.every((r,i)=>!i||compareCodepoints(rows[i-1][0],r[0])<=0)};';
 assert.ok(source.includes(before));source=source.replace(before,after);
 const helper=`function compareCodepoints(a,b){
  if(a===b)return 0;let i=0,j=0;
  while(i<a.length&&j<b.length){const x=a.codePointAt(i),y=b.codePointAt(j);if(x!==y)return x-y;i+=x>65535?2:1;j+=y>65535?2:1}
  return a.length-i-(b.length-j)
 }
 function* prefixRows(shard,word){
  const rows=shard.rows;if(!shard.sorted){yield* rows;return}
  let lo=0,hi=rows.length;while(lo<hi){const mid=(lo+hi)>>>1;if(compareCodepoints(rows[mid][0],word)<0)lo=mid+1;else hi=mid}
  for(let i=lo;i<rows.length&&rows[i][0].startsWith(word);i++)yield rows[i]
 }
 `;
 assert.ok(source.includes('function findIn(shard,q,prefix=false){'));
 source=source.replace('function findIn(shard,q,prefix=false){',helper+'function findIn(shard,q,prefix=false){');
 assert.ok(source.includes('prefix?shard.rows:'));source=source.replace('prefix?shard.rows:','prefix?prefixRows(shard,word):');
 const file=join(temp,'candidate.mjs');await writeFile(file,source);
 const candidate=await import(pathToFileURL(file).href);
 const manifest=JSON.parse(await readFile(join(root,'manifest.json'),'utf8'));
 const dir=join(root,manifest.version,'search');
 const sizes=await Promise.all((await readdir(dir)).map(async name=>({name,size:(await stat(join(dir,name))).size})));
 const queries=[];
 for(const {name} of sizes.sort((a,b)=>b.size-a.size).slice(0,8)){
  const rows=JSON.parse(await readFile(join(dir,name),'utf8'));
  for(let i=0;i<24;i++){const r=rows[Math.floor(i*(rows.length-1)/23)];queries.push({word:[...r[0]].slice(0,1+i%4).join(''),reading:i%4===0?r[3]:''})}
 }
 const fetchImpl=async input=>{try{const p=new URL(input).pathname.split('/data/')[1];return new Response(await readFile(join(root,p)))}catch{return new Response('',{status:404})}};
 const snapshots=await Promise.all([sdk,candidate].map(x=>x.createVocabularyClient({baseUrl:'https://fixture.invalid/',fetchImpl,cacheEntries:12}).openSnapshot()));
 const exercise=async s=>{const result=[];for(const query of queries)result.push(await s.search(query,20));return result};
 const cold=[];
 for(const s of snapshots)cold.push(await measure(()=>exercise(s)));
 assert.deepEqual(cold[0].value,cold[1].value);
 const warm=[[],[]];
 for(let i=0;i<3;i++)for(const k of (i%2?[1,0]:[0,1])){
  const r=await measure(()=>exercise(snapshots[k]));assert.deepEqual(r.value,cold[0].value);warm[k].push(r.ms)
 }
 for(const query of queries.slice(0,24))assert.deepEqual(await snapshots[0].lookup(query),await snapshots[1].lookup(query));
 const median=xs=>xs.slice().sort((a,b)=>a-b)[1];
 sdkReport={queries:queries.length,equivalent:true,cold_ms:cold.map(x=>x.ms),warm_ms:warm,median_ms:warm.map(median),production_sdk_changed:false};
}finally{await rm(temp,{recursive:true,force:true})}
const report={scope:'real public dictionary SDK prefix experiment; synthetic 2000 cards x 8 reviews; fake IndexedDB; bounded request queue',
 equivalent:true,review:{cards:cards.length,events:cards.length*8,ticks:ticks.length,queue_baseline_ms:oldQueue.ms,queue_candidate_ms:newQueue.ms,preview_baseline_ms:oldPreview.ms,preview_candidate_ms:newPreview.ms,import_first_ms:first.ms,import_unchanged_ms:again.ms},
 request_queue:{submitted:1250,obsolete_cancelled:1200,executed:ran,peak_active:peak,final_queue:q.stats()},sdk:sdkReport};
await writeFile(output,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));

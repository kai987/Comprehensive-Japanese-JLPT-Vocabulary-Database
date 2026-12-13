import 'fake-indexeddb/auto';
import {IDBFactory} from 'fake-indexeddb';
import assert from 'node:assert/strict';
import test,{beforeEach} from 'node:test';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {readNavigation,navigationUrl} from '../src/dictionary-route.ts';
import {signature} from '../src/entry-signature.ts';
import {norm} from '../src/catalog.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import bank from '../src/exam-bank.json' with {type:'json'};
import {papers,verifyPaper,allowed,approvedInventory,expressionInventory,bindReading,bindPaper} from '../src/exam-content.ts';
import {deadline,secondsLeft,transition,clock,missed} from '../src/exam-session.ts';
import {createExamWriter} from '../src/exam-edits.ts';
import {examTransaction} from '../src/exam-store.ts';
import type {Command,Attempt} from '../src/exam-session.ts';

beforeEach(()=>{globalThis.indexedDB=new IDBFactory()});
const paper=papers[0],q=paper.questions[0],key=q.choices.indexOf(q.reading);
const begin={type:'start' as const,id:'a',set:paper.id,digest:paper.digest,timed:true};
const start=1000000000000;
const run=(cmd:Command,at=start)=>examTransaction(cmd,()=>at);
const token=(row:Attempt)=>({id:row.id,revision:row.revision});
const correct=(q:typeof paper.questions[number])=>q.choices.indexOf(q.reading);
const meta={mode:'public',snapshot:bank.snapshot,integrityHash:approvedInventory} as Manifest;

test('fixed v1 content and IDs, four normalized options, no context items',async()=>{
 assert.equal(createHash('sha256').update(readFileSync(new URL('../src/exam-bank.json',import.meta.url))).digest('hex'),
  '0a67ef384ccb36a1f22d0930c156dd6c2c0c584644966390b76af45856902187','Publish a new version for changed questions');
 assert.equal(papers.length,10);
 const items=papers.flatMap(p=>p.questions);
 assert.equal(new Set(items.map(q=>q.id)).size,100);
 assert.equal(new Set(items.map(q=>q.entryId)).size,100);
 for(const p of papers){
  assert.ok(await verifyPaper(p));
  assert.equal(p.category,'reading');
  assert.equal(p.questions.length,10);
  for(const item of p.questions){
   assert.equal(new Set(item.choices.map(norm)).size,4);
   assert.equal(item.choices.filter(c=>c===item.reading).length,1);
  }
 }
});
test('published digest, category, parent inventory and available level fail closed',async()=>{
 assert.ok(allowed(meta,paper));
 const pack={...meta,integrityHash:'pack',offlineLevel:'N5',sourceInventory:approvedInventory};
 assert.ok(allowed(pack,paper));
 assert.ok(allowed({...meta,integrityHash:expressionInventory},paper));
 assert.ok(allowed({...pack,sourceInventory:expressionInventory},paper));
 assert.ok(!allowed({...pack,sourceInventory:expressionInventory,offlineLevel:'N4'},paper));
 assert.ok(!allowed({...meta,integrityHash:expressionInventory,snapshot:'other'},paper));
 for(const bad of [{...pack,offlineLevel:'N2'},{...pack,sourceInventory:'stale'},{...meta,integrityHash:'other'},{...meta,snapshot:'changed'}]){
  let calls=0;
  await assert.rejects(bindPaper(bad,paper,async()=>{calls++;throw Error('unexpected request')}));
  assert.equal(calls,0);
 }
 for(const change of [{category:'context',review:'approved'},{questions:paper.questions.slice(1)},{digest:'other'}]){
  assert.equal(await verifyPaper({...paper,...change}),false);
 }
});
function sample(form:string,reading:string):Entry{
 return {id:q.entryId,forms:[form],readings:[reading],levels:[{level:'N5',source:'test'}],
  pairs:[{form,reading}],senses:[{id:1,glosses:[{text:'example',lang:'eng',kind:null}],pos:['n'],notes:[],restrictions:[]}]};
}
test('reject cross-entry readings even when only one pair is in the installed level',async()=>{
 for(const [form,reading,other] of [['朝','あさ','あした'],['一','いち','ひと'],['子','こ','ね'],['乙','おつ','きのと']]){
  const entry=sample(form,reading);
  await assert.rejects(bindReading({...q,form,reading,choices:[reading,other,'ぞう','つち'],sourceHash:await signature(entry)},entry,'N5'));
 }
});
test('reject kana aliases, stale fingerprints and restricted senses instead of substituting',async()=>{
 const entry=sample(q.form,q.reading);
 const item={...q,sourceHash:await signature(entry)};
 assert.equal((await bindReading(item,entry,'N5')).item.id,q.id);
 for(const change of [{choices:[q.reading,'カゾク','そら','はな']},{choices:[q.reading,'ｶｿﾞｸ','そら','はな']},
  {choices:[q.reading,'ぞう','つち']},{sourceHash:'changed'},{sense:2},{form:'別字'}]){
  await assert.rejects(bindReading({...item,...change},entry,'N5'));
 }
 entry.senses[0].restrictions.push({type:'stagr',value:'ぞう'});
 await assert.rejects(bindReading({...item,sourceHash:await signature(entry)},entry,'N5'));
});
test('the bookmark contains no session identifiers or responses',()=>{
 const url=navigationUrl('https://example.org/?q=private',{kind:'review',panel:'exam'});
 assert.equal(url.href,'https://example.org/#review/exam');
 assert.deepEqual(readNavigation(url),{kind:'review',panel:'exam'});
 assert.equal(readNavigation(url.href+'/N1').kind,'invalid');
});
test('absolute deadline excludes late clicks, background delay caps duration and refresh preserves answers',async()=>{
 const active=(await run(begin)).active!;
 const end=deadline(active);
 assert.equal(clock(secondsLeft(active,start)),'10:00');
 assert.equal(secondsLeft(active,end-1),1);
 const last=(await run({...token(active),type:'answer',choice:key},end-1)).active!;
 assert.deepEqual((await run({type:'read'},end-1)).active,last);
 assert.equal(secondsLeft(last,start-20000),1);
 const result=await run({...token(last),type:'answer',choice:null},end);
 assert.equal(result.report!.correct,1);
 assert.equal(result.report!.reason,'expired');
 assert.equal(result.report!.elapsed,600000);
 const second=await run({...begin,id:'new'},end+1);
 assert.equal(second.active!.kind,'repeat');
 const delayed=await run({type:'read'},end+3600000);
 assert.equal(delayed.report!.unanswered,10);
 assert.equal(delayed.report!.elapsed,600000);
 assert.equal(delayed.history.length,2);
});
test('untimed edits, flags, missed subset and history separate first attempts, repeats and retries',async()=>{
 let active=(await run({...begin,timed:false})).active!;
 assert.equal(deadline(active),Infinity);
 active=(await run({...token(active),type:'answer',choice:key})).active!;
 active=(await run({...token(active),type:'flag'})).active!;
 active=(await run({...token(active),type:'move',index:1})).active!;
 active=(await run({...token(active),type:'answer',choice:(correct(paper.questions[1])+1)%4})).active!;
 const history=await run({...token(active),type:'submit'},start+900012);
 const report=history.report!;
 assert.deepEqual([report.correct,report.incorrect,report.unanswered,report.elapsed],[1,1,8,900012]);
 assert.equal(report.flags[0],true);
 const retry=(await run({...begin,id:'b',parent:'a'},start+910000)).active!;
 assert.deepEqual(retry.items,missed(report,paper));assert.equal(retry.kind,'retry');
 assert.ok(!retry.timed&&retry.answers.every(x=>x===null)&&!retry.flags.some(Boolean));
 const next=await run({...token(retry),type:'submit'},start+920000);
 assert.deepEqual(next.history,[next.report,report]);
 assert.equal((await run({...begin,id:'c'},start+930000)).active!.kind,'repeat');
});
test('stale tabs cannot overwrite edit state, duplicate submission appends one history row',async()=>{
 const first=(await run(begin)).active!;
 const answer={...token(first),type:'answer' as const,choice:key};
 const edited=(await run(answer)).active!;
 const stale=await run({...answer,choice:null});
 assert.ok(stale.stale);assert.deepEqual(stale.active,edited);
 const submit={...token(edited),type:'submit' as const};
 const [left,right]=await Promise.all([run(submit,start+14),run(submit,start+26)]);
 assert.deepEqual(left.report,right.report);
 assert.equal((await run(submit)).history.length,1);
 const newRound=await run({...begin,id:'b'});
 assert.deepEqual((await run(submit)).active,newRound.active);
});
test('an interrupted final write rolls back both stores and can be resubmitted',async()=>{
 const active=(await run(begin)).active!;
 const submit={...token(active),type:'submit' as const};
 const original=IDBObjectStore.prototype.delete;
 try{
  IDBObjectStore.prototype.delete=function(key){
   const req=original.call(this,key);
   this.transaction.abort();
   return req;
  };
  await assert.rejects(run(submit));
 }finally{IDBObjectStore.prototype.delete=original}
 const recovered=await run({type:'read'});
 assert.deepEqual(recovered.active,active);
 assert.equal(recovered.history.length,0);
 assert.equal((await run(submit)).history.length,1);
});
test('malformed records and unrecognized retry IDs cannot get a score',()=>{
 const state={history:[]};
 const active=transition(state,begin,start).active!;
 for(const changed of [{digest:'other'},{items:[1,1]},{index:15},{answers:[]},{started:NaN}]){
  assert.throws(()=>transition({...state,active:{...active,...changed}},{type:'read'},start+800000));
 }
 assert.throws(()=>transition(state,{...begin,parent:'unknown'},start));
});


function tab(){
 const data=new Map<string,string>();
 return {data,getItem:(key:string)=>data.get(key)??null,
  setItem:(key:string,value:string)=>{data.set(key,value)},removeItem:(key:string)=>{data.delete(key)}};
}
test('a blocked open followed by immediate reload recovers fast edits exactly once',async()=>{
 const active=(await run(begin)).active!,storage=tab();
 const wait=new Promise<never>(()=>{});
 const write=createExamWriter(storage,()=>wait);
 void write({...token(active),type:'answer',choice:key},()=>start);
 void write({...token(active),type:'flag'},()=>start);
 assert.equal(storage.data.size,1);
 const snapshot=[...storage.data.values()][0];
 assert.ok(!snapshot.includes(q.form)&&!snapshot.includes(q.reading));
 const reload=createExamWriter(storage);
 const result=await reload({type:'read'},()=>start+100);
 assert.equal(result.active!.answers[0],key);
 assert.equal(result.active!.flags[0],true);
 assert.equal(result.active!.revision,2);
 assert.equal(storage.data.size,0);
 assert.deepEqual(await reload({type:'read'},()=>start+200),result);
});
test('a commit before journal cleanup cannot toggle a flag twice',async()=>{
 const active=(await run(begin)).active!,storage=tab();
 const interrupted=createExamWriter(storage,async(cmd,clock)=>{
  await examTransaction(cmd,clock);
  throw Error('Interrupted before confirmation');
 });
 await assert.rejects(interrupted({...token(active),type:'flag'},()=>start));
 const recovered=await createExamWriter(storage)({type:'read'},()=>start+1);
 assert.equal(recovered.active!.flags[0],true);
 assert.equal(recovered.active!.revision,1);
 assert.equal(storage.data.size,0);
});
test('pending controls cannot override expiry or replace a competing tab’s edit',async()=>{
 const a=(await run(begin)).active!,storage=tab();
 const write=createExamWriter(storage,()=>new Promise<never>(()=>{}));
 void write({...token(a),type:'answer',choice:key},()=>start);
 void write({...token(a),type:'flag'},()=>start);
 const other=await run({...token(a),type:'move',index:2});
 const stale=await createExamWriter(storage)({type:'read'},()=>start+1);
 assert.ok(stale.stale);assert.deepEqual(stale.active,other.active);
 assert.equal(storage.data.size,0);
 void write({...token(other.active!),type:'answer',choice:0},()=>start+1);
 const late=await createExamWriter(storage)({type:'read'},()=>deadline(a)+1);
 assert.equal(late.report!.unanswered,10);
 assert.equal(late.history.length,1);
 assert.equal(storage.data.size,0);
});
test('a rapid answer cannot attach to a different question after navigation',async()=>{
 const active=(await run(begin)).active!,storage=tab(),write=createExamWriter(storage);
 const moving=write({...token(active),atIndex:0,type:'move',index:1},()=>start);
 const response=write({...token(active),atIndex:0,type:'answer',choice:key},()=>start);
 await moving;
 const result=await response;
 assert.ok(result.stale);assert.equal(result.active!.index,1);
 assert.ok(result.active!.answers.every(a=>a===null));
});

test('empty and malformed tab journals never issue uncontrolled writes',async()=>{
 const active=(await run(begin)).active!,storage=tab();
 const key='jlpt-pending-exam-edits-v1';
 let operations=0;
 const write=createExamWriter(storage,async(cmd,clock)=>{
  assert.equal(++operations,1);
  return examTransaction(cmd,clock);
 });
 storage.setItem(key,'[]');
 assert.deepEqual((await write({type:'read'},()=>start)).active,active);
 storage.setItem(key,'[{"type":"flag"}]');
 await assert.rejects(write({type:'read'},()=>start));
 assert.deepEqual((await run({type:'read'})).active,active);
});

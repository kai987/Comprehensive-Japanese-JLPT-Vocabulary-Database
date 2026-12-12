import 'fake-indexeddb/auto';
import test,{beforeEach} from 'node:test';
import assert from 'node:assert/strict';
import {makeCard,createStudySession,saveNew,updateCard,appendReview,replay,scheduleCards,dueFromSchedule,importCards,backup} from '../src/review.ts';
import type {Entry} from '../src/catalog.ts';
import type {StudyCard} from '../src/review.ts';

const database='comprehensive-japanese-jlpt-study-v1',time=Date.parse('2026-01-01T00:00:00Z');
const pair={form:'甲',reading:'こう'},entry:Entry={id:1,forms:['甲'],readings:['こう'],pairs:[pair],senses:[]};
const make=(id=1)=>makeCard({...entry,id},pair,'a'.repeat(64),time);
beforeEach(async()=>{
 await new Promise<void>((resolve,reject)=>{const r=indexedDB.deleteDatabase(database);r.onsuccess=()=>resolve();r.onerror=()=>reject(r.error);r.onblocked=()=>reject(new Error('test database remained open'))});
});
async function rawWrite(value:StudyCard,remove=false){
 await new Promise<void>((resolve,reject)=>{
  const r=indexedDB.open(database,1);r.onerror=()=>reject(r.error);
  r.onsuccess=()=>{const db=r.result,t=db.transaction('cards','readwrite');if(remove)t.objectStore('cards').delete(value.key);else t.objectStore('cards').put(value);t.oncomplete=()=>{db.close();resolve()};t.onabort=()=>{db.close();reject(t.error)}};
 });
}

test('validated snapshots are reused unchanged and one rating only replaces its own schedule item',async()=>{
 const a=await make(1),b=await make(2);await saveNew(a);await saveNew(b);
 const session=createStudySession(),first=await session.read();
 assert.deepEqual(first.schedule,scheduleCards(first.cards));assert.equal(await session.read(),first);
 const scored=appendReview(first.cards.find(c=>c.key===a.key)!,3,time);await updateCard(a,scored);
 const second=await session.read();
 assert.notEqual(second,first);assert.deepEqual(second.schedule,scheduleCards(second.cards));
 assert.equal(second.schedule.find(x=>x.card.key===b.key),first.schedule.find(x=>x.card.key===b.key));
 assert.notEqual(second.schedule.find(x=>x.card.key===a.key),first.schedule.find(x=>x.card.key===a.key));
 assert.deepEqual(dueFromSchedule(second.schedule,time).map(c=>c.key),[b.key]);
 assert.equal(first.cards.find(c=>c.key===a.key)?.reviews.length,0);
 assert.throws(()=>first.cards[0]!.reviews.push({at:time,grade:1}),TypeError);
});

test('reads reconcile other-session writes, imports and removals without stale cached due dates',async()=>{
 const a=await make(1),b=await make(2),c=await make(3);await saveNew(a);await saveNew(b);
 const left=createStudySession(),right=createStudySession(),before=await left.read();await right.read();
 const scored=appendReview(b,4,time);await updateCard(b,scored);await importCards(backup([c]));
 const after=await left.read();assert.equal(after.cards.length,3);assert.equal(after.cards.find(x=>x.key===b.key)?.reviews.length,1);
 assert.deepEqual(after.schedule,scheduleCards(after.cards));assert.equal(after.schedule.find(x=>x.card.key===a.key),before.schedule.find(x=>x.card.key===a.key));
 assert.deepEqual(await right.read(),after);
 await rawWrite(a,true);const removed=await left.read();assert.equal(removed.cards.length,2);assert.ok(!removed.schedule.some(x=>x.card.key===a.key));
 await assert.rejects(updateCard(b,appendReview(b,3,time)),/另一页面已修改/);
});

test('changed invalid history cannot reuse validation and a failed refresh retains the good snapshot',async()=>{
 const a=await make();await saveNew(a);const session=createStudySession(),first=await session.read();
 await rawWrite({...a,reviews:[{at:time-1,grade:3}]});await assert.rejects(session.read(),/复习历史无效/);
 await rawWrite(a);assert.equal(await session.read(),first);
 const good=appendReview(a,3,time);await updateCard(a,good);const second=await session.read();
 await assert.rejects(importCards(backup([appendReview(a,2,time)])),/复习历史分叉/);
 assert.equal(await session.read(),second);
});

test('late reads adopt the newest result instead of overwriting a post-import refresh',async()=>{
 const a=await make(),newer=appendReview(a,3,time),resolvers:((rows:unknown[])=>void)[]=[];
 const session=createStudySession(()=>new Promise(resolve=>resolvers.push(resolve)));
 const oldRead=session.read(),newRead=session.read();
 resolvers[1]!([newer]);const current=await newRead;
 resolvers[0]!([a]);assert.equal(await oldRead,current);
 assert.equal(current.cards[0]?.reviews.length,1);assert.equal(current.schedule[0]?.due,replay(newer).due.getTime());
});

test('multiple changed schedules merge in legacy order and cache scope stays panel-local',async()=>{
 const original=await Promise.all([make(1),make(2),make(3),make(4)]);let rows:unknown[]=structuredClone(original);
 const session=createStudySession(async()=>rows),first=await session.read();
 rows=[appendReview(original[3]!,4,time),original[1],appendReview(original[0]!,3,time)];
 const updated=await session.read();assert.deepEqual(updated.schedule,scheduleCards(updated.cards));
 assert.equal(updated.schedule.find(x=>x.card.key===original[1]!.key),first.schedule.find(x=>x.card.key===original[1]!.key));
 const separate=await createStudySession(async()=>structuredClone(rows)).read();
 assert.deepEqual(separate,updated);assert.notEqual(separate.schedule[0],updated.schedule[0]);
});

test('a single committed rating reads one record and keeps the validated schedule in order',async()=>{
 for(let i=1;i<=5;i++)await saveNew(await make(i));
 const session=createStudySession(),original=await session.read();
 const card=original.cards[2]!,next=appendReview(card,3,time);
 const proto=IDBObjectStore.prototype,getAll=proto.getAll,get=proto.get;
 let scans=0,reads=0;
 proto.getAll=function(...args){scans++;return getAll.apply(this,args)};
 proto.get=function(...args){reads++;return get.apply(this,args)};
 try{
  const after=await session.update(card,next);
  assert.equal(scans,0);assert.equal(reads,1);
  assert.equal(after.cards[0],original.cards[0]);
  assert.deepEqual(after.schedule,scheduleCards(after.cards));
  assert.equal(after.schedule.at(-1)?.card.key,card.key);
  assert.equal(original.cards[2]!.reviews.length,0);
  next.reviews[0]!.grade=1;
  assert.equal(after.cards[2]!.reviews[0]!.grade,3);
  assert.equal(await session.read(),after);
  assert.equal(scans,1);
 }finally{proto.getAll=getAll;proto.get=get}
});

test('concurrent reads and stale ratings reconcile without replacing another tab’s history',async()=>{
 await saveNew(await make());
 const left=createStudySession(),right=createStudySession();
 const a=(await left.read()).cards[0]!,b=(await right.read()).cards[0]!;
 await saveNew(await make(2));
 const pending=left.read(),updated=left.update(a,appendReview(a,3,time));
 const [,saved]=await Promise.all([pending,updated]);
 assert.equal(saved.cards.length,2);
 assert.deepEqual(saved.schedule,scheduleCards(saved.cards));
 await assert.rejects(right.update(b,appendReview(b,1,time)),/另一页面已修改/);
 assert.deepEqual(await right.read(),saved);
 await assert.rejects(left.update(saved.cards[0]!,{...saved.cards[0]!,reviews:[{at:time-1,grade:2}]}),/复习历史无效/);
 assert.equal(await left.read(),saved);
});

test('due count and selection agree with the original queue at the cutoff and after skips',async()=>{
 const {dueCount,nextDueCard}=await import('../src/review.ts');
 const schedule=scheduleCards([await make(),await make(2),appendReview(await make(3),3,time)]);
 const skipped=new Set<string>();
 for(const now of [time-1,time,schedule.at(-1)!.due]){
  const queue=dueFromSchedule(schedule,now);
  assert.equal(dueCount(schedule,now),queue.length);
  skipped.clear();
  for(const card of queue){
   assert.equal(nextDueCard(schedule,skipped,now),card);
   skipped.add(card.key);
  }
  assert.equal(nextDueCard(schedule,skipped,now),undefined);
 }
});

test('blocked cross-tab messaging falls back to full reconciliation after a local write',async()=>{
 const {observeStudyWrites}=await import('../src/study-notifications.ts');
 const original=Object.getOwnPropertyDescriptor(globalThis,'BroadcastChannel');
 const priorWindow=Object.getOwnPropertyDescriptor(globalThis,'window');
 Object.defineProperty(globalThis,'window',{configurable:true,value:{}});
 Object.defineProperty(globalThis,'BroadcastChannel',{configurable:true,value:class{
  constructor(){throw Error('unavailable')}
 }});
 const stop=observeStudyWrites(()=>assert.fail('no channel is available'));
 try{
  await saveNew(await make());
  const session=createStudySession(),first=await session.read(),card=first.cards[0]!;
  await saveNew(await make(2));
  const changed=await session.update(card,appendReview(card,3,time));
  assert.equal(changed.cards.length,2);
  assert.equal(changed.cards[0]!.reviews.length,1);
  assert.equal(await session.read(),changed);
 }finally{
  stop();
  if(original)Object.defineProperty(globalThis,'BroadcastChannel',original);
  else Reflect.deleteProperty(globalThis,'BroadcastChannel');
  if(priorWindow)Object.defineProperty(globalThis,'window',priorWindow);
  else Reflect.deleteProperty(globalThis,'window');
 }
});

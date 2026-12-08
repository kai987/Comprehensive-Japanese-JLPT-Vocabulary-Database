import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import {Rating,fsrs} from 'ts-fsrs';
import {makeCard,appendReview,replay,preview,dueCards,scheduleCards,dueFromSchedule,bindingStatus,rebind,signature,backup,parseBackup,mergeCards,saveNew,loadCards,updateCard,importCards} from '../src/review.ts';
import type {Entry} from '../src/catalog.ts';
const time=Date.parse('2026-12-07T00:00:00Z'),snap='a'.repeat(64),newSnap='b'.repeat(64);
const entry:Entry={id:123,forms:['甲'],readings:['こう'],pairs:[{form:'甲',reading:'こう'}],senses:[{id:1,pos:['n'],glosses:[{lang:'eng',kind:null,text:'first'}],restrictions:[],notes:[]}]};
const make=()=>makeCard(entry,entry.pairs![0]!,snap,time);
test('deterministic FSRS replay and due queue',async()=>{
 const c=await make();const p=preview(c,time);assert.equal(p.length,4);assert.ok(p.every(x=>x.due>time));
 const next=appendReview(c,Rating.Good,time);assert.equal(next.reviews.length,1);assert.equal(replay(next).due.getTime(),p.find(x=>x.grade===Rating.Good)!.due);
 assert.deepEqual(dueCards([next],time),[]);assert.deepEqual(dueCards([next],replay(next).due.getTime()).map(x=>x.key),[next.key]);assert.throws(()=>appendReview(next,Rating.Good,time));
});
test('snapshot migration checks semantic signature and exact pair',async()=>{
 const c=await make(),sig=await signature(entry);assert.equal(bindingStatus(c,entry,newSnap,sig),'unchanged');assert.equal(rebind(c,entry,newSnap,sig,false,time).bindings.length,2);
 const changed={...entry,senses:[]};const cs=await signature(changed);assert.equal(bindingStatus(c,changed,newSnap,cs),'changed');assert.throws(()=>rebind(c,changed,newSnap,cs,false,time));assert.equal(rebind(c,changed,newSnap,cs,true,time).bindings[1]?.reason,'manual');
 const gone={...entry,pairs:[]};assert.equal(bindingStatus(c,gone,newSnap,await signature(gone)),'unavailable');
});
test('backup validation and non-destructive conflict detection',async()=>{
 const c=await make(),a=appendReview(c,Rating.Good,time),b=appendReview(c,Rating.Hard,time);
 assert.deepEqual(parseBackup(backup([a])),[a]);assert.deepEqual(mergeCards([c],[a]),[a]);assert.deepEqual(mergeCards([a],[c]),[a]);assert.throws(()=>mergeCards([a],[b]));
 assert.throws(()=>parseBackup({...backup([a]),schema:2}));assert.throws(()=>parseBackup(backup([a,a])));
});
test('IndexedDB persists and rejects stale writes and conflicting imports',async()=>{
 const c=await make();assert.equal(await saveNew(c),true);assert.equal(await saveNew(c),false);
 const next=appendReview(c,Rating.Good,time);await updateCard(c,next);assert.deepEqual(await loadCards(),[next]);await assert.rejects(updateCard(c,next));
 const fork=appendReview(c,Rating.Hard,time);await assert.rejects(importCards(backup([fork])));assert.deepEqual(await loadCards(),[next]);assert.equal(await importCards(backup([c])),1);assert.deepEqual(await loadCards(),[next]);
});

test('scheduled queue and single-replay preview preserve original FSRS ordering and times',async()=>{
 const c=await make(),cards=Array.from({length:100},(_,i)=>({...c,key:String(i),createdAt:time+i*1000,reviews:[]}));
 const scheduler=fsrs({request_retention:0.9,enable_fuzz:false});
 let history=c;
 for(let i=0;i<12;i++)history=appendReview(history,i%2?Rating.Hard:Rating.Good,replay(history).due.getTime());
 const when=replay(history).due.getTime();
 assert.deepEqual(preview(history,when),[Rating.Again,Rating.Hard,Rating.Good,Rating.Easy].map(grade=>({grade,due:scheduler.next(replay(history),new Date(when),grade).card.due.getTime()})));
 const schedule=scheduleCards(cards);
 for(const at of [time-1,time,time+23000,time+100000]){
  const expected=cards.map(card=>({card,due:replay(card).due.getTime()})).filter(x=>x.due<=at).sort((a,b)=>a.due-b.due||a.card.key.localeCompare(b.card.key)).map(x=>x.card);
  assert.deepEqual(dueFromSchedule(schedule,at),expected);
 }
});
test('identical imported history retains existing record and writes only extensions',async()=>{
 const c=await make(),a=appendReview(c,Rating.Good,time);
 assert.equal(mergeCards([a],[structuredClone(a)])[0],a);
 assert.equal(mergeCards([a],[c])[0],a);
 assert.deepEqual(mergeCards([c],[a]),[a]);
});

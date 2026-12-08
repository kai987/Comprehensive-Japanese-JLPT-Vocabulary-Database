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

test('equivalent automatic bindings merge their earliest observed time without altering reviews',async()=>{
 const c=await make(),sig=await signature(entry);
 const a=rebind(c,entry,newSnap,sig,false,time+60000),b=rebind(c,entry,newSnap,sig,false,time+120000);
 assert.equal(mergeCards([a],[b])[0],a);
 assert.deepEqual(mergeCards([b],[a]),[a]);
 const reviewed=appendReview(b,Rating.Good,time+180000),merged=mergeCards([a],[reviewed])[0]!;
 assert.equal(merged.bindings[1]?.at,time+60000);assert.deepEqual(merged.reviews,reviewed.reviews);
 assert.deepEqual(parseBackup(backup([merged])),[merged]);
 assert.equal(mergeCards([merged],[reviewed])[0],merged);
 assert.deepEqual(mergeCards([reviewed],[a]),[merged]);
 // Minima of equivalent prefixes do not make an incoming extension go backwards.
 const late=rebind(c,entry,newSnap,sig,false,time+240000);
 const earlier=rebind(b,entry,'c'.repeat(64),sig,false,time+180000);
 const extended=mergeCards([late],[earlier])[0]!;
 assert.deepEqual(extended.bindings.map(x=>x.at),[time,time+120000,time+180000]);
 assert.deepEqual(parseBackup(backup([extended])),[extended]);
});

test('manual and semantic binding forks and real grade forks remain conflicts',async()=>{
 const c=await make(),sig=await signature(entry),a=rebind(c,entry,newSnap,sig,false,time+60000);
 assert.throws(()=>mergeCards([a],[rebind(c,entry,'c'.repeat(64),sig,false,time+120000)]));
 const changed={...entry,senses:[{...entry.senses[0]!,glosses:[{lang:'eng',kind:null,text:'different meaning'}]}]},changedSig=await signature(changed);
 const manualA=rebind(c,changed,newSnap,changedSig,true,time+60000),manualB=rebind(c,changed,newSnap,changedSig,true,time+120000);
 assert.throws(()=>mergeCards([manualA],[manualB]));
 const b=rebind(c,entry,newSnap,sig,false,time+120000);
 assert.throws(()=>mergeCards([appendReview(a,Rating.Good,time+180000)],[appendReview(b,Rating.Hard,time+180000)]));
 const badSignature={...b,bindings:[b.bindings[0]!,{...b.bindings[1]!,signature:'c'.repeat(64)}]};
 assert.throws(()=>mergeCards([a],[badSignature]));
});

test('equivalent binding imports keep transactions and stale-write checks',async()=>{
 const localEntry={...entry,id:456},c=await makeCard(localEntry,entry.pairs![0]!,snap,time),sig=await signature(localEntry);
 const later=rebind(c,localEntry,newSnap,sig,false,time+120000),earlier=rebind(c,localEntry,newSnap,sig,false,time+60000);
 await saveNew(later);await importCards(backup([earlier]));
 assert.deepEqual((await loadCards()).find(x=>x.key===c.key),earlier);
 await assert.rejects(updateCard(later,appendReview(later,Rating.Good,time+180000)),/另一页面已修改/);
 const good=appendReview(earlier,Rating.Good,time+180000);await updateCard(earlier,good);
 const before=await loadCards();await assert.rejects(importCards(backup([appendReview(later,Rating.Hard,time+180000)])));
 assert.deepEqual(await loadCards(),before);
});

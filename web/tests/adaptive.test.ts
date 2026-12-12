import test from 'node:test';
import assert from 'node:assert/strict';
import {dailyPlan,placementResult} from '../src/adaptive.ts';
import {appendReview,cardKey,parseBackup,scheduleCards} from '../src/review.ts';
import type {StudyCard} from '../src/review.ts';
import {advance,initialCheckpoint} from '../src/learning-path.ts';
import type {Checkpoint} from '../src/learning-path.ts';
import {verifiedCourses} from '../src/progress-format.ts';
import {norm} from '../src/catalog.ts';
import profiles from '../src/progress-courses.json' with {type:'json'};
import sources from '../src/adaptive-evidence.json' with {type:'json'};
import variants from '../src/reading-variants.json' with {type:'json'};
import fixture from './fixtures/progress-v201.json' with {type:'json'};
import {matchesShell} from '../src/shell-status.ts';

const courses=await verifiedCourses(profiles);
const [course]=courses,[source]=sources;
const now=new Date(2026,11,13,12).getTime(),day=86400000;
const words=course.lessons.flatMap(l=>l.words);
function card(i:number,at=now-day*20):StudyCard{
 const {id,form,reading}=words[i];
 const proof=source.proofs.flat()[i];
 const signature=Buffer.from(proof,'base64').toString('hex');
 return {key:cardKey(id,form,reading),entryId:id,form,reading,createdAt:at,
  bindings:[{reason:'created',at,snapshot:course.snapshot,signature}],reviews:[]};
}
function plan(cards:StudyCard[]=[],rows:Checkpoint[]=[],goal=10,time=now){
 return dailyPlan(course,new Map(rows.map(r=>[r.lesson,r])),{cards,schedule:scheduleCards(cards)},source,goal,time);
}
function miss(){
 let row=initialCheckpoint(course,1);
 for(let i=0;i<10;i++)row=advance(course,row,'next',now-day+i);
 return advance(course,row,false,now-day+11);
}

test('the same clock and records give the same ordered plan, independent of deck order or random state',()=>{
 const due=appendReview(card(40),1,now-day*10);
 const rows=[miss()],cards=[due,card(30)];
 const original=JSON.stringify({cards,rows});
 const a=plan(cards,rows),b=plan([...cards].reverse(),rows);
 assert.deepEqual(a,b);
 assert.equal(JSON.stringify({cards,rows}),original);
 assert.deepEqual(a.items.slice(0,5).map(w=>w.reason),['due','due','missed','resume','new']);
 assert.equal(new Set(a.items.map(w=>w.id)).size,a.items.length);
 assert.equal(a.items.find(w=>w.id===due.entryId)?.state,'weak');
 assert.equal(a.items.filter(w=>w.id===due.entryId).length,1);
 assert.equal(a.items[3].id,words[1].id);
 assert.equal(a.items[4].id,words[10].id);
 assert.equal(a.counts.weak,2);
});

test('review due time takes precedence and an explicit rating changes the next plan and goal',()=>{
 const due=card(0);
 const before=plan([due],[miss()],1);
 assert.deepEqual(before.items.map(w=>w.reason),['due']);
 const scored=appendReview(due,3,now);
 const after=plan([scored],[miss()],1);
 assert.equal(after.limit,0);assert.equal(after.reviewed,1);
 assert.equal(after.items.length,0);
 assert.equal(due.reviews.length,0);
 assert.equal(plan([scored],[],1,now+day).reviewed,0);
 assert.equal(plan([],[],999).limit,20);
});

test('goal, repeat recall, and checkpoint updates calibrate the workload',()=>{
 const histories=(grade:1|3)=>[30,31,32].map(i=>{
  let c=appendReview(card(i),3,now-day*18);
  c=appendReview(c,grade,now-day);
  return c;
 });
 const light=plan(histories(1),[],12),strong=plan(histories(3),[],12);
 assert.equal(light.current.repeat,3);assert.equal(light.pace,'lighter');assert.equal(light.newLimit,3);
 assert.equal(strong.current.percent,100);assert.equal(strong.pace,'strong');assert.equal(strong.newLimit,12);
 assert.equal(plan([],[],12).newLimit,6);assert.equal(plan([],[],6).newLimit,3);
 assert.equal(plan(histories(1).slice(0,2),[],12).pace,'steady');
 assert.equal(plan(histories(1),[],12,now+day*9).pace,'steady');
 const inProgress=miss();
 const completed={...inProgress,step:20,answers:Array(10).fill(true),best:10};
 const next=plan([], [completed]);
 assert.ok(!next.items.some(w=>w.lesson===1));
 assert.equal(next.counts.learning,10);assert.equal(next.counts.established,0);
 assert.equal(plan([], [inProgress]).items[1].reason,'resume');
});

test('mastery uses separate review days, recent misses and subsequent recovery',()=>{
 let c=appendReview(card(0,now-day*90),3,now-day*89);
 c=appendReview(c,3,now-day*60);
 c=appendReview(c,3,now-day*20);
 assert.equal(plan([c]).counts.established,1);
 assert.equal(plan([c],[miss()]).counts.weak,1);
 const early={...miss(),updated:now-day*75};
 assert.equal(plan([c],[early]).counts.established,1);
 const fresh=card(3,now);
 assert.equal(plan([fresh]).counts.learning,1);
 assert.equal(plan().counts.unseen,course.total);
});

test('unverified cards and foreign course records never drive recommendations',()=>{
 const a=card(1),b=card(2),c=card(3);
 a.bindings[0].signature='0'.repeat(64);
 b.bindings[0].snapshot='1'.repeat(64);
 c.bindings[0].at=now+1;
 const result=plan([a,b,c]);
 assert.equal(result.counts.unverified,3);
 assert.ok(!result.items.some(w=>[a,b,c].some(c=>c.entryId===w.id)));
 assert.equal(result.due,0);
 assert.throws(()=>plan([],[{...miss(),key:courses[1].key}]));
 assert.throws(()=>dailyPlan(course,new Map(),{cards:[],schedule:[]},sources[1],10,now));
 const saved=parseBackup(fixture.review);
 if(fixture.lessons.key===course.key)assert.equal(plan(saved).counts.unverified,0);
});

test('every level has an identity-bound proof per slot, with no choice aliases',()=>{
 const alternate=new Map(variants.map(([form,...readings])=>[form,readings]));
 for(const [i,c] of courses.entries()){
  const e=sources[i];
  assert.equal(e.key,c.key);assert.equal(e.level,c.level);
  assert.equal(e.proofs.flat().length,c.total);
  assert.ok(e.proofs.flat().every(s=>Buffer.from(s,'base64').length===32));
  const result=dailyPlan(c,new Map(),{cards:[],schedule:[]},e,10,now);
  assert.equal(result.counts.unseen,c.total);
  assert.equal(result.items.length,5);
  for(const q of e.questions){
   assert.equal(q.choices.length,4);assert.equal(new Set(q.choices.map(norm)).size,4);
   assert.ok(q.choices.includes(q.answer));
   assert.ok(!alternate.has(norm(q.form)));
   assert.ok(result.words.some(w=>w.form===q.form&&w.reading===q.answer));
  }
 }
});

test('placement stops on a missed threshold, respects an offline band and only reads answers',()=>{
 const answers=Object.freeze([true,true,false,true,false,true,false,true]);
 assert.equal(placementResult(sources,[]).band.level,'N5');
 assert.equal(placementResult(sources,answers.slice(0,4)).band.level,'N4');
 assert.equal(placementResult(sources,answers).correct,2);
 assert.equal(placementResult(sources,answers).band.level,'N4');
 assert.equal(placementResult(sources,Array(20).fill(true)).band.level,'N1');
 for(const e of sources){
  const result=placementResult([e],[true,true,true,true]);
  assert.equal(result.band.level,e.level);assert.equal(result.correct,4);
 }
});

test('an older, missing, or mismatched worker cannot attest a current app shell',async()=>{
 const worker=(entry?:string)=>({postMessage:(_:unknown,[port]:MessagePort[])=>{
  if(entry)port.postMessage({type:'jlpt-shell',entry});
  port.close();
 }}) as unknown as ServiceWorker;
 assert.equal(await matchesShell(worker('current'),'current'),true);
 assert.equal(await matchesShell(worker('old'),'current'),false);
 assert.equal(await matchesShell(worker(),'current',15),false);
});

test('a weak card that is not due gets optional practice once, behind due cards',()=>{
 let hard=appendReview(card(6),4,now-18*day);
 hard=appendReview(hard,2,now-day);
 const scheduled=plan([hard,card(7)]);
 assert.ok(scheduled.items[1].due!>now);
 assert.deepEqual(scheduled.items.slice(0,3).map(w=>w.reason),['due','difficult','new']);
 assert.equal(scheduled.items[1].id,hard.entryId);
 assert.throws(()=>appendReview(hard,3,now));
 const due=scheduled.items[1].due!;
 const rated=appendReview(hard,3,due);
 assert.ok(!plan([rated],[],10,due).items.some(w=>w.id===hard.entryId));
});

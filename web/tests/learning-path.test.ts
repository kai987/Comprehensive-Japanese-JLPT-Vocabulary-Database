import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import {advance,courseFor,courseSummary,initialCheckpoint,lessonPair,validCheckpoint} from '../src/learning-path.ts';
import {exportLessons,loadLessons,recordStep,restoreLessons,StaleLesson} from '../src/lesson-store.ts';
import {exampleFor,lessonQuestion,verifyWord} from '../src/lesson-content.ts';
import {makeCard,appendReview,saveNewCards,loadCards} from '../src/review.ts';
import {readNavigation,navigationUrl} from '../src/dictionary-route.ts';
import type {DictionaryRoute} from '../src/dictionary-route.ts';
import type {Entry,Hit} from '../src/catalog.ts';
import type {JapaneseLearningNote} from '../src/japanese-learning.ts';

const snapshot='a'.repeat(64);
const word:Hit={id:1,form:'眼鏡',reading:'メガネ'};
const pair={form:'眼鏡',reading:'めがね'};
const entry:Entry={id:1,forms:['眼鏡'],readings:['メガネ','めがね'],pairs:[{form:'メガネ',reading:'メガネ'},pair],
 levels:[{level:'N5',source:'test'}],
 senses:[{id:1,glosses:[{lang:'eng',text:'glasses',kind:null}],pos:['n'],notes:[],restrictions:[]}]};
const lessonRows=(n:number)=>Array.from({length:n},(_,i):[number,string,string]=>[i+1,'第'+i,'だい']);
test('learn routes round-trip without exposing answers or carrying old handoff parameters',()=>{
 const routes:DictionaryRoute[]=[{kind:'learn'},{kind:'learn',level:'N4'},{kind:'learn',level:'N5',lesson:70},
  {kind:'review',panel:'progress'},{kind:'review',panel:'practice',level:'N3'}];
 for(const route of routes){
  const url=navigationUrl('https://example.invalid/?q=猫#review-add?entry=7',route);
  assert.equal(url.search,'');
  assert.deepEqual(readNavigation(url),route);
 }
 for(const hash of ['#learn/N9','#learn/N1/0','#learn/N1/-3','#learn/N1/3/5','#review/practice/N0','?entry=4#learn']){
  assert.equal(readNavigation('https://example.invalid/'+hash).kind,'invalid');
 }
});
test('consistent ordering and scope for full and offline levels, including the short final lesson',async()=>{
 const rows=lessonRows(12);
 const a=await courseFor(snapshot,'N5',rows);
 const b=await courseFor(snapshot,'N5',rows.slice().reverse());
 assert.deepEqual(a,b);
 assert.deepEqual(a.lessons.map(l=>l.words.length),[10,2]);
 assert.equal(new Set(a.lessons.flatMap(l=>l.words.map(w=>w.id))).size,12);
 assert.notEqual((await courseFor(snapshot,'N4',rows)).key,a.key);
 assert.notEqual((await courseFor('b'.repeat(64),'N5',rows)).key,a.key);
 assert.notEqual((await courseFor(snapshot,'N5',rows.slice(1))).key,a.key);
 await assert.rejects(courseFor(snapshot,'N5',[rows[0],rows[0]]));
 await assert.rejects(courseFor(snapshot,'../../',[rows[0]]));
});
test('only exact permitted pairs or unique kana equivalents can become lesson cards',()=>{
 assert.deepEqual(lessonPair(entry,word),pair);
 assert.equal(lessonPair({...entry,pairs:[{form:'メガネ',reading:'メガネ'}]},word),undefined);
 assert.equal(lessonPair({...entry,pairs:[pair,{...pair,reading:'メがね'}]},word),undefined);
 assert.throws(()=>verifyWord(entry,word,'N4'));
 assert.throws(()=>verifyWord({...entry,id:2},word,'N5'));
 assert.throws(()=>verifyWord({...entry,senses:[{...entry.senses[0],restrictions:[{type:'stagr',value:'メガネ'}]}]},word,'N5'));
 const w=verifyWord(entry,word,'N5');
 assert.equal(lessonQuestion(w,[w],0).kind,'weak');
});
test('an example translation must match its sense and pair, including when switching languages',()=>{
 const note={sense:1,pairs:[pair],exampleTranslations:[{ja:'眼鏡をかける。',zh:'戴眼镜。'}]} as JapaneseLearningNote;
 const other={sense:2,ja:'別の例。',en:'Another example.',source_id:'7',source_type:'tat',target:'例'};
 const scoped={...entry,japaneseLearningNotes:[note],examples:[other]};
 const w={entry:scoped,pair};
 assert.equal(exampleFor(w,'zh')?.zh,'戴眼镜。');
 assert.equal(exampleFor(w,'en')?.en,undefined);
 assert.equal(exampleFor(w,'en')?.zh,undefined);
 assert.equal(exampleFor({...w,pair:{...pair,reading:'メガネ'}},'zh'),undefined);
 assert.equal(exampleFor({...w,entry:{...scoped,examples:[{...other,sense:1}]}},'en')?.en,other.en);
});
test('a repeat keeps the best score without counting the same lesson twice',async()=>{
 const course=await courseFor(snapshot,'N4',lessonRows(11));
 const first=initialCheckpoint(course,2);
 assert.throws(()=>advance(course,first,true));
 const ready=advance(course,first,'next');
 assert.throws(()=>advance(course,ready,'next'));
 const done=advance(course,ready,true);
 assert.equal(done.best,1);
 const repeat=advance(course,done,'restart');
 assert.equal(courseSummary(course,[repeat]).next,2);
 const finished=advance(course,advance(course,repeat,'next'),false);
 assert.equal(finished.best,1);
 const totals=courseSummary(course,[finished]);
 assert.deepEqual([totals.completed,totals.words,totals.next],[1,1,1]);
 assert.equal(validCheckpoint(course,{...finished,step:50}),false);
 assert.equal(validCheckpoint(course,{...finished,answers:[]}),false);
});
test('atomic lesson writes reject stale tabs and restore the last completed step',async()=>{
 const course=await courseFor(snapshot,'N5',lessonRows(2));
 const first=initialCheckpoint(course,1);
 const outcomes=await Promise.allSettled([recordStep(course,first,'next'),recordStep(course,first,'next')]);
 assert.equal(outcomes.filter(t=>t.status==='fulfilled').length,1);
 assert.ok(outcomes.some(t=>t.status==='rejected'&&t.reason instanceof StaleLesson));
 const resumed=(await loadLessons(course)).checkpoints.get(1)!;
 assert.equal(resumed.step,1);
 const test=await recordStep(course,resumed,'next');
 await recordStep(course,test,false);
 assert.deepEqual((await loadLessons(course)).checkpoints.get(1)?.answers,[false]);
});
test('course imports never overwrite existing sessions and invalid files fail before writes',async()=>{
 const course=await courseFor(snapshot,'N3',lessonRows(21));
 const existing=await recordStep(course,initialCheckpoint(course,1),'next');
 const incoming=advance(course,existing,'next');
 const second=advance(course,initialCheckpoint(course,2),'next');
 const text=exportLessons(course,[incoming,second]);
 const data=JSON.parse(text);
 for(const invalid of [{...data,level:'N4'},{...data,key:'wrong'},{...data,lessons:[incoming,incoming]},
  {...data,lessons:[second,{...incoming,step:17}]},{...data,format:'jlpt-study'}]){
  await assert.rejects(restoreLessons(course,JSON.stringify(invalid)));
 }
 assert.equal((await loadLessons(course)).checkpoints.size,1);
 assert.equal(await restoreLessons(course,text),1);
 assert.equal(await restoreLessons(course,text),0);
 assert.deepEqual((await loadLessons(course)).checkpoints.get(1),existing);
});
test('adding missed words is idempotent, preserves ratings and validates the batch first',async()=>{
 const c=await makeCard(entry,pair,snapshot,1);
 const rated=appendReview(c,3,2);
 const second=await makeCard({...entry,id:2},pair,snapshot,2);
 assert.equal(await saveNewCards([rated]),1);
 await assert.rejects(saveNewCards([second,{...c,key:'wrong'}]));
 assert.deepEqual(await loadCards(),[rated]);
 assert.equal(await saveNewCards([c,second,second]),1);
 assert.equal(await saveNewCards([c,second]),0);
 assert.deepEqual((await loadCards()).find(row=>row.key===c.key),rated);
});

test('normalized sorting preserves original readings and the exact course identity',async()=>{
 const rows:[number,string,string][]=[[7,'橋','ﾊｼ'],[2,'箸','はし'],[4,'端','ハシ'],[9,'朝','あさ']];
 const expected=[rows[3],rows[1],rows[2],rows[0]].map(([id,form,reading])=>({id,form,reading}));
 const course=await courseFor(snapshot,'N5',rows);
 assert.deepEqual(course.lessons[0].words,expected);
 const bytes=new TextEncoder().encode(JSON.stringify([1,snapshot,'N5',10,expected]));
 assert.equal(course.key,Buffer.from(await crypto.subtle.digest('SHA-256',bytes)).toString('hex'));
 assert.deepEqual(rows.map(r=>r[0]),[7,2,4,9]);
});

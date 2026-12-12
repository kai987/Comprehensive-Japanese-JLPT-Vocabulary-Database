import test from 'node:test';
import assert from 'node:assert/strict';
import {norm} from '../src/catalog.ts';
import type {Entry,Hit,Manifest} from '../src/catalog.ts';
import {lessonQuestion,verifyWord} from '../src/lesson-content.ts';
import {question} from '../src/practice.ts';
import {createQuestions} from '../src/practice-loader.ts';

// The wrong option comes from a *different spelling*. None of the entries
// supplying the other valid readings need be in the same course or download.
const cases=[
 ['朝','あさ','あした','明日','N5',1428280],
 ['一','いち','いつ','何時','N5',1160790],
 ['子','こ','こう','甲','N4',1307770],
 ['乙','おつ','おと','音','N1',1182940],
] as const;
function entry({id,form,reading}:Hit,level:string):Entry{
 return {id,forms:[form],readings:[reading],pairs:[{form,reading}],levels:[{level,source:'test'}],
  senses:[{id:1,glosses:[],pos:[],notes:[],restrictions:[]}]};
}
const safe=['なつ','ふゆ','はる'].map((reading,i)=>({id:i+1,form:['夏','冬','春'][i],reading}));
for(const [form,reading,alternate,source,level,id] of cases){
 test(form+' excludes a valid reading held by an out-of-level entry in lessons and practice',()=>{
  const hit={id,form,reading},e=entry(hit,level);
  const pool=[{id:4,form:source,reading:alternate},...safe];
  const words=[verifyWord(e,hit,level),...pool.map(h=>verifyWord(entry(h,level),h,level))];
  for(const q of [lessonQuestion(words[0],words,0),question('reading',e,hit,pool)!]){
   assert.equal(q.kind,'reading');
   assert.deepEqual(new Set(q.choices),new Set([reading,...safe.map(h=>h.reading)]));
  }
  const sparse=pool.slice(0,3);
  // Every shuffle would previously have forced the ambiguous option into this pool.
  assert.equal(question('reading',e,hit,sparse),undefined);
  assert.equal(lessonQuestion(words[0],words.slice(0,4),0).kind,'weak');
  const example={sense:1,source_type:'tat',source_id:'1',ja:form+'です。',target:form+'です',en:'Test'};
  const gap={...words[0],entry:{...e,examples:[example]}};
  assert.equal(lessonQuestion(gap,[gap,...words.slice(1,4)],0).kind,'sentence');
 });
}

test('normalized aliases and readings seen elsewhere in the pool cannot leak into choices',()=>{
 const first={id:41,form:'１日',reading:'ついたち'};
 const pool=[...safe,{id:4,form:'別',reading:'イチニチ'}];
 assert.equal(question('reading',entry(first,'N5'),first,pool.slice(1)),undefined);
 const custom={id:42,form:'仮Ａ',reading:'かり'};
 const other=[...safe.slice(0,2),{id:43,form:'仮A',reading:'か'},{id:44,form:'科',reading:'カ'}];
 assert.equal(question('reading',entry(custom,'N5'),custom,other),undefined);
});

test('standalone practice resolves unique kana variants and skips unverified pairs',async t=>{
 const rows=[{id:10,form:'眼鏡',reading:'メガネ'},{id:13,form:'別',reading:'べつ'},
  {id:12,form:'朝',reading:'あさ'},...safe,{id:11,form:'明日',reading:'あした'}];
 const entries=rows.map(h=>entry(h.id===10?{...h,reading:'めがね'}:h,'N5'));
 entries[1].pairs=[{form:'異',reading:'べつ'}];
 const original=globalThis.fetch;
 t.after(()=>{globalThis.fetch=original});
 globalThis.fetch=async url=>{
  const path=String(url);
  if(path.startsWith('/api/kana?'))return Response.json({items:rows,page:1,total:rows.length,pageSize:60});
  const item=entries.find(e=>path==='/api/entry/'+e.id);
  assert.ok(item,path);
  return Response.json(item);
 };
 t.mock.method(Math,'random',()=>0.999);
 const questions=await createQuestions({mode:'local',kanaIndex:true,posIndex:true,entries:rows.length} as Manifest,
  'reading','N5',[],new AbortController().signal);
 assert.equal(questions.length,5);
 assert.deepEqual(questions[0].pair,{form:'眼鏡',reading:'めがね'});
 assert.ok(!questions.some(q=>q.entry.id===13));
 const morning=questions.find(q=>q.pair.form==='朝');
 assert.ok(morning);
 assert.ok(!morning.choices.map(norm).includes('あした'));
});

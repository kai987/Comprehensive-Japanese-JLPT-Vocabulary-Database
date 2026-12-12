import test from 'node:test';
import assert from 'node:assert/strict';
import {studyProgress,goalValue,difficulty} from '../src/study-progress.ts';
import {uniqueChoices,question,usableExamples,mistakeSet,shuffled} from '../src/practice.ts';
import type {Entry} from '../src/catalog.ts';
import type {StudyCard} from '../src/review.ts';

const day=(offset=0,hour=12)=>new Date(2026,2,10+offset,hour).getTime();
function card(key:string,...grades:number[]){
 return {key,reviews:grades.map((grade,i)=>({at:day(0,i+1),grade}))} as StudyCard;
}

test('daily targets reject invalid, fractional and out-of-range values',()=>{
 for(const invalid of [null,'0','-1','abc','1.5','1000','1e2',''])assert.equal(goalValue(invalid),undefined);
 for(const n of [1,10,999])assert.equal(goalValue(String(n)),n);
});
test('daily goal counts each spelling/reading once, even after repeat ratings',()=>{
 const a=card('上手-うわて',1,2,4),b=card('上手-かみて',1),empty=card('未学習');
 const state=studyProgress([a,b,empty],day());
 assert.equal(state.today.cards,2);
 assert.equal(state.attempts,4);
 assert.equal(state.today.attempts,4);
 assert.deepEqual(state.current,{repeat:2,recalled:2,percent:100});
 assert.equal(state.prior.percent,undefined);
 assert.equal(studyProgress([a,b],day(1)).today.cards,0);
});
test('local midnight, previous week, first exposure, future and missing observations',()=>{
 const a=card('A',4,1,3,1,1);
 a.reviews.forEach((r,i)=>{r.at=[day(-30),day(-7,23),day(-6,0),day(0,0),day(1)][i]});
 const p=studyProgress([a],day());
 assert.equal(p.week.length,7);
 assert.deepEqual(p.week.map(d=>d.cards),[1,0,0,0,0,0,1]);
 assert.deepEqual(p.prior,{repeat:1,recalled:0,percent:0});
 assert.deepEqual(p.current,{repeat:2,recalled:1,percent:50});
 assert.equal(studyProgress([],day()).current.percent,undefined);
});
test('weak-word ranking uses recent difficulty, respects recovery, never edits history',()=>{
 const cards=[card('a',2),card('b',1,1,2),card('c',2,3,4),card('d',1,3),card('e',4),card('f')];
 const before=JSON.stringify(cards);
 assert.deepEqual(studyProgress(cards,day()).weak.map(w=>w.card.key),['b','d','a']);
 assert.equal(difficulty(card('z',1,1,1,1,1,2))?.again,4);
 assert.equal(JSON.stringify(cards),before);
});

const pair={form:'書く',reading:'かく'};
const example={sense:1,source_id:'12',source_type:'tat',ja:'名前を書いた。',en:'I wrote my name.',target:'書いた'};
const entry:Entry={id:1,forms:['書く','描く'],readings:['かく'],pairs:[pair],
 senses:[{id:1,glosses:[{lang:'eng',text:'to write',kind:null}],pos:['v5k'],restrictions:[],notes:[]}],examples:[example]};
const pool=['読む','飲む','書く','聞く','話す','見る','描く'].map((form,i)=>({id:i+2,form,reading:['よむ','のむ','かく','きく','はなす','みる','カク'][i]}));

test('quiz generation is bounded, deduplicates kana, rejects sparse pools and preserves inputs',()=>{
 const source=['カク','たべる','ヨム','よむ','みる','かける'];
 const choices=uniqueChoices('かく',source,['かける']);
 assert.deepEqual(new Set(choices.map(v=>v==='ヨム'?'よむ':v)),new Set(['かく','たべる','よむ','みる']));
 assert.equal(choices.length,4);
 assert.deepEqual(uniqueChoices('かく',['かく','よむ'],[]),[]);
 assert.deepEqual(shuffled([1,2,3],()=>0),[2,3,1]);
 assert.equal(source[0],'カク');
});
test('reading questions need a unique actual written pair, not a kana-only or usually-kana item',()=>{
 const q=question('reading',entry,pair,pool)!;
 assert.ok(q.choices.includes('かく'));
 assert.ok(!q.choices.includes('カク'));
 assert.equal(question('reading',entry,{...pair,reading:'きく'},pool),undefined);
 assert.equal(question('reading',{...entry,pairs:[pair,{...pair,reading:'べつ'}]},pair,pool),undefined);
 const kana={form:'かく',reading:'かく'};
 assert.equal(question('reading',{...entry,pairs:[kana]},kana,pool),undefined);
 assert.equal(question('reading',{...entry,senses:[{...entry.senses[0],notes:['&uk;']}]},pair,pool),undefined);
 assert.equal(question('listening',{...entry,pairs:[kana]},kana,pool)?.answer,'かく');
});
test('cloze uses exactly one recorded, inflected target and respects sense restrictions',()=>{
 const e={...entry,examples:[example,{...example,ja:'書いた、書いた。'},{...example,target:'ない'}, {...example,sense:7}]};
 assert.deepEqual(usableExamples(e,pair),[example]);
 const q=question('sentence',e,pair,pool)!;
 assert.equal(q.answer,'書いた');
 assert.ok(!q.choices.includes('描く'));
 assert.ok(!q.choices.includes('書く'));
 for(const type of ['stagk','stagr']){
  const restricted={...e,senses:[{...e.senses[0],restrictions:[{type,value:'別'}]}]};
  assert.deepEqual(usableExamples(restricted,pair),[]);
  assert.equal(question('sentence',restricted,pair,pool),undefined);
 }
});
test('weak practice is ungraded and a retry contains only missed questions',()=>{
 const weak=question('weak',entry,pair,[])!,gap=question('sentence',entry,pair,pool)!;
 assert.deepEqual(weak.choices,[]);
 assert.deepEqual(mistakeSet([weak,gap],['','書いた']),[weak]);
 assert.deepEqual(mistakeSet([weak,gap],['かく','書いた']),[]);
});

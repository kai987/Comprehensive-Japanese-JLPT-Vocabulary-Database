import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveLexical,applicableSenses} from '../web/public/sdk/v1/lexical.mjs';
const entry=(id,form,reading,pos,restrictions=[])=>({id,forms:[form],readings:[reading],pairs:[{form,reading}],senses:[{id:1,pos,glosses:[],restrictions,notes:[]}]});
const e=[entry(1,'検証','けんしょう',['n','vs']),entry(2,'曖昧','あいまい',['adj-na']),entry(3,'漠然','ばくぜん',['adv-to']),entry(4,'色濃い','いろこい',['adj-i']),entry(5,'事前','じぜん',['n','adj-no']),entry(6,'利用料','りようりょう',['n']),entry(7,'錯誤','さくご',['n']),entry(8,'静か','しずか',['adj-na'],[{type:'stagk',value:'別'}]),entry(9,'確認する','かくにんする',['v1']),entry(10,'確認','かくにん',['vs']),entry(11,'同形','どうけい',['vs']),entry(12,'同形','どうけい',['vs'])];
const snapshot={lookup:async q=>{const rows=e.filter(x=>x.pairs.some(p=>p.form===q.word&&p.reading===q.reading));return {status:rows.length===1?'matched':rows.length?'ambiguous':'missing',candidates:rows.map(x=>({id:x.id,pairs:x.pairs})),query:q}},getEntry:async id=>e.find(x=>x.id===id)??null};
test('strict forward verified suffixes and exact-first identity',async()=>{
 for(const [word,reading,id] of [['検証する','けんしょうする',1],['曖昧な','あいまいな',2],['曖昧に','あいまいに',2],['漠然と','ばくぜんと',3],['色濃く','いろこく',4]]){
  const r=await resolveLexical(snapshot,{word,reading});assert.equal(r.status,'morphology');assert.equal(r.candidates[0].id,id);assert.deepEqual(r.original,{word,reading});assert.equal(r.exact.status,'missing');assert.deepEqual(r.candidates[0].supportSenseIds,[1]);
 }
 assert.equal((await resolveLexical(snapshot,{word:'確認する',reading:'かくにんする'})).status,'exact');
});
test('reject incorrect POS, suffix mismatch, homophone, restricted and ambiguous candidates',async()=>{
 for(const [word,reading] of [['事前に','じぜんに'],['検証する','けんしょう'],['利用量','りようりょう'],['錯誤する','さくごする'],['静かな','しずかな']])assert.equal((await resolveLexical(snapshot,{word,reading})).status,'missing');
 assert.equal((await resolveLexical(snapshot,{word:'同形する',reading:'どうけいする'})).status,'morphology-ambiguous');
 assert.equal((await resolveLexical(snapshot,{word:'同形',reading:'どうけい'})).status,'ambiguous');
});
test('restrictions are OR within type and AND across types',()=>{
 const x=entry(1,'甲','こう',['vs'],[{type:'stagk',value:'甲'},{type:'stagk',value:'乙'},{type:'stagr',value:'こう'}]);
 assert.equal(applicableSenses(x,{form:'甲',reading:'こう'},['vs']).length,1);
 assert.equal(applicableSenses(x,{form:'甲',reading:'おつ'},['vs']).length,0);
});

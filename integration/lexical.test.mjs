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
 for(const [word,reading] of [['検証する','けんしょう'],['錯誤する','さくごする'],['静かな','しずかな']])assert.equal((await resolveLexical(snapshot,{word,reading})).status,'missing');
 assert.equal((await resolveLexical(snapshot,{word:'事前に',reading:'じぜんに'})).status,'extension-review');
 assert.equal((await resolveLexical(snapshot,{word:'同形する',reading:'どうけいする'})).status,'morphology-ambiguous');
 assert.equal((await resolveLexical(snapshot,{word:'同形',reading:'どうけい'})).status,'ambiguous');
});
test('restrictions are OR within type and AND across types',()=>{
 const x=entry(1,'甲','こう',['vs'],[{type:'stagk',value:'甲'},{type:'stagk',value:'乙'},{type:'stagr',value:'こう'}]);
 assert.equal(applicableSenses(x,{form:'甲',reading:'こう'},['vs']).length,1);
 assert.equal(applicableSenses(x,{form:'甲',reading:'おつ'},['vs']).length,0);
});

test('reading evidence is explicit, and original audio/surface reading is preserved',async()=>{
 const rows=[entry(1,'同期','どうき',['vs']),entry(2,'書き込む','かきこむ',['v5m']),entry(3,'取り消す','とりけす',['v5s']),entry(4,'現れる','あらわれる',['v1']),entry(5,'上書き','うわがき',['n','vs']),entry(6,'混む','こむ',['v5m'])];
 const s={lookup:async q=>{const hits=rows.filter(e=>e.pairs.some(p=>p.form===q.word&&p.reading===q.reading));return {status:hits.length?'matched':'missing',candidates:hits.map(e=>({id:e.id,pairs:e.pairs})),query:q}},getEntry:async id=>rows.find(x=>x.id===id)};
 assert.equal((await resolveLexical(s,{word:'同期する',reading:'どうき'})).status,'missing');
 const stem=await resolveLexical(s,{word:'同期する',reading:'どうき'},{readingRole:'lemma'});
 assert.equal(stem.status,'reading-adapted');assert.deepEqual(stem.candidates[0].readingEvidence,{originalReading:'どうき',lemmaReading:'どうきする',surfaceReading:null,surfaceForm:null,readingRole:'lemma',dictionaryReading:'どうき'});
 for(const [word,reading,surfaceForm,id,lemmaReading] of [['書き込む','かきこみます','書き込みます',2,'かきこむ'],['取り消す','とりけされた','取り消された',3,'とりけす'],['現れる','あらわれず','現れず',4,'あらわれる'],['上書き','うわがきご','上書き後',5,'うわがき']]){
  const result=await resolveLexical(s,{word,reading},{readingRole:'surface',surfaceForm});assert.equal(result.status,'reading-adapted');assert.equal(result.candidates[0].id,id);
  assert.equal(result.candidates[0].readingEvidence.surfaceReading,reading);assert.equal(result.candidates[0].readingEvidence.lemmaReading,lemmaReading);
  assert.deepEqual(result.original,{word,reading});
 }
 assert.equal((await resolveLexical(s,{word:'書き込む',reading:'かきこみます'},{readingRole:'surface',surfaceForm:'読み込みます'})).status,'missing');
 assert.equal((await resolveLexical(s,{word:'混む',reading:'こみぐあい'},{readingRole:'surface',surfaceForm:'混み具合'})).status,'missing');
});

test('extensions are independent records and do not bind a whole expression to a component or homophone',async()=>{
 const entries=[entry(1549660,'利用','りよう',['n','vs']),entry(1554640,'量','りょう',['n']),entry(2254350,'利用料','りようりょう',['n'])];
 const snap={lookup:async q=>{const hits=entries.filter(x=>x.pairs.some(p=>p.form===q.word&&p.reading===q.reading));return {status:hits.length?'matched':'missing',query:q,candidates:hits.map(x=>({id:x.id,pairs:x.pairs}))}},getEntry:async id=>entries.find(x=>x.id===id)};
 const r=await resolveLexical(snap,{word:'利用量',reading:'りようりょう'});assert.equal(r.status,'extension');assert.equal(r.extension.id,'ext:m180');assert.equal(r.exact.status,'missing');assert.deepEqual(r.candidates,[]);assert.deepEqual(r.extension.excludedIds,[2254350]);assert.ok(r.extension.components.every(c=>c.verified));
 assert.equal((await resolveLexical(snap,{word:'利用料',reading:'りようりょう'})).status,'exact');
 entries.pop();entries.splice(1,1);assert.equal((await resolveLexical(snap,{word:'利用量',reading:'りようりょう'})).status,'extension-review');
});

test('context review is occurrence scoped; exact alternatives remain and stale or changed evidence fails closed',async()=>{
 const one=entry(1604870,'むしろ','むしろ',['adv']),two=entry(1604880,'むしろ','むしろ',['n']);
 one.senses[0].glosses=[{lang:'eng',text:'rather'}];two.senses[0].glosses=[{lang:'eng',text:'woven mat'}];
 const snap={metadata:{snapshot:'18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'},lookup:async q=>({status:'ambiguous',query:q,candidates:[one,two].map(x=>({id:x.id,pairs:x.pairs}))}),getEntry:async id=>id===one.id?one:two};
 const query={word:'むしろ',reading:'むしろ'},occurrence={project:'it-daily',scope:'new',date:'2026-08-19',id:'むしろ',example:'設定を増やすと便利になると思いましたが、むしろ操作が複雑になりました。'};
 const a=await resolveLexical(snap,query,{occurrence});
 assert.equal(a.status,'context-candidate');assert.equal(a.reviewed.selectedId,1604870);assert.equal(a.exact.status,'ambiguous');assert.equal(a.exact.candidates.length,2);
 for(const context of [{},{occurrence:{...occurrence,date:'2026-08-20'}},{occurrence:{...occurrence,example:'筵を敷く。'}}])assert.equal((await resolveLexical(snap,query,context)).status,'ambiguous');
 assert.equal((await resolveLexical({...snap,metadata:{snapshot:'d'.repeat(64)}},query,{occurrence})).status,'ambiguous');
 one.senses[0].glosses=[{lang:'eng',text:'different'}];assert.equal((await resolveLexical(snap,query,{occurrence})).status,'ambiguous');
});

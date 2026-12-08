import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseSupplement,Sense} from '../src/catalog.ts';
import {studyMeaning} from '../src/study-meaning.ts';

const sense=(id:number,text:string,lang='eng'):Sense=>({id,pos:[],restrictions:[],notes:[],glosses:[{lang,text,kind:null}]});
const supplement=(id:number):ChineseSupplement=>({id:1400800,sense:id,sourceHash:'a'.repeat(64),glosses:['补译 '+id],source:'JMdict',method:'ai_assisted',reviewStatus:'unreviewed'});
const pair={form:'相',reading:'あい'};
const entry:Entry={id:1400800,forms:['相'],readings:['あい'],pairs:[pair],senses:[sense(1,'together'),sense(2,'formality')],chineseReferences:[{sourceSense:0,status:'unmatched',glosses:['参考释义']}],chineseSupplements:[supplement(1),supplement(2)]};

test('review cards prefer source-bound supplements over unassigned references',()=>{
 const result=studyMeaning(entry,pair);
 assert.match(result,/义项 1：补译 1/);assert.match(result,/义项 2：补译 2/);
 assert.match(result,/AI 辅助 · 待审校/);assert.doesNotMatch(result,/参考释义/);
});
test('existing Chinese wins only in its own sense; other supplements remain',()=>{
 for(const input of [
  {...entry,senses:[sense(1,'原生中文','zho'),entry.senses[1]]},
  {...entry,translations:[{master_sense:1,glosses:[{text:'已对齐中文'}],review_status:'source_unreviewed'}]}
 ]){
  const result=studyMeaning(input,pair);
  assert.match(result,/^(原生中文|已对齐中文)\n义项 2：补译 2/);
  assert.doesNotMatch(result,/补译 1|参考释义/);
 }
});
test('blank aligned text cannot suppress a valid supplement',()=>{
 const result=studyMeaning({...entry,translations:[{master_sense:1,glosses:[{text:'  '}],review_status:'source_unreviewed'}]},pair);
 assert.match(result,/义项 1：补译 1/);assert.doesNotMatch(result,/参考释义/);
});
test('unassigned references are the Chinese fallback, then original glosses',()=>{
 const withoutSupplements={...entry,chineseSupplements:[]};
 assert.equal(studyMeaning(withoutSupplements,pair),'参考释义（未匹配义项）：参考释义');
 assert.equal(studyMeaning({...withoutSupplements,chineseReferences:[]},pair),'together；formality');
 assert.equal(studyMeaning({...withoutSupplements,chineseReferences:[{sourceSense:0,status:'unmatched',glosses:['  ']}]},pair),'together；formality');
 assert.equal(studyMeaning(undefined,undefined),'');
});

test('actual 上手 readings keep their own supplementary senses',()=>{
 const restricted=(id:number,text:string,reading:string)=>({...sense(id,text),restrictions:[{type:'stagr',value:reading}]});
 const input:Entry={id:1580400,forms:['上手'],readings:['うわて','かみて'],pairs:[{form:'上手',reading:'うわて'},{form:'上手',reading:'かみて'}],
  senses:[sense(1,'upper part'),restricted(2,'upper stream','かみて'),restricted(3,'stage left','かみて'),restricted(4,'skillful (in comparisons)','うわて'),restricted(5,"over-arm grip on opponent's belt",'うわて')],
  translations:[{master_sense:1,glosses:[{text:'上部；上方'}],review_status:'source_unreviewed'}],
  chineseSupplements:['河流上游','舞台上首','更高明','相扑上手'].map((text,i)=>({...supplement(i+2),id:1580400,glosses:[text]}))};
 const before=JSON.stringify(input),uwate=studyMeaning(input,input.pairs![0]),kamite=studyMeaning(input,input.pairs![1]);
 assert.match(uwate,/上部；上方/);assert.match(uwate,/更高明/);assert.match(uwate,/相扑上手/);assert.doesNotMatch(uwate,/河流上游|舞台上首/);
 assert.match(kamite,/河流上游/);assert.match(kamite,/舞台上首/);assert.doesNotMatch(kamite,/更高明|相扑上手/);
 assert.equal(JSON.stringify(input),before);
});

test('written and reading restrictions are both required for every Chinese source',()=>{
 const common=sense(1,'共有','zho');
 const both={...sense(2,'限定中文','zho'),restrictions:[{type:'stagk',value:'甲'},{type:'stagk',value:'乙'},{type:'stagr',value:'こう'}]};
 const reading={...sense(3,'scoped aligned'),restrictions:[{type:'stagr',value:'おつ'}]};
 const input:Entry={id:1,forms:['甲','乙','丙'],readings:['こう','おつ'],pairs:[{form:'甲',reading:'こう'},{form:'乙',reading:'こう'},{form:'甲',reading:'おつ'},{form:'丙',reading:'こう'}],senses:[common,both,reading],translations:[{master_sense:3,glosses:[{text:'读音限定译文'}],review_status:'source_unreviewed'}]};
 assert.equal(studyMeaning(input,input.pairs![0]),'共有；限定中文');
 assert.equal(studyMeaning(input,input.pairs![1]),'共有；限定中文');
 assert.equal(studyMeaning(input,input.pairs![2]),'共有；读音限定译文');
 assert.equal(studyMeaning(input,input.pairs![3]),'共有');
 assert.equal(studyMeaning(input,{form:'丙',reading:'おつ'}),'');
});

test('English fallback is pair-scoped and unassigned references cannot invent reading scope',()=>{
 const input:Entry={id:1,forms:['甲'],readings:['こう','おつ'],pairs:[{form:'甲',reading:'こう'},{form:'甲',reading:'おつ'}],senses:[
  {...sense(1,'alpha'),restrictions:[{type:'stagr',value:'こう'}]},
  {...sense(2,'beta'),restrictions:[{type:'stagr',value:'おつ'}]}],
  chineseReferences:[{sourceSense:0,status:'unmatched',glosses:['无法定位读音的参考']}]};
 assert.equal(studyMeaning(input,input.pairs![0]),'alpha');
 assert.equal(studyMeaning(input,input.pairs![1]),'beta');
 input.chineseReferences=[{sourceSense:0,status:'restricted_review',glosses:['甲读音参考'],candidate:{sense:1,method:'restricted_exact',sharedGlosses:['alpha'],restrictions:[{type:'stagr',value:'こう'}],sourcePairs:[{form:'甲',reading:'こう'}]}}];
 assert.equal(studyMeaning(input,input.pairs![0]),'参考释义（候选义项，待审校）：甲读音参考');
 assert.equal(studyMeaning(input,input.pairs![1]),'beta');
});

test('normalized legacy pairs are resolved without treating kana folding as restriction proof',()=>{
 const input:Entry={id:1,forms:['甲'],readings:['こう','コウ'],pairs:[{form:'甲',reading:'こう'},{form:'甲',reading:'コウ'}],senses:[sense(1,'common'),{...sense(2,'katakana only'),restrictions:[{type:'stagr',value:'コウ'}]}]};
 assert.equal(studyMeaning(input,{form:'甲',reading:'コウ'}),'common；katakana only');
 assert.equal(studyMeaning(input,{form:'甲',reading:'こう'}),'common');
 assert.equal(studyMeaning(input,{form:'甲',reading:'ｺｳ'}),'common');
 assert.equal(studyMeaning({...input,pairs:[input.pairs![1]!]}, {form:'甲',reading:'ｺｳ'}),'common；katakana only');
 assert.equal(studyMeaning(input,{form:'乙',reading:'こう'}),'');
});

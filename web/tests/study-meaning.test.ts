import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseSupplement,Sense} from '../src/catalog.ts';
import {studyMeaning} from '../src/study-meaning.ts';

const sense=(id:number,text:string,lang='eng'):Sense=>({id,pos:[],restrictions:[],notes:[],glosses:[{lang,text,kind:null}]});
const supplement=(id:number):ChineseSupplement=>({id:1400800,sense:id,sourceHash:'a'.repeat(64),glosses:['补译 '+id],source:'JMdict',method:'ai_assisted',reviewStatus:'unreviewed'});
const entry:Entry={id:1400800,forms:['相'],readings:['あい'],senses:[sense(1,'together'),sense(2,'formality')],chineseReferences:[{sourceSense:0,status:'unmatched',glosses:['参考释义']}],chineseSupplements:[supplement(1),supplement(2)]};

test('review cards prefer source-bound supplements over unassigned references',()=>{
 const result=studyMeaning(entry);
 assert.match(result,/义项 1：补译 1/);assert.match(result,/义项 2：补译 2/);
 assert.match(result,/AI 辅助 · 待审校/);assert.doesNotMatch(result,/参考释义/);
});
test('existing Chinese wins only in its own sense; other supplements remain',()=>{
 for(const input of [
  {...entry,senses:[sense(1,'原生中文','zho'),entry.senses[1]]},
  {...entry,translations:[{master_sense:1,glosses:[{text:'已对齐中文'}],review_status:'source_unreviewed'}]}
 ]){
  const result=studyMeaning(input);
  assert.match(result,/^(原生中文|已对齐中文)\n义项 2：补译 2/);
  assert.doesNotMatch(result,/补译 1|参考释义/);
 }
});
test('blank aligned text cannot suppress a valid supplement',()=>{
 const result=studyMeaning({...entry,translations:[{master_sense:1,glosses:[{text:'  '}],review_status:'source_unreviewed'}]});
 assert.match(result,/义项 1：补译 1/);assert.doesNotMatch(result,/参考释义/);
});
test('unassigned references are the Chinese fallback, then original glosses',()=>{
 const withoutSupplements={...entry,chineseSupplements:[]};
 assert.equal(studyMeaning(withoutSupplements),'参考释义（未匹配义项）：参考释义');
 assert.equal(studyMeaning({...withoutSupplements,chineseReferences:[]}),'together；formality');
 assert.equal(studyMeaning({...withoutSupplements,chineseReferences:[{sourceSense:0,status:'unmatched',glosses:['  ']}]}),'together；formality');
 assert.equal(studyMeaning(undefined),'');
});

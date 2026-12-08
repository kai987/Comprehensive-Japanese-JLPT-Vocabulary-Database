import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseReference} from '../src/catalog.ts';
import {groupChineseReferences} from '../src/chinese-reference-layout.ts';
const reference:ChineseReference={sourceSense:0,status:'unmatched',glosses:['互；相；共；同'],candidate:{sense:1,method:'overlap_review',sharedGlosses:['mutually','together']}};
const entry:Entry={id:1400800,forms:['相'],readings:['あい'],senses:[{id:1,pos:['pref'],notes:[],restrictions:[],glosses:[{lang:'eng',kind:null,text:'together'}]},{id:2,pos:['pref'],notes:['&form;'],restrictions:[],glosses:[{lang:'eng',kind:null,text:'adds a nuance of solemnity or formality'}]}],chineseReferences:[reference],translations:[]};
test('place a unique eligible candidate in its own sense, not in unrelated senses',()=>{
 const {bySense,unassigned}=groupChineseReferences(entry);
 assert.deepEqual(bySense.get(1),[reference]);assert.equal(bySense.has(2),false);assert.deepEqual(unassigned,[]);
 assert.deepEqual(entry.chineseReferences,[reference]);
});
test('legacy references, invalid targets, restricted senses and existing aligned meanings stay unassigned',()=>{
 for(const input of [
  {...entry,chineseReferences:[{...reference,candidate:undefined}]},
  {...entry,chineseReferences:[{...reference,candidate:{...reference.candidate!,sense:3}}]},
  {...entry,translations:[{master_sense:1,glosses:[{text:'原译文'}],review_status:'source_unreviewed'}]},
  {...entry,senses:[{...entry.senses[0]!,restrictions:[{type:'stagr',value:'あい'}]},entry.senses[1]!]},
  {...entry,chineseReferences:[reference,{...reference,sourceSense:1}]}
 ]){
  const {bySense,unassigned}=groupChineseReferences(input);assert.equal(bySense.size,0);assert.deepEqual(unassigned,input.chineseReferences);
 }
});

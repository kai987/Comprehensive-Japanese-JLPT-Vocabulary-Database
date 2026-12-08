import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseReference} from '../src/catalog.ts';
import {chineseCandidateLabel,groupChineseReferences} from '../src/chinese-reference-layout.ts';
import {signature} from '../src/entry-signature.ts';
const reference:ChineseReference={sourceSense:0,status:'unmatched',glosses:['互；相；共；同'],candidate:{sense:1,method:'overlap_review',sharedGlosses:['mutually','together']}};
const entry:Entry={id:1400800,forms:['相'],readings:['あい'],senses:[{id:1,pos:['pref'],notes:[],restrictions:[],glosses:[{lang:'eng',kind:null,text:'together'},{lang:'eng',kind:null,text:'mutually'}]},{id:2,pos:['pref'],notes:['&form;'],restrictions:[],glosses:[{lang:'eng',kind:null,text:'adds a nuance of solemnity or formality'}]}],chineseReferences:[reference],translations:[]};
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
  {...entry,senses:[{...entry.senses[0]!,glosses:[...entry.senses[0]!.glosses,{lang:'zho',kind:null,text:'原生中文'}]},entry.senses[1]!]},
  {...entry,senses:[{...entry.senses[0]!,restrictions:[{type:'stagr',value:'あい'}]},entry.senses[1]!]},
  {...entry,chineseReferences:[reference,{...reference,sourceSense:1}]}
 ]){
  const {bySense,unassigned}=groupChineseReferences(input);assert.equal(bySense.size,0);assert.deepEqual(unassigned,input.chineseReferences);
 }
});

test('a source-bound supplemental translation takes priority over an unreviewed candidate',()=>{
 const supplement={id:1400800,sense:1,sourceHash:'a'.repeat(64),glosses:['相互；共同；彼此；同等地'],source:'JMdict' as const,method:'ai_assisted' as const,reviewStatus:'unreviewed' as const};
 const {bySense,unassigned}=groupChineseReferences({...entry,chineseSupplements:[supplement]});
 assert.equal(bySense.size,0);assert.deepEqual(unassigned,[reference]);
});

const restrictedReference:ChineseReference={sourceSense:1,status:'restricted_review',glosses:['与此同时；在此期间'],candidate:{sense:2,method:'restricted_exact',sharedGlosses:['in the meantime','meanwhile'],restrictions:[{type:'stagr',value:'このかん'}],sourcePairs:[{form:'このかん',reading:'このかん'},{form:'この間',reading:'このかん'}]}};
const restrictedEntry:Entry={id:1004690,forms:['この間'],readings:['このあいだ','このかん'],pairs:[{form:'このあいだ',reading:'このあいだ'},{form:'このかん',reading:'このかん'},{form:'この間',reading:'このあいだ'},{form:'この間',reading:'このかん'}],senses:[{id:2,pos:['n'],notes:[],restrictions:[{type:'stagr',value:'このかん'}],glosses:[{lang:'eng',kind:null,text:'meanwhile'},{lang:'eng',kind:null,text:'in the meantime'}]}],chineseReferences:[restrictedReference],translations:[]};

test('restricted candidates keep exact usage scope and never alter source senses or learning signatures',async()=>{
 const before=structuredClone(restrictedEntry),result=groupChineseReferences(restrictedEntry);
 assert.deepEqual(result.bySense.get(2),[restrictedReference]);assert.deepEqual(result.unassigned,[]);
 assert.deepEqual(restrictedEntry,before);
 assert.equal(await signature(restrictedEntry),await signature({...restrictedEntry,chineseReferences:undefined}));
 assert.match(chineseCandidateLabel(restrictedReference),/限定用法待审校/);
 assert.equal(groupChineseReferences({...restrictedEntry,chineseReferences:[{...restrictedReference,status:'unmatched'}]}).bySense.size,1);
});

test('restricted placement requires every restriction, every supplied pair and complete scope coverage',()=>{
 const candidate=restrictedReference.candidate!;
 const badCandidates=[
  {...candidate,restrictions:[{type:'stagr',value:'このあいだ'}]},
  {...candidate,restrictions:[{type:'stagr',value:'このかん'},{type:'stagk',value:'この間'}]},
  {...candidate,sourcePairs:[{form:'この間',reading:'このあいだ'}]},
  {...candidate,sourcePairs:[{form:'不存在',reading:'このかん'}]},
  {...candidate,sourcePairs:[{form:'この間',reading:'このかん'},{form:'このかん',reading:'このかん'}]},
  {...candidate,sharedGlosses:['different meaning']},
  {...candidate,sharedGlosses:['meanwhile']},
  {...candidate,method:'normalized_equal'}
 ];
 for(const invalid of badCandidates){
  const input={...restrictedEntry,chineseReferences:[{...restrictedReference,candidate:invalid} as ChineseReference]};
  assert.equal(groupChineseReferences(input).bySense.size,0,JSON.stringify(invalid));
  assert.deepEqual(groupChineseReferences(input).unassigned,input.chineseReferences);
 }
 const missingPair={...restrictedEntry,pairs:undefined};assert.equal(groupChineseReferences(missingPair).bySense.size,0);
 const multiple={...restrictedEntry,senses:[{...restrictedEntry.senses[0],restrictions:[{type:'stagr',value:'このかん'},{type:'stagr',value:'このあいだ'}]}],chineseReferences:[{...restrictedReference,candidate:{...candidate,restrictions:[{type:'stagr',value:'このかん'},{type:'stagr',value:'このあいだ'}]}} as ChineseReference]};
 assert.equal(groupChineseReferences(multiple).bySense.size,0,'an uncovered reading cannot be silently discarded');
 // Real entry 1339160: the strings exist, but 出し / ダシ is not a valid master pair.
 const dashi:Entry={id:1339160,forms:['出し','出汁'],readings:['だし','ダシ'],pairs:[{form:'出し',reading:'だし'},{form:'出汁',reading:'だし'},{form:'ダシ',reading:'ダシ'}],senses:[{id:2,pos:['n'],notes:[],restrictions:[{type:'stagk',value:'出し'},{type:'stagr',value:'ダシ'}],glosses:[{lang:'eng',kind:null,text:'pretext'}]}],chineseReferences:[{sourceSense:1,status:'restricted_review',glosses:['借口'],candidate:{sense:2,method:'restricted_exact',sharedGlosses:['pretext'],restrictions:[{type:'stagk',value:'出し'},{type:'stagr',value:'ダシ'}],sourcePairs:[{form:'出し',reading:'ダシ'}]}}]};
 assert.equal(groupChineseReferences(dashi).bySense.size,0);
});

const scold='used to scold or reprove',call='used to call out to someone';
const noteReferences:ChineseReference[]=[{sourceSense:0,status:'ambiguous',glosses:['喂（训斥、责备时）；嘿；你这家伙'],candidate:{sense:1,method:'notes_equal',sharedGlosses:['hey!'],sharedNotes:[scold]}},{sourceSense:1,status:'ambiguous',glosses:['喂（招呼人时）；嘿'],candidate:{sense:2,method:'notes_equal',sharedGlosses:['hey!'],sharedNotes:[call]}}];
const noteEntry:Entry={id:1004780,forms:[],readings:['こら'],pairs:[{form:'こら',reading:'こら'}],senses:[{id:1,pos:['int'],restrictions:[],notes:[scold],glosses:[{lang:'eng',kind:null,text:'hey!'}]},{id:2,pos:['int'],restrictions:[],notes:[call],glosses:[{lang:'eng',kind:null,text:'hey!'}]}],chineseReferences:noteReferences};

test('identical English can be positioned by distinct, completely matching usage notes',()=>{
 const {bySense,unassigned}=groupChineseReferences(noteEntry);
 assert.deepEqual(bySense.get(1),[noteReferences[0]]);assert.deepEqual(bySense.get(2),[noteReferences[1]]);assert.deepEqual(unassigned,[]);
 assert.match(chineseCandidateLabel(noteReferences[0]),/用法说明一致，待审校/);
 const normalized={...noteEntry,senses:[{...noteEntry.senses[0],notes:['&col;',' used  to scold\n or reprove ']},noteEntry.senses[1]]};
 assert.equal(groupChineseReferences(normalized).bySense.size,2,'entity labels are not free-form usage notes');
});

test('usage-note evidence cannot be swapped, shortened, or used to suppress dialect and reservations',()=>{
 for(const input of [
  {...noteEntry,chineseReferences:[{...noteReferences[0],candidate:{...noteReferences[0].candidate!,sense:2}}]},
  {...noteEntry,chineseReferences:[{...noteReferences[0],candidate:{...noteReferences[0].candidate!,sharedNotes:['used to scold']}} as ChineseReference]},
  {...noteEntry,chineseReferences:[{...noteReferences[0],status:'unmatched'} as ChineseReference]},
  {...noteEntry,senses:[{...noteEntry.senses[0],notes:[scold,'extra context']}],chineseReferences:[noteReferences[0]]},
  {...noteEntry,senses:[{...noteEntry.senses[0],notes:[scold,'&ksb;']}],chineseReferences:[noteReferences[0]]},
  {...noteEntry,senses:[{...noteEntry.senses[0],restrictions:[{type:'stagr',value:'こら'}]}],chineseReferences:[noteReferences[0]]},
  {...noteEntry,translations:[{master_sense:1,glosses:[{text:'已有译文'}],review_status:'source_unreviewed'}],chineseReferences:[noteReferences[0]]},
  {...noteEntry,chineseReferences:[noteReferences[0],{...noteReferences[0],sourceSense:2}]}
 ])assert.equal(groupChineseReferences(input).bySense.size,0,JSON.stringify(input));
});

test('metadata and one-gloss subset candidates remain reviewed references with existing priority rules',()=>{
 const simple:Entry={id:2,forms:['甲'],readings:['こう'],senses:[{id:1,pos:['n','adj-no'],notes:[],restrictions:[],glosses:[{lang:'eng',kind:null,text:'one'}]}]};
 for(const method of ['metadata_review','gloss_subset_review'] as const){
  const ref:ChineseReference={sourceSense:0,status:'unmatched',glosses:['甲'],candidate:{sense:1,method,sharedGlosses:['one']}};
  assert.deepEqual(groupChineseReferences({...simple,chineseReferences:[ref]}).bySense.get(1),[ref]);
  assert.match(chineseCandidateLabel(ref),/待审校/);
  if(method==='metadata_review')assert.match(chineseCandidateLabel(ref),/英文释义一致，词性／用法标记/);
 }
 const supplement={id:restrictedEntry.id,sense:2,sourceHash:'a'.repeat(64),glosses:['补充译文'],source:'JMdict' as const,method:'ai_assisted' as const,reviewStatus:'unreviewed' as const};
 assert.deepEqual(groupChineseReferences({...restrictedEntry,chineseSupplements:[supplement]}).unassigned,[restrictedReference]);
});

test('口紅 metadata candidate stays with lipstick, preserves native POS and never reaches the vessel-rim sense',async()=>{
 const reference:ChineseReference={sourceSense:0,status:'unmatched',glosses:['口红'],candidate:{sense:1,method:'metadata_review',sharedGlosses:['lipstick']}};
 const lipstick:Entry={id:1276110,forms:['口紅'],readings:['くちべに'],pairs:[{form:'くちべに',reading:'くちべに'},{form:'口紅',reading:'くちべに'}],senses:[{id:1,pos:['n'],restrictions:[],notes:[],glosses:[{lang:'eng',kind:null,text:'lipstick'}]},{id:2,pos:['n'],restrictions:[],notes:[],glosses:[{lang:'eng',kind:null,text:'red rim on a vessel'}]}]};
 const enriched={...lipstick,chineseReferences:[reference]},before=structuredClone(lipstick.senses),grouped=groupChineseReferences(enriched);
 assert.deepEqual(grouped.bySense.get(1),[reference]);assert.equal(grouped.bySense.has(2),false);assert.deepEqual(grouped.unassigned,[]);
 assert.deepEqual(enriched.senses,before);assert.equal(await signature(enriched),await signature(lipstick));
 assert.equal(groupChineseReferences({...lipstick,chineseReferences:[{...reference,candidate:{...reference.candidate!,sense:2}}]}).bySense.size,0);
});

const spellingReference:ChineseReference={sourceSense:0,status:'unmatched',glosses:['人机界面'],candidate:{sense:1,method:'spelling_review',sharedGlosses:['CHI'],glossPairs:[
 {kind:'',source:'CHI',target:'CHI',rule:'exact'},
 {kind:'',source:'computer human interface',target:'computer-human interface',rule:'hyphen_phrase'}
]}};
const spellingEntry:Entry={id:1104090,forms:[],readings:['ヒューマンインタフェース'],pairs:[{form:'ヒューマンインタフェース',reading:'ヒューマンインタフェース'}],senses:[{id:1,pos:['n'],notes:[],restrictions:[],glosses:[
 {lang:'eng',kind:null,text:'CHI'},{lang:'eng',kind:null,text:'computer-human interface'}
]}],chineseReferences:[spellingReference]};

test('spelling references use the complete target English and keep native data and review status',async()=>{
 const before=structuredClone(spellingEntry),result=groupChineseReferences(spellingEntry);
 assert.deepEqual(result.bySense.get(1),[spellingReference]);assert.deepEqual(result.unassigned,[]);
 assert.deepEqual(spellingEntry,before);
 assert.equal(await signature(spellingEntry),await signature({...spellingEntry,chineseReferences:undefined}));
 assert.match(chineseCandidateLabel(spellingReference),/英文拼写形式对应，待审校/);
 assert.match(chineseCandidateLabel({...spellingReference,reviewStatus:'ai_revised_unreviewed'}),/AI复核修订，英文拼写形式对应，待审校/);
 const room:ChineseReference={sourceSense:0,status:'unmatched',glosses:['客房服务'],candidate:{sense:1,method:'spelling_review',sharedGlosses:[],glossPairs:[{kind:'',source:'room-service',target:'room service',rule:'hyphen_phrase'}]}};
 assert.deepEqual(groupChineseReferences({...spellingEntry,senses:[{...spellingEntry.senses[0],glosses:[{lang:'eng',kind:null,text:'room service'}]}],chineseReferences:[room]}).bySense.get(1),[room]);
});

test('spelling placement rejects missing target meanings, kind changes and existing reservations',()=>{
 const base=spellingEntry.senses[0];
 for(const changed of [
  {...base,glosses:[...base.glosses,{lang:'eng',kind:null,text:'a different meaning'}]},
  {...base,glosses:[...base.glosses,base.glosses[0]]},
  {...base,glosses:[...base.glosses,{...base.glosses[0],text:'  CHI\n '}]},
  {...base,glosses:[...base.glosses,{lang:'eng',kind:null,text:' \t '}]},
  {...base,glosses:base.glosses.slice(1)},
  {...base,glosses:base.glosses.map(g=>({...g,kind:'lit'}))},
  {...base,glosses:[base.glosses[0],{lang:'eng',kind:null,text:'computer human interface'}]},
  {...base,restrictions:[{type:'stagr',value:'ヒューマンインタフェース'}]},
  {...base,notes:['&ksb;']},
  {...base,glosses:[...base.glosses,{lang:'zho',kind:null,text:'原生中文'}]}
 ])assert.equal(groupChineseReferences({...spellingEntry,senses:[changed]}).bySense.size,0,JSON.stringify(changed));
 for(const changed of [
  {...spellingEntry,translations:[{master_sense:1,glosses:[{text:'已有译文'}],review_status:'source_unreviewed'}]},
  {...spellingEntry,chineseSupplements:[{id:spellingEntry.id,sense:1,sourceHash:'a'.repeat(64),glosses:['补充译文'],source:'JMdict' as const,method:'ai_assisted' as const,reviewStatus:'unreviewed' as const}]},
  {...spellingEntry,chineseReferences:[spellingReference,{...spellingReference,sourceSense:1}]}
 ])assert.deepEqual(groupChineseReferences(changed).unassigned,changed.chineseReferences);
});

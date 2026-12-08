import test from 'node:test';
import assert from 'node:assert/strict';
import {detail,isChineseCandidate} from '../src/catalog.ts';
import type {ChineseCandidate,ChineseReference,Entry} from '../src/catalog.ts';

const plain:ChineseCandidate={sense:1,method:'normalized_equal',sharedGlosses:['one']};
const restricted:ChineseCandidate={sense:1,method:'restricted_exact',sharedGlosses:['one'],restrictions:[{type:'stagr',value:'ひとつ'}],sourcePairs:[{form:'一つ',reading:'ひとつ'}]};
const notes:ChineseCandidate={sense:1,method:'notes_equal',sharedGlosses:['hey!'],sharedNotes:['used to scold or reprove']};
const valid:[unknown,ChineseReference['status']][]=[
 [plain,'unmatched'],[{...plain,method:'metadata_review'},'unmatched'],[{...plain,method:'gloss_subset_review'},'unmatched'],
 [{sense:1,method:'overlap_review',sharedGlosses:['one','single']},'unmatched'],
 [restricted,'restricted_review'],[restricted,'unmatched'],[notes,'ambiguous']
];
const invalid:[unknown,ChineseReference['status']][]=[
 [null,'unmatched'],[{...plain,method:'unknown'},'unmatched'],[plain,'ambiguous'],[plain,'restricted_review'],[notes,'unmatched'],[restricted,'ambiguous'],
 [{...plain,sense:0},'unmatched'],[{...plain,sense:1.5},'unmatched'],[{...plain,sharedGlosses:[]},'unmatched'],[{...plain,sharedGlosses:['one','one']},'unmatched'],
 [{...plain,sharedGlosses:['single','one']},'unmatched'],[{...plain,sharedGlosses:[' one ']},'unmatched'],[{...plain,method:'overlap_review'},'unmatched'],
 [{...plain,restrictions:[]},'unmatched'],[{...plain,sourcePairs:[]},'unmatched'],[{...plain,sharedNotes:['extra']},'unmatched'],[{...plain,confidence:1},'unmatched'],
 [{...restricted,restrictions:[]},'restricted_review'],[{...restricted,restrictions:[{type:'dial',value:'ksb'}]},'restricted_review'],
 [{...restricted,restrictions:[{type:'stagr',value:' '} ]},'restricted_review'],[{...restricted,restrictions:[restricted.restrictions[0],restricted.restrictions[0]]},'restricted_review'],
 [{...restricted,sourcePairs:[]},'restricted_review'],[{...restricted,sourcePairs:[restricted.sourcePairs[0],restricted.sourcePairs[0]]},'restricted_review'],
 [{...restricted,sourcePairs:[{form:'二つ',reading:'ふたつ'},{form:'一つ',reading:'ひとつ'}]},'restricted_review'],
 [{...restricted,sourcePairs:[{form:'一つ',reading:'ひとつ',extra:true}]},'restricted_review'],
 [{...restricted,sourcePairs:[{form:'一つ',reading:'ふたつ'}]},'restricted_review'],
 [{...restricted,restrictions:[{type:'stagr',value:'ひとつ'},{type:'stagr',value:'ふたつ'}]},'restricted_review'],
 [{...restricted,sharedNotes:['not allowed']},'restricted_review'],[{sense:1,method:'restricted_exact',sharedGlosses:['one'],restrictions:restricted.restrictions},'restricted_review'],
 [{...notes,sharedNotes:[]},'ambiguous'],[{...notes,sharedNotes:['&ksb;']},'ambiguous'],[{...notes,sharedNotes:['same','same']},'ambiguous'],
 [{...notes,sharedNotes:['  used to scold or reprove']},'ambiguous'],[{...notes,sourcePairs:[]},'ambiguous'],[{sense:1,method:'notes_equal',sharedGlosses:['hey!']},'ambiguous']
];

test('each matching method requires its own status and complete evidence',()=>{
 for(const [candidate,status] of valid)assert.equal(isChineseCandidate(candidate,status),true,JSON.stringify(candidate));
 for(const [candidate,status] of invalid)assert.equal(isChineseCandidate(candidate,status),false,JSON.stringify(candidate));
 // Pair ordering follows Python / SQLite Unicode code points, including astral characters.
 assert.equal(isChineseCandidate({...restricted,sourcePairs:[{form:'\uE000',reading:'ひとつ'},{form:'𠀀',reading:'ひとつ'}]},'restricted_review'),true);
 assert.equal(isChineseCandidate({...restricted,sourcePairs:[{form:'𠀀',reading:'ひとつ'},{form:'\uE000',reading:'ひとつ'}]},'restricted_review'),false);
});

test('public runtime loader rejects malformed evidence instead of only accepting new method names',async()=>{
 const original=globalThis.fetch;
 const base:Entry={id:41,forms:['一つ'],readings:['ひとつ'],pairs:[{form:'一つ',reading:'ひとつ'}],senses:[],translations:[]};
 const manifest={mode:'public' as const,snapshot:'a'.repeat(64),created:'2026-12-08',entries:1,sources:[],credits:{},license:'test',chineseReferenceCount:1};
 let index=0;
 try{
  for(const [candidate,status] of [...valid,...invalid]){
   const references=[{sourceSense:0,status,glosses:['参考译文'],candidate}];
   globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-references.json')?[{id:41,references}]:[base]));
   const result=detail({...manifest,version:'matching-'+(++index)},41);
   if(isChineseCandidate(candidate,status))assert.deepEqual((await result).chineseReferences,references);
   else await assert.rejects(result,/中文候选义项格式无效/);
  }
  for(const references of [
   [{sourceSense:0,status:'unmatched',glosses:['甲']},{sourceSense:0,status:'unmatched',glosses:['乙']}],
   [{sourceSense:0,status:'unmatched',glosses:['甲'],candidate:plain},{sourceSense:1,status:'unmatched',glosses:['乙'],candidate:plain}]
  ]){
   globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-references.json')?[{id:41,references}]:[base]));
   await assert.rejects(detail({...manifest,version:'matching-'+(++index)},41),/中文.*(格式无效|重复)/);
  }
 }finally{globalThis.fetch=original}
});

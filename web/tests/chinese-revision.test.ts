import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseRevision} from '../src/catalog.ts';
import {detail} from '../src/catalog.ts';
import {visibleRevisions,revisionKey,revisionLabel} from '../src/chinese-revision-view.ts';
import {studyMeaning} from '../src/study-meaning.ts';
import {signature} from '../src/entry-signature.ts';

const sense={id:3,pos:['adj-i'],notes:[],restrictions:[],glosses:[{lang:'eng',text:'lifeless',kind:null}]};
const old={master_sense:3,source_id:'1245370',source_sense:2,glosses:[{text:'了无生气的；毫无生机的'}],review_status:'source_unreviewed'};
const entry:Entry={id:1245370,forms:['虚しい','空しい'],readings:['むなしい'],pairs:[{form:'虚しい',reading:'むなしい'},{form:'空しい',reading:'むなしい'}],senses:[sense],translations:[old]};
const revision:ChineseRevision={id:1245370,sense:3,sourceId:'1245370',sourceSense:2,sourceHash:'a'.repeat(64),originalGlosses:['了无生气的；毫无生机的'],glosses:['无生命的；已死去的'],source:'Tomoshi',method:'ai_assisted',reviewStatus:'unreviewed',reason:'该义项指无生命、死去，避免仅理解为精神不振。',evidence:['https://kotobank.jp/word/example']};

test('revision changes visible study text while retaining source and card identity',async()=>{
 const before=JSON.stringify(entry),enriched={...entry,chineseRevisions:[revision]};
 assert.equal(visibleRevisions(enriched).get(revisionKey(3,2)),revision);
 assert.match(revisionLabel(revision),/修订译文 · AI 辅助 · 待审校/);
 assert.match(studyMeaning(enriched),/^无生命的；已死去的（修订译文 · AI 辅助 · 待审校）$/);
 assert.equal(await signature(enriched),await signature(entry));
 assert.equal(JSON.stringify(entry),before);
 assert.deepEqual(enriched.translations,[old]);
});

test('revision cannot replace a different source, original gloss, restricted or native sense',()=>{
 const enriched={...entry,chineseRevisions:[revision]};
 for(const value of [
  {...enriched,id:1},
  {...enriched,translations:[{...old,source_sense:1}]},
  {...enriched,translations:[{...old,source_id:'different'}]},
  {...enriched,translations:[{...old,glosses:[{text:'已更新的原译'}]}]},
  {...enriched,translations:[old,old]},
  {...enriched,senses:[{...sense,id:4}]},
  {...enriched,senses:[{...sense,restrictions:[{type:'stagr',value:'むなしい'}]}]},
  {...enriched,senses:[{...sense,glosses:[{lang:'zho',text:'原生中文',kind:null}]}]}
 ])assert.equal(visibleRevisions(value).size,0);
 assert.equal(visibleRevisions(undefined).size,0);
});

test('detail enrichment never mutates the cached core entry',async()=>{
 const previous=globalThis.fetch,meta={mode:'public' as const,version:'7'.repeat(20),snapshot:'a'.repeat(64),created:'2026-12-08',entries:1,sources:[],credits:{},license:'test'};
 globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-revisions.json')?[revision]:[entry]));
 try{
  const result=await detail({...meta,chineseRevisionCount:1,chineseRevisionEntryCount:1},entry.id);
  assert.deepEqual(result.chineseRevisions,[revision]);
  assert.deepEqual(result.translations,[old]);
  assert.equal((await detail(meta,entry.id)).chineseRevisions,undefined);
 }finally{globalThis.fetch=previous}
});

test('browser rejects unsafe evidence, duplicate revisions, count mismatch and inflated review status',async()=>{
 const previous=globalThis.fetch,base={mode:'public' as const,snapshot:'a'.repeat(64),created:'2026-12-08',entries:1,sources:[],credits:{},license:'test',chineseRevisionCount:1,chineseRevisionEntryCount:1};
 const cases=[ [{...revision,evidence:['javascript:alert(1)']}], [revision,revision], [], [{...revision,reviewStatus:'reviewed'}] ];
 try{
  for(let i=0;i<cases.length;i++){
   globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-revisions.json')?cases[i]:[entry]));
   await assert.rejects(()=>detail({...base,version:(i+1).toString().repeat(20)},entry.id),/中文修订译文/);
  }
 }finally{globalThis.fetch=previous}
});

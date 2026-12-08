import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,ChineseSupplement} from '../src/catalog.ts';
import {visibleSupplements,supplementLabel} from '../src/chinese-supplement-view.ts';
import {signature} from '../src/entry-signature.ts';
const sense={id:2,pos:['pref'],notes:['&form;'],restrictions:[],glosses:[{lang:'eng',text:'adds a nuance of solemnity or formality',kind:null}]};
const base:Entry={id:1400800,forms:['相'],readings:['あい'],pairs:[{form:'相',reading:'あい'}],senses:[sense],translations:[]};
const supplement:ChineseSupplement={id:1400800,sense:2,sourceHash:'a'.repeat(64),glosses:['增添庄重、郑重或正式的语气'],source:'JMdict',method:'ai_assisted',reviewStatus:'unreviewed'};
test('supplement uses exact sense and preserves signature',async()=>{
 const enriched={...base,chineseSupplements:[supplement]};
 assert.equal(visibleSupplements(enriched).get(2),supplement);
 assert.match(supplementLabel(supplement),/AI 辅助 · 待审校/);
 assert.equal(await signature(base),await signature(enriched));
 assert.equal(visibleSupplements({...enriched,translations:[{master_sense:2,glosses:[{text:'已有译文'}],review_status:'source_unreviewed'}]}).size,0);
 assert.equal(visibleSupplements({...enriched,senses:[{...sense,id:3}]}).size,0);
});
test('verified detail loading adds supplement without mutating base entry',async()=>{
 const {detail}=await import('../src/catalog.ts');
 const previous=globalThis.fetch,version='e'.repeat(20),meta={mode:'public' as const,version,snapshot:'a'.repeat(64),created:'2026-12-07',entries:1,sources:[],credits:{},license:'test'};
 globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-supplements.json')?[supplement]:[base]));
 try{
  const result=await detail({...meta,chineseSupplementCount:1,chineseSupplementEntryCount:1},1400800);
  assert.deepEqual(result.chineseSupplements,[supplement]);
  assert.equal((await detail(meta,1400800)).chineseSupplements,undefined);
 }finally{globalThis.fetch=previous}
});

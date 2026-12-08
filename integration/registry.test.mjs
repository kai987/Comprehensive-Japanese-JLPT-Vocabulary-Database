import test from 'node:test';
import assert from 'node:assert/strict';
import {buildRegistry,relatedOccurrences,itOccurrences,n1Occurrences,sourceLink} from './registry.mjs';
import {referenceKey} from '../web/public/sdk/v1/client.mjs';
const metadata={snapshot:'a'.repeat(64),version:'b'.repeat(20),created:'2026-12-07',credits:{dictionary:'JMdict'},license:'CC BY-SA 4.0'};
const make=(project,id,word,reading)=>({project,scope:'lesson',date:'2026-12-07',id,word,reading,level:'N1'});
const snapshot={metadata,lookupMany:async queries=>queries.map(q=>{
 const candidates=q.word==='紙'?[{id:1,pairs:[{form:'紙',reading:q.reading}]}]:q.word==='あい'?[{id:2},{id:3}]:[];
 return {status:candidates.length>1?'ambiguous':candidates.length?'matched':'missing',snapshot:metadata.snapshot,version:metadata.version,candidates};
}),makeReference:async(id,form,reading)=>({schema:1,ent_seq:id,form,reading,key:referenceKey(id,form,reading),snapshot:metadata.snapshot,version:metadata.version,fingerprint:'c'.repeat(64)})};
test('unifies exact pairs without rewriting project identities or collapsing different readings',async()=>{
 const rows=[make('it-daily','old-a','紙','かみ'),make('n1','n1-v-1','紙','カミ'),make('n1','other-reading','紙','し'),make('n1','ambiguous','あい','あい'),make('it-daily','missing','技術新語','ぎじゅつしんご'),make('n1','no-reading','紙','')];
 const before=JSON.stringify(rows),r=await buildRegistry(rows,snapshot);
 assert.equal(JSON.stringify(rows),before);assert.equal(r.summary.uniqueReferences,2);assert.equal(r.summary.sharedExactReferences,1);assert.equal(r.summary.sharedEntryIds,1);
 assert.deepEqual(r.occurrences.map(x=>x.status),['matched','matched','matched','ambiguous','missing','missing-reading']);
 const ref=r.references[referenceKey(1,'紙','かみ')];assert.deepEqual(relatedOccurrences(r,ref).items.map(x=>x.id),['old-a','n1-v-1']);
 assert.equal(relatedOccurrences(r,{...ref,version:'d'.repeat(20)}).status,'needs-refresh');
 assert.equal(relatedOccurrences(r,{...ref,fingerprint:'e'.repeat(64)}).status,'unresolved');
 await assert.rejects(buildRegistry([rows[0],rows[0]],snapshot),/Duplicate source/);
});
test('only extracts public structured vocab; reading identity is stable, source link names date',()=>{
 const a=itOccurrences({lessons:{'2026-12-07':{zh:{vocabulary:[{identity:'it-old',term:'紙',reading:'かみ',level:'N1'}],reviewVocabulary:[],readingVocabulary:[{form:'紙',term:'紙',reading:'かみ'}]}}}});
 const n=n1Occurrences([{date:'2026-12-07',vocabulary:[{id:'n1-old',word:'紙',reading:'かみ',jlpt:'N2'}]}]);
 assert.equal(a.length,2);assert.equal(a[0].id,'it-old');assert.equal(n[0].id,'n1-old');
 assert.equal(a[1].scope,'reading');assert.equal(n[0].project,'n1');
});
test('snapshot mismatch is a failure not a missing result',async()=>{
 await assert.rejects(buildRegistry([make('it-daily','x','紙','かみ')],{...snapshot,lookupMany:async()=>[{snapshot:'wrong',version:metadata.version,candidates:[],status:'missing'}]}),/Mixed dictionary snapshots/);
});

test('reading vocabulary stays linked to the report after removal from learning pages',()=>{
 assert.equal(sourceLink({project:'it-daily',scope:'reading',date:'2026-12-07'}),'https://kai987.github.io/japan-it-ai-daily/ja/daily/2026-12-07/');
 assert.equal(sourceLink({project:'it-daily',scope:'new',date:'2026-12-07'}),'https://kai987.github.io/japan-it-ai-daily/ja/japanese/2026-12-07/');
});

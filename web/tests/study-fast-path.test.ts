import test from 'node:test';
import assert from 'node:assert/strict';
import {detail} from '../src/catalog.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import {studyMeaning} from '../src/study-meaning.ts';
import {signature} from '../src/entry-signature.ts';
import {createSearchDraft} from '../src/search-draft.ts';
import {learningCatalogFixture} from './fixtures/japanese-learning.mjs';

test('cold review loads only answer layers and never narrows a later dictionary detail',async()=>{
 const f=await learningCatalogFixture({version:'ac'.repeat(10)}),prior=globalThis.fetch;
 const id=f.entry.id;
 const meta={...f.metadata,pitchAccent:1,pitchAccentTargetCount:1,pitchAccentEntryCount:0,pitchAccentPatternCount:0} as Manifest;
 f.set(f.version+'/entries/'+id%1024+'.json',[{...f.entry,levels:[{source:'fixture',level:'N1'}]}]);
 globalThis.fetch=f.fetchImpl;
 try{
  const study=await detail(meta,id,undefined,'study');
  assert.equal(study.japaneseStatus,'available');
  assert.equal(f.calls.length,4);
  assert.ok(!f.calls.some(path=>/learning|pitch-accent/.test(path)));
  assert.equal(study.examples,undefined);
  assert.equal(study.japaneseSources,undefined);
  const full=await detail(meta,id);
  assert.equal(full.japaneseLearningStatus,'available');
  assert.deepEqual(full.examples,f.entry.examples);
  assert.ok(f.calls.some(path=>path.endsWith('pitch-accent.json')));
  assert.equal(await signature(study),await signature(full));
  for(const pair of f.entry.pairs)for(const language of ['ja','zh','en'] as const){
   assert.equal(studyMeaning(study,pair,language),studyMeaning(full,pair,language));
  }
 }finally{globalThis.fetch=prior}
});

test('local review requests the lightweight view and accepts a legacy full response',async()=>{
 const f=await learningCatalogFixture(),prior=globalThis.fetch;
 const urls:string[]=[];
 globalThis.fetch=async input=>{urls.push(String(input));return Response.json(f.enriched)};
 try{
  const card=await detail({mode:'local'} as Manifest,f.entry.id,undefined,'study');
  assert.deepEqual(urls,['/api/entry/'+f.entry.id+'?view=study']);
  assert.equal(card.japaneseLearningNotes,undefined);
  assert.equal(await signature(card),await signature(f.entry as Entry));
  assert.deepEqual(card.japaneseDefinitions,f.definitions);
 }finally{globalThis.fetch=prior}
});

test('draft is scoped to one dictionary and survives review unmounts and navigation',()=>{
 const draft=createSearchDraft(),other=createSearchDraft(),observed:unknown[]=[];
 const stop=draft.subscribe(()=>observed.push(draft.get()));
 draft.set('上手','うわて');
 const current=draft.get();
 draft.set('上手','うわて');
 assert.equal(draft.get(),current);
 assert.deepEqual(other.get(),{query:'',reading:''});
 stop();
 draft.set('紙','かみ');
 assert.deepEqual(observed,[{query:'上手',reading:'うわて'}]);
 assert.deepEqual(draft.get(),{query:'紙',reading:'かみ'});
});

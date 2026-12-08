import test from 'node:test';
import assert from 'node:assert/strict';
import {detail} from '../src/catalog.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import {signature} from '../src/entry-signature.ts';
import {attachJapaneseLearning,japaneseLearningForSense,learningExampleTranslation} from '../src/japanese-learning.ts';
import {readableSenses} from '../src/readable-senses.ts';
import {learningCatalogFixture,learningFixtureEntry} from './fixtures/japanese-learning.mjs';

test('core detail shares the flat learning load and keeps both notes without changing study signatures',async()=>{
 const f=await learningCatalogFixture({version:'91'.repeat(10)}),previous=globalThis.fetch;globalThis.fetch=f.fetchImpl;
 try{
  const [a,b]=await Promise.all([detail(f.metadata as Manifest,f.entry.id),detail(f.metadata as Manifest,f.entry.id)]);
  assert.equal(a.japaneseStatus,'available');assert.equal(a.japaneseLearningStatus,'available');
  assert.deepEqual(a.japaneseLearningNotes?.map(note=>note.sense),[1,2]);assert.deepEqual(a,b);
  assert.equal(f.calls.filter(path=>path.endsWith('/japanese-learning.json')).length,1);
  assert.equal(f.calls.length,5);
  assert.equal(await signature(a),await signature(f.entry as Entry));
  assert.deepEqual(readableSenses(a,'ja').readable.map(s=>s.id),[1,2]);
  assert.deepEqual(readableSenses(a,'zh').readable.map(s=>s.id),[1,2]);
  assert.deepEqual(readableSenses(a,'en').readable.map(s=>s.id),[1]);
  assert.deepEqual(japaneseLearningForSense(a,2),[f.notes[1]]);
 }finally{globalThis.fetch=previous}
});

test('core learning failure and retry preserve successful Japanese and original entry fields',async()=>{
 const f=await learningCatalogFixture({version:'92'.repeat(10)}),path=f.version+'/japanese-learning.json',previous=globalThis.fetch;
 globalThis.fetch=f.fetchImpl;f.failed.add(path);
 try{
  const first=await detail(f.metadata as Manifest,f.entry.id);
  assert.equal(first.japaneseLearningStatus,'error');assert.equal(first.japaneseStatus,'available');
  assert.deepEqual(first.senses,f.entry.senses);assert.deepEqual(first.japaneseDefinitions,f.definitions);
  const requests=f.calls.length;
  f.failed.delete(path);
  const second=await detail(f.metadata as Manifest,f.entry.id);
  assert.equal(second.japaneseLearningStatus,'available');
  assert.deepEqual(second.japaneseDefinitions,first.japaneseDefinitions);
  assert.deepEqual(f.calls.slice(requests),[path]);
 }finally{globalThis.fetch=previous}
});

test('legacy and invalid optional learning capability make no learning request',async()=>{
 for(const invalid of [false,true]){
  const f=await learningCatalogFixture({version:(invalid?'93':'94').repeat(10),capability:false}),previous=globalThis.fetch;
  if(invalid)Object.assign(f.metadata,{japaneseLearningEntryCount:1});
  globalThis.fetch=f.fetchImpl;
  try{
   const found=await detail(f.metadata as Manifest,f.entry.id);
   assert.equal(found.japaneseStatus,'available');
   assert.equal(found.japaneseLearningStatus,invalid?'error':undefined);
   assert.equal(f.calls.some(path=>path.endsWith('/japanese-learning.json')),false);
  }finally{globalThis.fetch=previous}
 }
});

test('local API learning notes are validated independently and corrupted notes cannot hide Japanese',async()=>{
 const f=await learningFixtureEntry(),previous=globalThis.fetch;
 globalThis.fetch=async()=>new Response(JSON.stringify({...f.enriched,japaneseLearningNotes:[{...f.notes[0],explanationZh:'tampered'},f.notes[1]]}));
 try{
  const found=await detail({mode:'local'} as Manifest,f.entry.id);
  assert.equal(found.japaneseLearningStatus,'error');assert.deepEqual(found.japaneseLearningNotes,[]);
  assert.deepEqual(found.japaneseDefinitions,f.definitions);assert.deepEqual(found.senses,f.entry.senses);
 }finally{globalThis.fetch=previous}
 const unsupported=await attachJapaneseLearning(f.enriched as Entry,undefined);
 assert.equal(unsupported.japaneseLearningStatus,'unsupported');
});

test('example translations require the literal parent record and exact indexed Japanese string',async()=>{
 const f=await learningFixtureEntry(),note=f.notes[0],parent=f.definitions[0];
 assert.equal(learningExampleTranslation(note,parent,0),note.exampleTranslations[0].zh);
 assert.equal(learningExampleTranslation(note,parent,2),note.exampleTranslations[2].zh);
 assert.equal(learningExampleTranslation(note,parent,3),undefined);
 assert.equal(learningExampleTranslation(note,{...parent,key:'different-parent'},0),undefined);
 assert.equal(learningExampleTranslation(note,{...parent,sourceHash:'0'.repeat(64)},0),undefined);
 assert.equal(learningExampleTranslation(note,{...parent,examples:[parent.examples[0]+' ',...parent.examples.slice(1)]},0),undefined);
 assert.equal(learningExampleTranslation(undefined,parent,0),undefined);
});

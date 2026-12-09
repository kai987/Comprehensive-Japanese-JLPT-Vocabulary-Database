import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hasPitchAccent,pitchLevels,pitchMorae,pitchTargetHash,validatePitchCatalog,validatePitchEntry,validatePitchSources} from '../public/sdk/v1/client.mjs';
import {learningCatalogFixture} from './fixtures/japanese-learning.mjs';
import {attachPitchAccent,pitchForPair,pitchType} from '../src/pitch-accent.ts';

// Invented accent patterns exercise the contract; they are not vocabulary data.
async function fixture(capability=true){
 const f=await learningCatalogFixture();
 f.entry.levels=[{source:'fixture',level:'N1'}];f.missing.levels=[{source:'fixture',level:'N2'}];
 f.set(f.version+'/entries/'+f.entry.id%1024+'.json',[f.entry]);
 f.set(f.version+'/entries/'+f.missing.id%1024+'.json',[f.missing]);
 const pair=f.entry.pairs[1],pronunciation='カリコーモクコー';
 const pattern={...pair,senseIds:[1],pronunciation,morae:pitchMorae(pronunciation),accentTypes:[5,0],
  pos:['名詞','普通名詞','一般','*'],conjugationType:'*',lemma:'合成試験用',lemmaId:'1',accentConnection:'C1',
  sourceRows:[{line:1,lexiconId:'1',rowSha256:'9'.repeat(64)}]};
 const record={id:f.entry.id,targetHash:await pitchTargetHash(f.entry),patterns:[pattern]};
 const sources=[JSON.parse(readFileSync(new URL('../../scripts/pitch-accent-source.json',import.meta.url),'utf8'))];
 if(capability)Object.assign(f.metadata,{pitchAccent:1,pitchAccentEntryCount:1,pitchAccentPatternCount:1,pitchAccentTargetCount:2});
 f.set('manifest.json',f.metadata);f.set(f.version+'/pitch-accent.json',[record]);f.set(f.version+'/pitch-accent-sources.json',sources);f.seal();
 return {...f,record,pattern,sources};
}

test('pitch uses independent opt-in; legacy and default SDK reads make no accent requests',async()=>{
 for(const capability of [false,true]){
  const f=await fixture(capability),s=await f.client.openSnapshot();
  assert.deepEqual(await s.getEntry(f.entry.id),f.entry);
  await s.getEntry(f.entry.id,{japanese:true,learning:true});
  assert.equal(f.calls.some(p=>p.includes('/pitch-accent')),false);
  const result=await s.getEntry(f.entry.id,{pitchAccent:true});
  assert.equal(result?.pitchAccentStatus,capability?'available':'unsupported');
  assert.equal(result?.japaneseStatus,undefined);
  assert.equal(f.calls.filter(p=>p.endsWith('/pitch-accent.json')).length,capability?1:0);
  await assert.rejects(s.getEntry(f.entry.id,{pitchAccent:'yes'} as never),{code:'input'});
 }
});

test('nucleus numbers and morae distinguish flat, initial, medial and final patterns',()=>{
 assert.deepEqual(pitchMorae('キャット'),['キャ','ッ','ト']);
 assert.deepEqual(pitchMorae('シンユー'),['シ','ン','ユ','ー']);
 assert.deepEqual(pitchMorae('ティー'),['ティ','ー']);
 assert.deepEqual(pitchLevels(3,0),['L','H','H','H']);
 assert.deepEqual(pitchLevels(3,1),['H','L','L','L']);
 assert.deepEqual(pitchLevels(3,2),['L','H','L','L']);
 assert.deepEqual(pitchLevels(3,3),['L','H','H','L']);
 assert.deepEqual([0,1,2,3].map(n=>pitchType(n,3)),['平板型','头高型','中高型','尾高型']);
 assert.deepEqual(pitchLevels(1,0),['L','H']);assert.deepEqual(pitchLevels(1,1),['H','L']);
 for(const bad of ['', 'ァ', 'ッャ', 'キャュ', 'かな'])assert.throws(()=>pitchMorae(bad));
 assert.throws(()=>pitchLevels(3,4));assert.throws(()=>pitchLevels(0,0));
});

test('scope, pair selection, source order, sharing and detached ownership remain explicit',async()=>{
 const f=await fixture(),s=await f.client.openSnapshot();
 const [a,b]=await Promise.all([s.getEntry(f.entry.id,{pitchAccent:true}),s.getEntry(f.entry.id,{pitchAccent:true})]);
 assert.deepEqual(a?.pitchAccents,[f.pattern]);assert.deepEqual(a?.pitchAccents?.[0].accentTypes,[5,0]);
 assert.equal(f.calls.filter(p=>p.endsWith('/pitch-accent.json')).length,1);
 assert.equal(pitchForPair(a!.pitchAccents!,f.entry.pairs[0]).length,0);
 assert.equal(pitchForPair(a!.pitchAccents!,f.entry.pairs[1]).length,1);
 a!.pitchAccents![0].accentTypes[0]=1;
 assert.deepEqual(b?.pitchAccents,[f.pattern]);
 assert.equal((await s.getEntry(f.missing.id,{pitchAccent:true}))?.pitchAccentStatus,'missing');
 const g=await fixture();g.entry.levels=[];g.set(g.version+'/entries/'+g.entry.id%1024+'.json',[g.entry]);g.seal();
 const outside=await (await g.client.openSnapshot()).getEntry(g.entry.id,{pitchAccent:true});
 assert.equal(outside?.pitchAccentStatus,'out_of_scope');assert.equal(g.calls.some(p=>p.includes('/pitch-accent')),false);
});

test('accent HTTP/checksum faults preserve both Japanese layers and retry only failed accent data',async()=>{
 for(const mode of ['http','checksum']){
  const f=await fixture(),s=await f.client.openSnapshot(),path=f.version+'/pitch-accent.json',original=f.data.get(path);
  if(mode==='http')f.failed.add(path);else f.data.set(path,'[]');
  const result=await s.getEntry(f.entry.id,{japanese:true,learning:true,pitchAccent:true});
  assert.equal(result?.pitchAccentStatus,'error');assert.deepEqual(result?.pitchAccents,[]);
  assert.equal(result?.japaneseStatus,'available');assert.equal(result?.japaneseLearningStatus,'available');
  const successfulCalls=f.calls.filter(p=>p.includes('/japanese')).length;
  f.failed.delete(path);f.data.set(path,original);
  assert.equal((await s.getEntry(f.entry.id,{japanese:true,learning:true,pitchAccent:true}))?.pitchAccentStatus,'available');
  assert.equal(f.calls.filter(p=>p.includes('/japanese')).length,successfulCalls);
 }
});

test('all five levels load accents while legacy two-level source scope stays explicit',async()=>{
 for(const level of ['N1','N2','N3','N4','N5']){
  const f=await fixture();f.entry.levels=[{source:'fixture',level}];
  f.record.targetHash=await pitchTargetHash(f.entry);
  f.set(f.version+'/entries/'+f.entry.id%1024+'.json',[f.entry]);
  f.set(f.version+'/pitch-accent.json',[f.record]);f.seal();
  const result=await (await f.client.openSnapshot()).getEntry(f.entry.id,{pitchAccent:true});
  assert.equal(result?.pitchAccentStatus,'available',level);
  assert.deepEqual(result?.pitchAccents,[f.pattern]);
 }
 const legacy=await fixture();legacy.sources[0].scope=['N1','N2'];
 legacy.missing.levels=[{source:'fixture',level:'N3'}];legacy.metadata.pitchAccentTargetCount=1;
 legacy.set('manifest.json',legacy.metadata);
 legacy.set(legacy.version+'/entries/'+legacy.missing.id%1024+'.json',[legacy.missing]);
 legacy.set(legacy.version+'/pitch-accent-sources.json',legacy.sources);legacy.seal();
 const snapshot=await legacy.client.openSnapshot();
 assert.equal((await snapshot.getEntry(legacy.entry.id,{pitchAccent:true}))?.pitchAccentStatus,'available');
 const outside=await snapshot.getEntry(legacy.missing.id,{pitchAccent:true});
 assert.equal(outside?.pitchAccentStatus,'out_of_scope');
 assert.deepEqual(outside?.pitchAccentSources,[]);
 const ui=await attachPitchAccent(legacy.missing,{record:undefined,sources:validatePitchSources(legacy.sources)});
 assert.equal(ui.pitchAccentStatus,'out_of_scope');assert.deepEqual(ui.pitchAccents,[]);
 assert.throws(()=>validatePitchSources([{...legacy.sources[0],scope:['N1','N2','N9']}]),{code:'schema'});
});

test('resealing cannot authorize wrong target pairs, POS, morae, counts or source attribution',async()=>{
 const f=await fixture();
 validatePitchSources(f.sources);validatePitchCatalog([f.record],f.metadata);
 assert.deepEqual(await validatePitchEntry(f.record,f.entry),[f.pattern]);
 for(const patch of [{accentTypes:[20]},{accentTypes:[]},{morae:['カ']},{sourceRows:[]},{senseIds:[2]},{pos:['動詞','一般','*','*']},{reading:'カナ'},{form:'別の表記'}]){
  const row={...f.record,patterns:[{...f.pattern,...patch}]};
  await assert.rejects(async()=>{validatePitchCatalog([row],f.metadata);await validatePitchEntry(row,f.entry)});
 }
 const changed=structuredClone(f.entry);changed.senses[0].pos=['adv'];
 await assert.rejects(validatePitchEntry(f.record,changed),{code:'snapshot'});
 assert.throws(()=>validatePitchCatalog([],f.metadata));
 assert.throws(()=>hasPitchAccent({pitchAccent:1}));
 assert.throws(()=>validatePitchSources([{...f.sources[0],licenseText:''}]));
 f.set(f.version+'/pitch-accent.json',[{...f.record,targetHash:'0'.repeat(64)}]);f.seal();
 const result=await (await f.client.openSnapshot()).getEntry(f.entry.id,{pitchAccent:true});
 assert.equal(result?.pitchAccentStatus,'error');assert.deepEqual(result?.senses,f.entry.senses);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {indexWords,relationsFor,supported,verifiedJson} from '../src/wlsp/index.ts';
import checks from '../src/wlsp/checks.json' with {type:'json'};
import type {Entry,Manifest} from '../src/catalog.ts';

async function payload<T>(name:'dictionary'|'wlsp'){
 const bytes=await readFile(new URL('../src/wlsp/'+name+'.json',import.meta.url));
 return verifiedJson<T>(new Uint8Array(bytes).buffer,checks[name]);
}
const dictionary=await payload<Parameters<typeof indexWords>[0]>('dictionary');
const thesaurus=await payload<Parameters<typeof indexWords>[1]>('wlsp');
const index=indexWords(dictionary,thesaurus);
const meta={mode:'public',snapshot:checks.snapshot,integrityHash:checks.inventory} as Manifest;
function pack(level:string):Manifest{
 return {...meta,offlineLevel:level,sourceInventory:checks.inventory,integrityHash:'f'.repeat(64)};
}
function entry(id:number):Entry{
 const {sense,level,form,reading,lemmas}=index.entries.get(id)!;
 return {id,forms:[form],readings:[reading],pairs:[{form,reading}],levels:[{source:'fixture',level}],
  senses:[{id:sense,pos:[],restrictions:[],glosses:[],notes:[]}],pitchAccentStatus:'available',
  pitchAccents:lemmas.map(lemmaId=>({form,reading,senseIds:[sense],lemmaId}))} as Entry;
}

test('pinned resources are separate, unique, scoped and reversible in both directions',()=>{
 assert.equal(index.entries.size,2097);
 assert.equal(index.groups.size,590);
 assert.equal(index.contrasts.size,102);
 assert.equal(thesaurus.contrasts.length,51);
 assert.equal(thesaurus.records.filter(r=>r[5].length).length,2087);
 assert.equal(dictionary.rows.length>index.entries.size,true);
 const counts=new Map<string,number>();
 for(const [id,w] of index.entries){
  const e=entry(id),before=JSON.stringify(e);
  const view=relationsFor(index,meta,e)!;
  const level=relationsFor(index,pack(w.level),e)!;
  assert.ok(view&&level&&view.word.id===id);
  assert.ok(!level.contrast||level.contrast.word.level===w.level);
  assert.ok(level.related.every(other=>other.level===w.level));
  if(view.contrast){
   const other=view.contrast.word;
   assert.notEqual(other.id,id);
   assert.equal(index.contrasts.get(other.id)?.word.id,id);
   assert.equal(view.contrast.type,index.contrasts.get(other.id)?.type);
  }
  if(w.lemmas.length)counts.set(w.level,1+(counts.get(w.level)??0));
  else assert.ok(view.contrast&&!view.related.length);
  assert.ok(view.related.length<=5);
  assert.equal(new Set(view.related.map(x=>x.id)).size,view.related.length);
  assert.ok(view.related.every(x=>x.id!==id&&x.code===w.code&&x.id!==view.contrast?.word.id));
  assert.equal(JSON.stringify(e),before);
 }
 assert.deepEqual(Object.fromEntries(counts),{N1:979,N2:504,N3:408,N4:99,N5:97});
});

test('no loose kana match or unverified sense, pitch, local catalog or stale pack',()=>{
 for(const id of [1207610,1512670,1237410,1476410,1049180])assert.ok(!index.entries.has(id));
 const e=entry(1206820);
 assert.equal(relationsFor(index,meta,e)?.word.category,'学習・習慣・記憶');
 assert.equal(relationsFor(index,meta,e)?.related[0].form,'修学');
 assert.equal(relationsFor(index,pack('N4'),e),undefined);
 assert.ok(!supported({...meta,mode:'local'}));
 assert.ok(!supported({...meta,snapshot:'stale'}));
 assert.ok(!supported({...pack('N3'),sourceInventory:undefined}));
 assert.ok(!supported({...meta,integrityHash:'stale'}));
 for(const change of [{pairs:[]},{pairs:[{form:'がくしゅう',reading:'がくしゅう'}]},
  {senses:[{...e.senses[0],id:5}]},{senses:[{...e.senses[0],restrictions:[{type:'stagk',value:'學習'}]}]},
  {pitchAccents:[]},{pitchAccents:[{...e.pitchAccents![0],lemmaId:'0'}]},
  {pitchAccents:[{...e.pitchAccents![0],senseIds:[2]}]}]){
  assert.equal(relationsFor(index,meta,{...e,...change}),undefined);
 }
});

test('an offline pack never links outside the active level',()=>{
 const e=entry(1254790);
 assert.equal(relationsFor(index,meta,e)?.contrast?.word.id,1550880);
 const limited=relationsFor(index,pack('N5'),e)!;
 assert.equal(limited.contrast,undefined);
 assert.equal(limited.limited,true);
 assert.equal(relationsFor(index,pack('N5'),entry(1191320))?.contrast?.word.id,1446070);
});

test('reject changed, ambiguous or dangling inputs before recommendations',async()=>{
 await assert.rejects(verifiedJson(new TextEncoder().encode('{}').buffer,checks.wlsp),/integrity/);
 assert.throws(()=>indexWords({...dictionary,snapshot:'old'},thesaurus),/snapshot/);
 assert.throws(()=>indexWords({...dictionary,rows:[dictionary.rows[0],dictionary.rows[0]]},thesaurus),/ambiguous/);
 for(const bad of [[0,1,'test'],[583,583,'test'],[583,591,'test']] as [number,number,string][]){
  assert.throws(()=>indexWords(dictionary,{...thesaurus,contrasts:[...thesaurus.contrasts,bad]}),/contrast/);
 }
});

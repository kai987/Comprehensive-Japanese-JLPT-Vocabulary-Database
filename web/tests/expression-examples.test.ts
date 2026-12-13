import test from 'node:test';
import assert from 'node:assert/strict';
import {japaneseTargetHash} from '../public/sdk/v1/client.mjs';
import {attachExpressions,expressionForSense} from '../src/expression-examples.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import {detail} from '../src/catalog.ts';
import {signature} from '../src/entry-signature.ts';
import {exampleCoverage,readableSenses} from '../src/readable-senses.ts';

const pair={form:'例',reading:'れい'},other={form:'れい',reading:'れい'};
const sense={id:4,pos:['exp'],glosses:[{lang:'eng',text:'one',kind:null}],restrictions:[{type:'stagk',value:'例'}],notes:[]};
const entry={id:11,forms:['例'],readings:['れい'],pairs:[pair,other],senses:[sense,{...sense,id:6,pos:['n']}]};
const meta:Manifest={mode:'public',snapshot:'f'.repeat(64),created:'2026-12-07',version:'a'.repeat(20),entries:1,sources:[],credits:{},license:'test',expressionExamples:1,expressionExampleCount:1};
const example={id:11,sense:4,ja:'例を挙げる。',zh:'举个例子。',targetHash:await japaneseTargetHash(entry,4),pair,
 jaHash:'a'.repeat(64),method:'ai_assisted',reviewStatus:'unreviewed',caution:'核对'};

test('project examples appear on their exact sense and pair without changing study or source data',async()=>{
 const loaded=await attachExpressions(meta,entry,'valid',async path=>{
  assert.equal(path,'expression-examples/11.json');return [example]
 });
 assert.deepEqual(expressionForSense(loaded,sense),example);
 assert.equal(expressionForSense(loaded,sense,other),undefined);
 assert.equal(expressionForSense(loaded,entry.senses[1]),undefined);
 assert.equal(loaded.examples,undefined);
 assert.equal(await signature(loaded),await signature(entry));
 for(const lang of ['zh','ja','en'] as const){
  assert.deepEqual(exampleCoverage(loaded,lang,readableSenses(loaded,lang).readable),{shown:1,total:2,missing:[6],hidden:[]});
 }
});

test('stale, corrupted, duplicated and out-of-scope examples fail independently of the dictionary',async()=>{
 const wrong={...example,pair:other};
 const errors=[[wrong],[{...example,sense:6}],[{...example,zh:''}],[{...example,reviewStatus:'reviewed'}],[example,example],[{...example,targetHash:'a'.repeat(64)}]];
 for(const [index,rows] of errors.entries()){
  const loaded=await attachExpressions(meta,entry,'error'+index,async()=>rows);
  assert.equal(loaded.expressionError,true);
  assert.equal(loaded.senses,entry.senses);
  assert.deepEqual(loaded.expressionExamples,[]);
 }
 const partial=await attachExpressions(meta,entry,'retry',async()=>{throw Error('interrupted')});
 assert.equal(partial.expressionError,true);
 const retry=await attachExpressions(meta,entry,'retry',async()=>[example]);
 assert.deepEqual(retry.expressionExamples,[example]);
});

test('old catalogs and entries outside the filter never request shards',async()=>{
 let requests=0;
 const read=async()=>{requests++;return []};
 const plain:Entry={...entry,senses:[entry.senses[1]]};
 assert.equal(await attachExpressions({...meta,expressionExamples:undefined},entry,'old',read),entry);
 assert.equal(await attachExpressions(meta,plain,'plain',read),plain);
 assert.equal(requests,0)
});

test('dictionary view joins the supplement without enriching quiz, lesson or study inputs',async()=>{
 const previous=globalThis.fetch,paths:string[]=[];
 globalThis.fetch=async url=>{
  const path=String(url).split(meta.version+'/')[1];paths.push(path);
  if(path==='entries/11.json')return Response.json([entry]);
  if(path==='expression-examples/11.json')return Response.json([example]);
  throw Error('unexpected lookup '+path)
 };
 try{
  for(const view of ['study','practice','lesson','dictation'] as const)
   assert.equal((await detail(meta,11,undefined,view)).expressionExamples,undefined);
  assert.deepEqual(paths,['entries/11.json']);
  assert.deepEqual((await detail(meta,11)).expressionExamples,[example]);
 }finally{globalThis.fetch=previous}
});

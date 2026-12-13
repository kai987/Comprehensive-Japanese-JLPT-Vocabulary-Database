import type {Entry,Manifest,Sense} from './catalog.ts';
import {japaneseTargetHash} from '../public/sdk/v1/client.mjs';
import type {Pair} from '../public/sdk/v1/client.mjs';
import {createSearchCache} from './cache.ts';
import {applies} from './study-meaning.ts';

export type ExpressionExample={
 id:number;sense:number;targetHash:string;pair:Pair;ja:string;zh:string;jaHash:string;
 method:'ai_assisted';reviewStatus:'unreviewed';caution?:string;
};
const buckets=32;
const cache=createSearchCache<Map<number,ExpressionExample[]>>(4,{maxWeight:3000,
 weight:groups=>[...groups.values()].reduce((n,rows)=>n+rows.length,0)});
const text=(v:unknown):v is string=>typeof v==='string'&&!!v.trim()&&v.length<=1000;
const hash=(v:unknown)=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const same=(a:Pair,b:Pair)=>a.form===b.form&&a.reading===b.reading;
const positive=(v:number)=>Number.isSafeInteger(v)&&v>0;

function parse(rows:unknown,bucket:number){
 if(!Array.isArray(rows)||rows.length>12019)throw Error('Invalid expression bucket');
 const groups=new Map<number,ExpressionExample[]>();
 for(const r of rows){
  if(!r||!positive(r.id)||r.id%buckets!==bucket||!positive(r.sense)||
     !hash(r.targetHash)||!hash(r.jaHash)||!text(r.pair?.form)||!text(r.pair.reading)||
     !text(r.ja)||!text(r.zh)||r.ja===r.zh||r.method!=='ai_assisted'||r.reviewStatus!=='unreviewed'||
     (r.caution!==undefined&&!text(r.caution)))throw Error('Invalid expression example');
  const group=groups.get(r.id)??[];
  if(group.some(x=>x.sense===r.sense))throw Error('Duplicate expression sense');
  group.push(r);groups.set(r.id,group);
 }
 return groups;
}

// Source checks are independent of coverage. Never add a draft to Entry.examples.
async function verify(entry:Entry,rows:ExpressionExample[]){
 const pairs=entry.pairs;
 if(!pairs)throw Error('Missing expression pairs');
 for(const r of rows){
  const sense=entry.senses.find(s=>s.id===r.sense);
  if(!sense||!pairs.some(p=>same(p,r.pair))||!applies(sense,r.pair)||
     r.targetHash!==await japaneseTargetHash({...entry,pairs},r.sense))throw Error('Expression target changed');
 }
 return rows;
}

export async function attachExpressions(meta:Manifest,entry:Entry,namespace:string,read:(path:string)=>Promise<unknown>):Promise<Entry>{
 const local=meta.mode==='local';
 if(local&&!entry.expressionExamples||!local&&meta.expressionExamples!==1)return entry;
 if(!entry.senses.some(s=>s.pos.some(p=>p==='exp'||p==='&exp;')))return entry;
 try{
  const bucket=entry.id%buckets;
  const path='expression-examples/'+bucket+'.json';
  const load=async()=>parse(await read(path),bucket);
  const data=local?parse(entry.expressionExamples,bucket):
   await cache.get(JSON.stringify([namespace,meta.version,meta.integrityHash,path]),load);
  const examples=await verify(entry,data.get(entry.id)??[]);
  return {...entry,expressionExamples:examples};
 }catch{
  return {...entry,expressionExamples:[],expressionError:true};
 }
}

export function expressionForSense(entry:Entry,sense:Sense,pair?:Pair){
 return entry.expressionExamples?.find(row=>row.id===entry.id&&row.sense===sense.id&&(!pair||same(row.pair,pair)));
}

import {createAsyncLru} from './cache.ts';
import {hasJapaneseLearning,validateJapaneseLearning,validateJapaneseLearningCatalog} from '../public/sdk/v1/client.mjs';
import type {JapaneseDefinition,JapaneseLearningNote} from '../public/sdk/v1/client.mjs';
import type {Entry,Manifest} from './catalog.ts';

export type {JapaneseLearningNote};
type Reader=<T>(path:string)=>Promise<T>;
const cache=createAsyncLru<Map<number,JapaneseLearningNote[]>>(16,{maxWeight:10000,weight:rows=>[...rows.values()].reduce((n,notes)=>n+notes.length,0)});
const fields=['japaneseLearning','japaneseLearningEntryCount','japaneseLearningNoteCount','learningIndex','learningCounts'];
export function hasJapaneseLearningMetadata(m:Manifest){return fields.some(k=>Object.hasOwn(m,k))}

const BUCKETS=127;
function learningBucket(m:Manifest,id:number){
 const counts=m.learningCounts;
 if(m.learningIndex!==1||!Array.isArray(counts)||counts.length!==BUCKETS)throw new Error('学习补充分桶索引无效');
 let entries=0,notes=0;
 for(const pair of counts){
  if(!Array.isArray(pair)||pair.length!==2||!pair.every(Number.isSafeInteger)||
     pair[0]<0||pair[0]>pair[1]||(pair[0]===0&&pair[1]!==0))throw new Error('学习补充分桶数量无效');
  entries+=pair[0];notes+=pair[1];
 }
 if(entries!==m.japaneseLearningEntryCount||notes!==m.japaneseLearningNoteCount)throw new Error('学习补充分桶总数不一致');
 return counts[id%BUCKETS];
}

/** Keep the SDK v1 flat catalog contract for older snapshots. A declared
 * shard must validate independently and never falls back to unchecked data. */
export async function loadJapaneseLearning(m:Manifest,id:number,read:Reader,namespace=''){
 const indexed=Object.hasOwn(m,'learningIndex')||Object.hasOwn(m,'learningCounts');
 if(!hasJapaneseLearning(m as unknown as Record<string,unknown>)){
  if(indexed)throw new Error('学习补充缺少父索引');
  return undefined;
 }
 const counts=indexed?learningBucket(m,id):undefined;
 if(counts?.[0]===0)return [];
 const bucket=id%BUCKETS;
 const path=indexed?'learning/'+bucket+'.json':'japanese-learning.json';
 const key=[namespace,m.version??m.snapshot,m.integrityHash??'unchecked',path].join('|');
 const groups=await cache.get(key,async()=>{
  const metadata=counts?{...m,japaneseLearningEntryCount:counts[0],japaneseLearningNoteCount:counts[1]}:m;
  const validated=await validateJapaneseLearningCatalog(await read(path),metadata as unknown as Record<string,unknown>);
  if(indexed)for(const entryId of validated.keys()){
   if(entryId%BUCKETS!==bucket)throw new Error('学习补充分桶编号不一致');
  }
  return validated;
 });
 return groups.get(id)??[];
}

/** Learning failure preserves successful core and Japanese fields unchanged. */
export async function attachJapaneseLearning(entry:Entry,notes:unknown):Promise<Entry>{
 try{
  if(notes instanceof Error||entry.japaneseStatus==='error'||entry.japaneseStatus==='unsupported'||!entry.pairs)throw new Error('学习补充的父日文释义不可用');
  if(notes===undefined)return {...entry,japaneseLearningNotes:[],japaneseLearningStatus:'unsupported'};
  const validated=await validateJapaneseLearning(notes,{...entry,pairs:entry.pairs});
  return {...entry,japaneseLearningNotes:validated,japaneseLearningStatus:validated.length?'available':'missing'};
 }catch{return {...entry,japaneseLearningNotes:[],japaneseLearningStatus:'error'}}
}

export function japaneseLearningForSense(entry:Entry,sense:number){
 return (entry.japaneseLearningNotes??[]).filter(note=>note.id===entry.id&&note.sense===sense);
}

/** Literal parent/index binding also guards display code; never normalize text. */
export function learningExampleTranslation(note:JapaneseLearningNote|undefined,definition:JapaneseDefinition,index:number){
 if(!note||note.definitionKey!==definition.key||note.definitionHash!==definition.sourceHash||note.targetHash!==definition.targetHash)return undefined;
 const translated=note.exampleTranslations[index];
 return translated&&translated.ja===definition.examples[index]?translated.zh:undefined;
}

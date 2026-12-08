import {createAsyncLru} from './cache.ts';
import {hasJapaneseLearning,validateJapaneseLearning,validateJapaneseLearningCatalog} from '../public/sdk/v1/client.mjs';
import type {JapaneseDefinition,JapaneseLearningNote} from '../public/sdk/v1/client.mjs';
import type {Entry,Manifest} from './catalog.ts';

export type {JapaneseLearningNote};
type Reader=<T>(path:string)=>Promise<T>;
const cache=createAsyncLru<Map<number,JapaneseLearningNote[]>>(2,{maxWeight:10000,weight:rows=>[...rows.values()].reduce((n,notes)=>n+notes.length,0)});
const fields=['japaneseLearning','japaneseLearningEntryCount','japaneseLearningNoteCount'];
export function hasJapaneseLearningMetadata(m:Manifest){return fields.some(k=>Object.hasOwn(m,k))}

/** A snapshot keeps one complete flat learning file, grouped by entry ID. */
export async function loadJapaneseLearning(m:Manifest,id:number,read:Reader,namespace=''){
 if(!hasJapaneseLearning(m as unknown as Record<string,unknown>))return undefined;
 const key=namespace+'|'+(m.version??m.snapshot)+'|'+(m.integrityHash??'unchecked');
 const groups=await cache.get(key,async()=>validateJapaneseLearningCatalog(await read('japanese-learning.json'),m as unknown as Record<string,unknown>));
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

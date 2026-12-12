import {createAsyncLru} from './cache.ts';
import {validateJapaneseDefinitions,validateJapaneseSources} from '../public/sdk/v1/client.mjs';
import type {JapaneseDefinition,JapaneseSource} from '../public/sdk/v1/client.mjs';
import type {Entry,Manifest} from './catalog.ts';

export type {JapaneseDefinition,JapaneseSource};
export type DefinitionLanguage='ja'|'zh'|'en';
export type JapaneseStatus='available'|'missing'|'error'|'unsupported';
type JapaneseBucket=[number,number,number];
type JapaneseRow={id:number;definitions:JapaneseDefinition[]};
type Reader=<T>(path:string)=>Promise<T>;
const BUCKETS=256;
const indexCache=createAsyncLru<JapaneseBucket[]>(2);
const sourceCache=createAsyncLru<JapaneseSource[]>(2);
const bucketCache=createAsyncLru<Map<number,JapaneseDefinition[]>>(6,{maxWeight:12000,weight:rows=>[...rows.values()].reduce((n,r)=>n+r.length,0)});
const preferenceKey='vocab-definition-language-v1';
const natural=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
const capabilityFields=['japaneseIndex','japaneseBucketCount','japaneseEntryCount','japaneseDefinitionCount','japaneseCandidateCount','japaneseSupplementCount','japaneseReviewedCount'];
export function hasJapaneseMetadata(m:Manifest){return capabilityFields.some(k=>Object.hasOwn(m,k))}

export function definitionLanguage():DefinitionLanguage{
 try{const value=localStorage.getItem(preferenceKey);if(value==='zh'||value==='en')return value}catch{/* Optional preference storage. */}
 return 'ja';
}
export function rememberDefinitionLanguage(value:DefinitionLanguage){
 try{localStorage.setItem(preferenceKey,value)}catch{/* Dictionary remains usable without storage. */}
}
function require(ok:unknown,message:string):asserts ok{if(!ok)throw new Error(message)}
export function checkJapaneseCapability(m:Record<string,unknown>){
 const counts=['japaneseEntryCount','japaneseDefinitionCount','japaneseCandidateCount','japaneseSupplementCount','japaneseReviewedCount'];
 const fields=['japaneseIndex','japaneseBucketCount',...counts];
 if(!fields.some(k=>Object.hasOwn(m,k)))return;
 require(fields.every(k=>Object.hasOwn(m,k))&&m.japaneseIndex===1&&m.japaneseBucketCount===BUCKETS&&counts.every(k=>natural(m[k])),'日文释义能力标记无效');
 const n=m.japaneseDefinitionCount as number;
 require((m.japaneseEntryCount as number)<=Math.min(Number(m.entries),n)&&(m.japaneseCandidateCount as number)+(m.japaneseSupplementCount as number)<=n&&(m.japaneseReviewedCount as number)<=n,'日文释义数量不一致');
}

/** Immutable sidecars share pending requests and bounded, snapshot-keyed caches. */
export async function loadJapaneseDetails(m:Manifest,id:number,read:Reader,namespace=''){
 if(!hasJapaneseMetadata(m))return undefined;
 checkJapaneseCapability(m as unknown as Record<string,unknown>);
 const key=namespace+'|'+(m.version??m.snapshot)+'|'+(m.integrityHash??'unchecked'),bucket=id%BUCKETS;
 const [index,sources]=await Promise.all([
  indexCache.get(key,async()=>{
   const rows=await read<JapaneseBucket[]>('japanese/index.json');
   require(Array.isArray(rows)&&rows.length===BUCKETS&&rows.every((r,i)=>Array.isArray(r)&&r.length===3&&r[0]===i&&r.every(natural)&&r[1]<=r[2]),'日文释义分桶索引无效');
   require(rows.reduce((n,r)=>n+r[1],0)===m.japaneseEntryCount&&rows.reduce((n,r)=>n+r[2],0)===m.japaneseDefinitionCount,'日文释义分桶数量不一致');
   return rows;
  }),
  sourceCache.get(key,async()=>{
   const rows=await read<JapaneseSource[]>('japanese/sources.json');
   validateJapaneseSources(rows);return rows;
  }),
 ]);
 if(index[bucket][1]===0)return {definitions:[],sources};
 const found=await bucketCache.get(key+'|'+bucket,async()=>{
  const rows=await read<JapaneseRow[]>('japanese/entries/'+bucket+'.json'),groups=new Map<number,JapaneseDefinition[]>();let count=0;
  require(Array.isArray(rows),'日文释义分桶格式无效');
  for(const row of rows){
   require(row&&Object.keys(row).length===2&&natural(row.id)&&row.id>0&&row.id%BUCKETS===bucket&&!groups.has(row.id)&&Array.isArray(row.definitions)&&row.definitions.length>0,'日文释义分桶词条无效');
   count+=row.definitions.length;groups.set(row.id,row.definitions);
  }
  require(groups.size===index[bucket][1]&&count===index[bucket][2],'日文释义分桶内容数量不一致');
  return groups;
 });
 return {definitions:found.get(id)??[],sources};
}

/** A failing optional layer never replaces a valid core dictionary entry. */
export async function attachJapanese(entry:Entry,result:Awaited<ReturnType<typeof loadJapaneseDetails>>|Error):Promise<Entry>{
 if(result instanceof Error)return {...entry,japaneseStatus:'error'};
 if(!result)return {...entry,japaneseStatus:'unsupported'};
 try{
  if(!entry.pairs)throw new Error('词条缺少实际表记读音关系');
  await validateJapaneseDefinitions(result.definitions,{...entry,pairs:entry.pairs},result.sources);
  return {...entry,japaneseDefinitions:result.definitions,japaneseSources:result.sources,japaneseStatus:result.definitions.length?'available':'missing'};
 }catch{return {...entry,japaneseStatus:'error'}}
}
export function japaneseForSense(entry:Entry,sense:number){
 return (entry.japaneseDefinitions??[]).filter(d=>d.sense===sense&&(d.status==='supplement'||d.status==='reviewed'));
}
export function japaneseReviewLabel(d:JapaneseDefinition,t:(label:string)=>string=label=>label){
 if(d.reviewStatus==='reviewed')return t('人工审校')+' · '+d.reviewer+' · '+d.reviewDate;
 if(d.status==='supplement')return t(d.method==='ai_assisted'?'AI 辅助整理 · 未人工审校':'原创补充 · 未人工审校');
 return t(d.status==='candidate'?'义项候选 · 待审校':'来源参考 · 尚未对应义项');
}

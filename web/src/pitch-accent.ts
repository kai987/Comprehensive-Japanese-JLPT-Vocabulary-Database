import {createAsyncLru} from './cache.ts';
import {hasPitchAccent,pitchInScope,validatePitchCatalog,validatePitchEntry,validatePitchSources} from '../public/sdk/v1/client.mjs';
import type {PitchRecord,PitchSource,PitchPattern,PitchStatus,Entry as SdkEntry} from '../public/sdk/v1/client.mjs';
import type {Entry,Manifest} from './catalog.ts';

export type {PitchPattern,PitchSource,PitchStatus};
type Reader=<T>(path:string)=>Promise<T>;
type PitchData={record:PitchRecord|undefined;sources:PitchSource[]};
const cache=createAsyncLru<{index:Map<number,PitchRecord>;sources:PitchSource[]}>(2,{maxWeight:20000,weight:value=>value.index.size});
export function hasPitchMetadata(m:Manifest){return ['pitchAccent','pitchAccentEntryCount','pitchAccentPatternCount','pitchAccentTargetCount'].some(k=>Object.hasOwn(m,k))}
export async function loadPitchAccent(m:Manifest,id:number,read:Reader,namespace=''):Promise<PitchData|undefined>{
 if(!hasPitchAccent(m as unknown as Record<string,unknown>))return undefined;
 const key=namespace+'|'+(m.version??m.snapshot)+'|'+(m.integrityHash??'unchecked');
 const data=await cache.get(key,async()=>{
  const [rows,sources]=await Promise.all([read('pitch-accent.json'),read('pitch-accent-sources.json')]);
  return {index:validatePitchCatalog(rows,m as unknown as Record<string,unknown>),sources:validatePitchSources(sources)};
 });
 return {record:data.index.get(id),sources:data.sources};
}
export async function attachPitchAccent(entry:Entry,data:PitchData|Error|undefined):Promise<Entry>{
 if(!pitchInScope(entry))return {...entry,pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'out_of_scope'};
 try{
  if(data instanceof Error||!entry.pairs)throw new Error('音调数据不可用');
  if(data===undefined)return {...entry,pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'unsupported'};
  if(!pitchInScope(entry,data.sources[0].scope))return {...entry,pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'out_of_scope'};
  const patterns=await validatePitchEntry(data.record,entry as SdkEntry);
  return {...entry,pitchAccents:patterns,pitchAccentSources:data.sources,pitchAccentStatus:patterns.length?'available':'missing'};
 }catch{return {...entry,pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'error'}}
}
export function pitchType(accent:number,length:number){return accent===0?'平板型':accent===1?'头高型':accent===length?'尾高型':'中高型'}
export function pitchForPair(patterns:PitchPattern[],pair:{form:string;reading:string}){
 return patterns.filter(p=>p.form===pair.form&&p.reading===pair.reading);
}

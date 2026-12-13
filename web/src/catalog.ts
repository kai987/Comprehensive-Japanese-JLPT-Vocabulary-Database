import {attachExpressions} from './expression-examples.ts';
import type {ExpressionExample} from './expression-examples.ts';
import {suggest,possibleForms,spanMatches,voicingVariant} from './suggestions.ts';
import {attachPitchAccent,hasPitchMetadata,loadPitchAccent} from './pitch-accent.ts';
import {pitchInScope} from '../public/sdk/v1/client.mjs';
import type {PitchPattern,PitchSource,PitchStatus} from './pitch-accent.ts';
import {createAsyncLru,createSearchCache} from './cache.ts';
import {selectedManifest,useSaved} from './pack-registry.ts';
import {openPublicManifest,readVerifiedShard} from './public-integrity.ts';
import {isChineseGlossPairs} from './chinese-gloss-variants.ts';
import {pagedBrowse} from './paged-browse.ts';
import {attachJapanese,loadJapaneseDetails,hasJapaneseMetadata} from './japanese-definitions.ts';
import type {JapaneseDefinition,JapaneseSource,JapaneseStatus} from './japanese-definitions.ts';
import {attachJapaneseLearning,hasJapaneseLearningMetadata,loadJapaneseLearning} from './japanese-learning.ts';
import type {JapaneseLearningNote} from './japanese-learning.ts';
import type {ChineseGlossPair} from './chinese-gloss-variants.ts';
import {searchChinese,hasHan} from './chinese-search.ts';
import {searchEnglish,englishBucket} from './english-search.ts';
import {compareRank,loadRanks} from './search-rank.ts';
export type SearchMode='auto'|'zh'|'en';
export type SearchOptions={span?:boolean;hints?:boolean;meaning?:boolean|'zh'|'en';preview?:boolean;relatedTo?:number};
export type Manifest={
 expressionExamples?:1;expressionExampleCount?:number;
 offlineLevel?:string;
 sourceInventory?:string;
 chineseSearch?:1;
 chineseSearchRevisions?:1;
 chineseSearchTermBuckets?:number;
 chineseSearchEntryBuckets?:number;
 englishSearch?:1;
 englishTermBuckets?:number;
 englishPairBuckets?:number;
 posMembershipIndex?:1;
 learningIndex?:1;
 learningCounts?:[number,number][];
 pitchAccent?:1;pitchAccentEntryCount?:number;pitchAccentPatternCount?:number;pitchAccentTargetCount?:number;mode:'local'|'public';kanaIndex?:boolean;kanaCounts?:Record<string,number>;posIndex?:boolean;posCounts?:Record<string,number>;browseIndex?:1;browseBlockSize?:number;chineseIndex?:1;chineseBucketCount?:number;japaneseIndex?:1;japaneseBucketCount?:number;japaneseEntryCount?:number;japaneseDefinitionCount?:number;japaneseCandidateCount?:number;japaneseSupplementCount?:number;japaneseReviewedCount?:number;japaneseLearning?:1;japaneseLearningEntryCount?:number;japaneseLearningNoteCount?:number;snapshot:string;created:string;version?:string;integrityHash?:string;entries:number;levelCount?:number;chineseCount?:number;chineseReferenceCount?:number;chineseReferenceOnlyCount?:number;chineseCandidateCount?:number;chineseSupplementCount?:number;chineseSupplementEntryCount?:number;exampleCount?:number;sources:string[];credits:Record<string,string>;license:string;modifications?:string};
export type Hit={id:number;form:string;reading:string;tier?:string;score?:number;suggestion?:'base'|'spelling';voicing?:true;matchedMeaning?:string;meaningSource?:number;meaningSense?:number;meaningRevised?:boolean;matchedQuery?:string;meaningLanguage?:'en'|'zh';level?:string};
export type IndexRow=[string,number,string,string,string,string];
export type Sense={id:number;glosses:{lang:string;text:string;kind:string|null}[];pos:string[];restrictions:{type:string;value:string}[];notes:string[]};
export type ChineseRestriction={type:'stagk'|'stagr';value:string};
export type ChineseCandidate={sense:number;sharedGlosses:string[]}&(
 {method:'normalized_equal'|'metadata_review'|'gloss_subset_review'|'overlap_review';restrictions?:never;sourcePairs?:never;sharedNotes?:never;glossPairs?:never}|
 {method:'restricted_exact';restrictions:ChineseRestriction[];sourcePairs:{form:string;reading:string}[];sharedNotes?:never;glossPairs?:never}|
 {method:'notes_equal';sharedNotes:string[];restrictions?:never;sourcePairs?:never;glossPairs?:never}|
 {method:'spelling_review';glossPairs:ChineseGlossPair[];restrictions?:never;sourcePairs?:never;sharedNotes?:never}
);
export type ChineseReference={sourceSense:number;status:'unmatched'|'ambiguous'|'restricted_review';glosses:string[];reviewStatus?:'ai_revised_unreviewed';candidate?:ChineseCandidate};
export type ChineseSupplement={id:number;sense:number;sourceHash:string;glosses:string[];source:'JMdict';method:'ai_assisted'|'human';reviewStatus:'unreviewed'|'reviewed'};
export type Entry={expressionExamples?:ExpressionExample[];expressionError?:boolean;pitchAccents?:PitchPattern[];pitchAccentSources?:PitchSource[];pitchAccentStatus?:PitchStatus;japaneseDefinitions?:JapaneseDefinition[];japaneseSources?:JapaneseSource[];japaneseStatus?:JapaneseStatus;japaneseLearningNotes?:JapaneseLearningNote[];japaneseLearningStatus?:JapaneseStatus;chineseSupplements?:ChineseSupplement[];chineseReferences?:ChineseReference[];id:number;forms:string[];readings:string[];pairs?:{form:string;reading:string}[];senses:Sense[];levels?:{source:string;level:string}[];translations?:{master_sense:number;glosses:{text:string}[];review_status:string}[];examples?:{sense:number;source_type:string;source_id:string;ja:string;en:string;target:string}[];notes?:{id:number;source_table:string;source_key:string;locale:string;data:unknown;review_status:string}[];frequencies?:Record<string,{lemma:string;reading:string;pos:string;rank:number;frequency:number;pmw:number}[]>;priority?:{tier:string;score:number;features:unknown};examEvidence?:{word_id:string;lemma:string;session:string;role:string;evidence_class:string;review_status:string;candidates:number}[]};
export function norm(s:string){return s.trim().normalize('NFKC').replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96))}
/** SQLite sorts UTF-8 text by Unicode code point, not JavaScript UTF-16 units. */
function compareKeys(a:string,b:string):number{
 if(a===b)return 0;
 let i=0,j=0;
 while(i<a.length&&j<b.length){
  const x=a.codePointAt(i)!,y=b.codePointAt(j)!;
  if(x!==y)return x-y;
  i+=x>0xffff?2:1;j+=y>0xffff?2:1;
 }
 return a.length-i-(b.length-j);
}
/** Matching evidence uses NFC and whitespace only; spelling and case stay significant. */
export function normalizeChineseEvidence(value:string){return value.normalize('NFC').replace(/\s+/gu,' ').trim()}
function record(value:unknown):value is Record<string,unknown>{return !!value&&typeof value==='object'&&!Array.isArray(value)}
function exactKeys(value:Record<string,unknown>,keys:string[]){return Object.keys(value).length===keys.length&&keys.every(key=>Object.hasOwn(value,key))}
function evidenceTexts(value:unknown,minimum=1):value is string[]{
 return Array.isArray(value)&&value.length>=minimum&&value.every((text,i)=>typeof text==='string'&&!!text.trim()&&text===normalizeChineseEvidence(text)&&(i===0||compareKeys(value[i-1],text)<0));
}
/** Validate the sidecar contract before any candidate is considered for placement. */
export function isChineseCandidate(value:unknown,status:unknown):value is ChineseCandidate{
 if(!record(value)||!Number.isSafeInteger(value.sense)||(value.sense as number)<=0||!['normalized_equal','metadata_review','gloss_subset_review','overlap_review','restricted_exact','notes_equal','spelling_review'].includes(value.method as string))return false;
 const keys=['sense','method','sharedGlosses'];
 if(value.method==='restricted_exact')keys.push('restrictions','sourcePairs');
 if(value.method==='notes_equal')keys.push('sharedNotes');
 if(value.method==='spelling_review')keys.push('glossPairs');
 if(!exactKeys(value,keys)||!evidenceTexts(value.sharedGlosses,value.method==='spelling_review'?0:value.method==='overlap_review'?2:1))return false;
 if(value.method==='spelling_review'){
  if(status!=='unmatched'||!isChineseGlossPairs(value.glossPairs))return false;
  const shared=[...new Set(value.glossPairs.filter(pair=>pair.source===pair.target).map(pair=>pair.source))].sort(compareKeys);
  return shared.length===value.sharedGlosses.length&&shared.every((text,i)=>text===(value.sharedGlosses as string[])[i]);
 }
 if(value.method==='notes_equal')return status==='ambiguous'&&evidenceTexts(value.sharedNotes)&&value.sharedNotes.every(note=>!(note.startsWith('&')&&note.endsWith(';')));
 if(value.method!=='restricted_exact')return status==='unmatched';
 if(!['restricted_review','unmatched'].includes(status as string)||!Array.isArray(value.restrictions)||!value.restrictions.length||!Array.isArray(value.sourcePairs)||!value.sourcePairs.length)return false;
 const restrictions=new Set<string>();
 for(const restriction of value.restrictions){
  if(!record(restriction)||!exactKeys(restriction,['type','value'])||!['stagk','stagr'].includes(restriction.type as string)||typeof restriction.value!=='string'||!restriction.value.trim())return false;
  const key=JSON.stringify([restriction.type,restriction.value]);if(restrictions.has(key))return false;restrictions.add(key);
 }
 let prior:{form:string;reading:string}|undefined;
 for(const pair of value.sourcePairs){
  if(!record(pair)||!exactKeys(pair,['form','reading'])||typeof pair.form!=='string'||!pair.form.trim()||typeof pair.reading!=='string'||!pair.reading.trim())return false;
  if(prior&&(compareKeys(prior.form,pair.form)||compareKeys(prior.reading,pair.reading))>=0)return false;
  prior={form:pair.form,reading:pair.reading};
 }
 const scope=value.restrictions as ChineseRestriction[],pairs=value.sourcePairs as {form:string;reading:string}[];
 const forms=scope.filter(r=>r.type==='stagk').map(r=>r.value),readings=scope.filter(r=>r.type==='stagr').map(r=>r.value);
 return pairs.every(pair=>(!forms.length||forms.includes(pair.form))&&(!readings.length||readings.includes(pair.reading)))&&forms.every(form=>pairs.some(p=>p.form===form))&&readings.every(reading=>pairs.some(p=>p.reading===reading));
}
type SearchShard={rows:IndexRow[];sorted:boolean};
/** Check once per cached immutable shard; legacy/unsorted data uses the original scan. */
export function indexSearchRows(rows:IndexRow[]):SearchShard{
 return {rows,sorted:rows.every((r,i)=>i===0||compareKeys(rows[i-1][0],r[0])<=0)};
}
function chooseFrom(rows:IndexRow[],key:string,rk:string,level:string,limit:number,allowed?:ReadonlySet<number>,start=0,sorted=false):Hit[]{
 const result:Hit[]=[],seen=new Set<number>();
 for(const exact of [true,false])for(let i=start;i<rows.length;i++){
  const r=rows[i],matches=r[0].startsWith(key),equal=r[0]===key;
  if(sorted&&(!matches||(exact&&!equal)))break;
  if(seen.has(r[1])||(allowed&&!allowed.has(r[1]))||!matches||equal!==exact||(rk&&r[4]!==rk)||(level&&r[5]!==level))continue;
  seen.add(r[1]);result.push({id:r[1],form:r[2],reading:r[3]});if(result.length>=limit)return result;
 }return result;
}
export function choose(rows:IndexRow[],q:string,reading='',level='',limit=60,allowed?:ReadonlySet<number>):Hit[]{
 return chooseFrom(rows,norm(q),norm(reading),level,limit,allowed);
}
export function chooseIndexed(shard:SearchShard,q:string,reading='',level='',limit=60,allowed?:ReadonlySet<number>):Hit[]{
 const key=norm(q),rk=norm(reading),{rows,sorted}=shard;
 if(!sorted)return chooseFrom(rows,key,rk,level,limit,allowed);
 let lo=0,hi=rows.length;
 while(lo<hi){const mid=lo+Math.floor((hi-lo)/2);if(compareKeys(rows[mid][0],key)<0)lo=mid+1;else hi=mid}
 return chooseFrom(rows,key,rk,level,limit,allowed,lo,true);
}
async function json<T>(url:string,missing=false,signal?:AbortSignal):Promise<T>{
 const timeout=AbortSignal.timeout(30000);
 const r=await fetch(url,{cache:url.includes('manifest')?'no-store':'default',signal:signal?AbortSignal.any([signal,timeout]):timeout});
 if(missing&&r.status===404)return [] as T;
 if(!r.ok)throw new Error('HTTP '+r.status+' · '+url);
 return r.json();
}
export async function manifest():Promise<Manifest>{
 if(navigator.serviceWorker?.controller&&(!navigator.onLine||useSaved())){
  const installed=await selectedManifest().catch(()=>undefined);
  if(installed)return installed;
 }
 if(['localhost','127.0.0.1'].includes(location.hostname)&&!(navigator.onLine===false&&navigator.serviceWorker?.controller)){
  const r=await fetch('/api/manifest',{cache:'no-store'}).catch(()=>null);
  if(r?.ok&&r.headers.get('content-type')?.includes('application/json'))return r.json();
 }
 try{return await openPublicManifest('./data/')}
 catch(error){
  // A transient disconnect between header requests can produce a mixed pair.
  // Retry as one atomic installed snapshot, never as independent fragments.
  const installed=await selectedManifest().catch(()=>undefined);
  if(installed)return installed;
  throw error;
 }
}
let publicDataBase='./data/';
/** Only the dedicated worker supplies an absolute page-relative base. */
export function setPublicDataBase(base:string){publicDataBase=base}
function root(m:Manifest){return publicDataBase+m.version+'/'}
const searchCache=createSearchCache<SearchShard>(8,{maxWeight:100000,weight:s=>s.rows.length});
const detailCache=createSearchCache<Entry[]>(8,{maxWeight:2500,weight:rows=>rows.length});
const referenceCache=createAsyncLru<Map<number,ChineseReference[]>>(2);
function parseReferences(rows:{id:number;references:ChineseReference[]}[],expected:number,bucket?:number){
  const refs=new Map<number,ChineseReference[]>();
  if(!Array.isArray(rows))throw new Error('中文参考释义格式无效');
  for(const row of rows){
   if(!row||!Number.isSafeInteger(row.id)||row.id<=0||refs.has(row.id)||(bucket!==undefined&&row.id%CHINESE_BUCKET_COUNT!==bucket)||!Array.isArray(row.references)||!row.references.length||row.references.some(r=>!r||!Number.isSafeInteger(r.sourceSense)||r.sourceSense<0||!['unmatched','ambiguous','restricted_review'].includes(r.status)||!Array.isArray(r.glosses)||!r.glosses.length||r.glosses.some(g=>typeof g!=='string'||!g.trim())))throw new Error('中文参考释义格式无效');
   const sourceSenses=new Set<number>(),candidateSenses=new Set<number>();
   for(const r of row.references){
    if(sourceSenses.has(r.sourceSense))throw new Error('中文参考释义格式无效');sourceSenses.add(r.sourceSense);
    if(r.reviewStatus!==undefined&&r.reviewStatus!=='ai_revised_unreviewed')throw new Error('中文参考释义审校标记无效');
    const p=r.candidate;
    if(p!==undefined&&!isChineseCandidate(p,r.status))throw new Error('中文候选义项格式无效');
    if(p){if(candidateSenses.has(p.sense))throw new Error('中文候选义项重复');candidateSenses.add(p.sense)}
   }
   refs.set(row.id,row.references);
  }
  if(refs.size!==expected)throw new Error('中文参考释义数量不一致');
  return refs;
}
function chineseReferences(m:Manifest){
 const path='chinese-references.json';
 return referenceCache.get(shardKey(m,path),async()=>parseReferences(await shardJson(m,path),m.chineseReferenceCount!));
}
const supplementCache=createAsyncLru<Map<number,ChineseSupplement[]>>(2);
function parseSupplements(rows:ChineseSupplement[],expected:number,expectedEntries:number,bucket?:number){
  const groups=new Map<number,ChineseSupplement[]>(),keys=new Set<string>();
  if(!Array.isArray(rows))throw new Error('中文补充译文格式无效');
  for(const r of rows){
   if(!r)throw new Error('中文补充译文格式无效');
   const key=r.id+':'+r.sense;
   if(!Number.isSafeInteger(r.id)||r.id<=0||(bucket!==undefined&&r.id%CHINESE_BUCKET_COUNT!==bucket)||!Number.isSafeInteger(r.sense)||r.sense<=0||keys.has(key)||!(/^[a-f0-9]{64}$/).test(r.sourceHash)||r.source!=='JMdict'||!['ai_assisted','human'].includes(r.method)||!['unreviewed','reviewed'].includes(r.reviewStatus)||!Array.isArray(r.glosses)||!r.glosses.length||r.glosses.some(g=>typeof g!=='string'||!g.trim()))throw new Error('中文补充译文格式无效');
   keys.add(key);const list=groups.get(r.id)??[];list.push(r);groups.set(r.id,list);
  }
  if(keys.size!==expected||groups.size!==expectedEntries)throw new Error('中文补充译文数量不一致');
  return groups;
}
function chineseSupplements(m:Manifest){
 const path='chinese-supplements.json';
 return supplementCache.get(shardKey(m,path),async()=>parseSupplements(await shardJson(m,path),m.chineseSupplementCount!,m.chineseSupplementEntryCount!));
}
const CHINESE_BUCKET_COUNT=64;
type ChineseBucket=[number,number,number,number];
const chineseIndexCache=createAsyncLru<ChineseBucket[]>(2);
const referenceBucketCache=createAsyncLru<Map<number,ChineseReference[]>>(16);
const supplementBucketCache=createAsyncLru<Map<number,ChineseSupplement[]>>(16);
function chineseIndex(m:Manifest){
 const path='chinese/index.json';
 return chineseIndexCache.get(shardKey(m,path),async()=>{
  const rows=await shardJson<ChineseBucket[]>(m,path);
  if(m.chineseBucketCount!==CHINESE_BUCKET_COUNT||!Array.isArray(rows)||rows.length!==CHINESE_BUCKET_COUNT||rows.some((r,i)=>!Array.isArray(r)||r.length!==4||r[0]!==i||!r.every(n=>Number.isSafeInteger(n)&&n>=0)||r[1]>m.entries||r[3]>m.entries||r[3]>r[2])||rows.reduce((n,r)=>n+r[1],0)!==m.chineseReferenceCount||rows.reduce((n,r)=>n+r[2],0)!==m.chineseSupplementCount||rows.reduce((n,r)=>n+r[3],0)!==m.chineseSupplementEntryCount)throw new Error('中文附加资料分桶索引无效');
  return rows;
 });
}
async function chineseDetails(m:Manifest,id:number){
 if(m.chineseIndex!==1)return Promise.all([m.chineseReferenceCount?chineseReferences(m):undefined,m.chineseSupplementCount?chineseSupplements(m):undefined]);
 if(!m.chineseReferenceCount&&!m.chineseSupplementCount)return [undefined,undefined] as const;
 const index=await chineseIndex(m),bucket=id%CHINESE_BUCKET_COUNT,[,refs,supplements,entries]=index[bucket];
 const refPath='chinese/references/'+bucket+'.json',suppPath='chinese/supplements/'+bucket+'.json';
 return Promise.all([
  refs?referenceBucketCache.get(shardKey(m,refPath),async()=>parseReferences(await shardJson(m,refPath),refs,bucket)):undefined,
  supplements?supplementBucketCache.get(shardKey(m,suppPath),async()=>parseSupplements(await shardJson(m,suppPath),supplements,entries,bucket)):undefined,
 ]);
}
const browseCache=createSearchCache<KanaRow[]>(5,{maxWeight:260000,weight:rows=>rows.length});
function shardKey(m:Manifest,path:string){return root(m)+path+'|'+(m.integrityHash??'unchecked')}
function shardJson<T>(m:Manifest,path:string,missing=false){
 // Direct, non-UI fixture/legacy callers can supply an unsealed manifest.
 // Every real public website manifest is opened through openPublicManifest.
 return m.integrityHash?readVerifiedShard<T>(publicDataBase,m,path,missing):json<T>(root(m)+path,missing);
}
function searchRows(m:Manifest,path:string){return searchCache.get(shardKey(m,path),async()=>indexSearchRows(await shardJson<IndexRow[]>(m,path,true)))}
function detailRows(m:Manifest,path:string){return detailCache.get(shardKey(m,path),()=>shardJson<Entry[]>(m,path))}
function cachedRows(m:Manifest,path:string){return browseCache.get(shardKey(m,path),()=>shardJson<KanaRow[]>(m,path))}
const memberships=new WeakMap<KanaRow[],ReadonlySet<number>>();
const compactMemberships=createSearchCache<ReadonlySet<number>>(5,{maxWeight:260000,weight:ids=>ids.size});
async function posMembership(m:Manifest,pos:string){
 if(Object.hasOwn(m,'posMembershipIndex')){
  const expected=m.posCounts?.[pos];
  if(m.posMembershipIndex!==1||expected===undefined||!Number.isSafeInteger(expected)||expected<0||expected>m.entries)
   throw new Error('无效的词性成员索引');
  const path='pos-ids/'+pos+'.json';
  return compactMemberships.get(shardKey(m,path),async()=>{
   const deltas=await shardJson<number[]>(m,path);
   if(!Array.isArray(deltas)||deltas.length!==expected)throw new Error('词性成员数量不一致');
   const ids=new Set<number>();
   let id=0;
   for(const delta of deltas){
    if(!Number.isSafeInteger(delta)||delta<=0||!Number.isSafeInteger(id+delta))throw new Error('词性成员编号无效');
    id+=delta;
    ids.add(id);
   }
   return ids;
  });
 }
 const rows=await posRows(m,pos);let ids=memberships.get(rows);
 if(!ids){ids=new Set(rows.map(r=>r[0]));memberships.set(rows,ids)}
 return ids
}
export async function search(m:Manifest,q:string,reading:string,level:string,pos='',signal?:AbortSignal,{span=false,hints=false,meaning=false,preview=false,relatedTo}:SearchOptions={}):Promise<Hit[]>{
 // A sentence selection never reaches the loopback API or reverse search.
 if(span&&(m.mode!=='public'||meaning||reading||pos||q.length>64))return [];
 const term=q.trim()||reading.trim(),key=norm(term);if(!key&&!level&&!pos)return [];
 if(pos&&(!m.posIndex||!POS_OPTIONS.some(x=>x.id===pos)))throw new Error('无效或不可用的词性索引');
 const limit=preview?5:60;
 const english=meaning==='en';
 if(english&&(m.mode!=='public'||m.englishSearch!==1))throw Error('此词库暂不支持英文释义检索');
 if(meaning&&!english&&(m.mode!=='public'||m.chineseSearch!==1))throw Error('当前词库版本尚未提供中文释义检索');
 const canSuggest=hints&&!!q.trim()&&key.length>=2&&key.length<=64&&/^[\p{Script=Han}\p{Script=Hiragana}ー々]+$/u.test(key);
 if(m.mode==='local'){
  const params=new URLSearchParams({q:term,reading,level,pos});
  const hits=await json<Hit[]>('/api/search?'+params,false,signal);
  if(hits.length||!canSuggest)return hits;
  const rows=await json<IndexRow[]>('/api/nearby?'+params,true,signal);
  return suggest(rows,key,norm(reading),level);
 }
 const reverse=async(useEnglish:boolean)=>{
  if(useEnglish?englishBucket(q)===undefined:!hasHan(q))return [];
  if(level&&!['N1','N2','N3','N4','N5'].includes(level))throw Error('无效的词汇等级');
  const [posIds,levelRows,readingRows]=await Promise.all([
   pos?posMembership(m,pos):Promise.resolve(undefined),
   level&&!useEnglish?shardJson<[number,string,string][]>(m,'levels/'+level+'.json',true):Promise.resolve(undefined),
   reading.trim()?searchRows(m,'search/'+((norm(reading).codePointAt(0)??0)%256)+'.json'):Promise.resolve(undefined)
  ]);
  const ids=levelRows?new Set(levelRows.map(r=>r[0])):undefined;
  const readKey=norm(reading),readIds=readingRows?new Set(readingRows.rows.filter(r=>r[0]===readKey&&r[4]===readKey).map(r=>r[1])):undefined;
  const accept=(id:number)=>(!posIds||posIds.has(id))&&(!ids||ids.has(id))&&(!readIds||readIds.has(id));
  const read=<T>(path:string)=>shardJson<T>(m,path),cacheKey=(path:string)=>shardKey(m,path);
  return useEnglish?searchEnglish(m,q,reading,level,accept,read,cacheKey,limit,relatedTo,signal):
   searchChinese(m,q,reading,level,accept,read,cacheKey,signal,limit);
 };
 if(meaning)return reverse(english);
 // Pure English text can also be a Japanese spelling (e.g. an acronym).
 // Preserve direct dictionary matches before trying definitions.
 if(!key){
  if(m.posIndex)return (await browse(m,'all',level,1,pos)).items;
  const rows=await shardJson<[number,string,string][]>(m,'levels/'+level+'.json',true);
  return rows.slice(0,60).map(r=>({id:r[0],form:r[1],reading:r[2]}));
 }
 const [rows,allowed]=await Promise.all([searchRows(m,'search/'+((key.codePointAt(0)??0)%256)+'.json'),pos?posMembership(m,pos):Promise.resolve(undefined)]);
 const hits=span?[]:chooseIndexed(rows,term,reading,level,60,allowed);
 if(hits.length){
  if(preview&&m.englishSearch===1&&hits.length>1){
   const ranks=await loadRanks(path=>shardJson(m,path),path=>shardKey(m,path));
   const exact=(h:Hit)=>Number(norm(h.form)===key||norm(h.reading)===key);
   hits.sort((a,b)=>exact(b)-exact(a)||compareRank(ranks,a.id,b.id));
  }
  return hits.slice(0,limit);
 }
 // A Japanese conjugation should not need Chinese shards. For Han-only
 // queries prefer a matching Chinese definition to a guessed spelling.
 let guesses:Hit[]=[];
 if(canSuggest||span){
  // Kana-only irregular verbs can change their initial (きました → くる).
  // Fetch only the extra buckets required by those specific candidates.
  const first=key.codePointAt(0)!%256;
  const others=new Set([...possibleForms(key)].map(form=>form.codePointAt(0)!%256).filter(n=>n!==first));
  const extra=await Promise.all([...others].map(n=>searchRows(m,'search/'+n+'.json')));
  const pool=extra.length?rows.rows.concat(...extra.map(shard=>shard.rows)):rows.rows;
  if(span){
   const matches=spanMatches(pool,key,level);
   if(matches.length||!canSuggest||!/^[ぁ-ゖー]{3,32}$/u.test(key))return matches;
  }
  guesses=suggest(pool,key,norm(reading),level,allowed);
  const alternate=voicingVariant(key);
  if(alternate&&!guesses.some(g=>g.suggestion==='base')&&!rows.rows.some(r=>r[0]===key)){
   signal?.throwIfAborted();
   const other=await searchRows(m,'search/'+(alternate.codePointAt(0)!%256)+'.json');
   const exact=chooseIndexed(other,alternate,reading,level,8,allowed).filter(h=>norm(h.form)===alternate||norm(h.reading)===alternate);
   const ids=new Set(exact.map(h=>h.id));
   guesses=[...exact.map(h=>({...h,suggestion:'spelling' as const,voicing:true as const})),...guesses.filter(g=>!ids.has(g.id))].slice(0,8);
  }
  if(span)return guesses;
 }
 if(guesses.length&&/[\p{Script=Hiragana}\p{Script=Katakana}]/u.test(q))return guesses.slice(0,limit);
 const byEnglish=m.englishSearch===1&&!hasHan(q)&&englishBucket(q)!==undefined;
 if(byEnglish||m.chineseSearch===1&&hasHan(q)){
  const matches=await reverse(byEnglish);
  if(matches.length)return matches;
 }
 return guesses.slice(0,limit);
}
// Keep every field in signature() and studyMeaning(). Project after verification
// so dictionary cache entries stay complete and never cross the worker by mistake.
function studyFields(entry:Entry):Entry{
 const {id,forms,readings,pairs,senses,translations,chineseReferences,chineseSupplements,japaneseDefinitions,japaneseStatus}=entry;
 return {id,forms,readings,pairs,senses,translations,chineseReferences,chineseSupplements,japaneseDefinitions,japaneseStatus};
}
export type DetailView='dictionary'|'study'|'practice'|'lesson'|'examples'|'dictation';
export async function detail(m:Manifest,id:number,signal?:AbortSignal,view:DetailView='dictionary'):Promise<Entry>{
 if(!Number.isSafeInteger(id)||id<=0)throw new Error('无效的词条编号');
 if(m.mode==='local'){
  const entry=await json<Entry>('/api/entry/'+id+(view==='study'?'?view=study':''),false,signal);
  if(view==='study')return studyFields(entry);
  if(view==='dictionary'||view==='examples')Object.assign(entry,await attachExpressions(m,entry,'',async()=>[]));
  if(entry.japaneseLearningStatus==='error'||entry.japaneseLearningStatus==='unsupported')return {...entry,japaneseLearningNotes:[]};
  return entry.japaneseLearningNotes!==undefined?attachJapaneseLearning(entry,entry.japaneseLearningNotes):entry;
 }
 const failure=(error:unknown)=>error instanceof Error?error:new Error(String(error));
 const core=detailRows(m,'entries/'+(id%1024)+'.json');
 // A level quiz needs the exact pairs, senses and aligned source examples.
 // Avoid fetching pitch, learning and reference layers for every candidate.
 if(view==='practice'||view==='dictation'){
  const entry=(await core).find(row=>row.id===id);
  if(!entry)throw Error('当前词典快照没有此词条');
  if(view==='dictation'&&hasPitchMetadata(m)){
   const accent=await loadPitchAccent(m,id,path=>shardJson(m,path),root(m)).catch(failure);
   return attachPitchAccent(entry,accent);
  }
  return entry;
 }
 // Contextual display is a separate, optional projection. Both parent
 // definitions and translations are authenticated before reaching the UI.
 if(view==='examples'){
  const entry=(await core).find(row=>row.id===id);
  if(!entry||m.offlineLevel&&!entry.levels?.some(l=>l.level===m.offlineLevel))throw Error('当前词典快照没有此词条');
  if(!hasJapaneseMetadata(m))return {...entry,japaneseStatus:'unsupported'};
  const [definitions,notes]=await Promise.all([
   loadJapaneseDetails(m,id,path=>shardJson(m,path),root(m)),
   loadJapaneseLearning(m,id,path=>shardJson(m,path),root(m))
  ]);
  const verified=await attachJapanese(entry,definitions);
  const data=notes===undefined?verified:await attachJapaneseLearning(verified,notes);
  return attachExpressions(m,data,root(m),path=>shardJson(m,path));
 }
 const learningRows=view==='study'?undefined:loadJapaneseLearning(m,id,path=>shardJson(m,path),root(m)).catch(failure);
 const pitch=view==='study'||view==='lesson'?undefined:core.then(rows=>{const e=rows.find(r=>r.id===id);return e&&pitchInScope(e)?loadPitchAccent(m,id,path=>shardJson(m,path),root(m)):undefined}).catch(failure);
 const [rows,[refs,supplements],japanese,learning,accent]=await Promise.all([core,chineseDetails(m,id),loadJapaneseDetails(m,id,path=>shardJson(m,path),root(m)).catch(failure),learningRows,pitch]);
 const x=rows.find(r=>r.id===id);
 if(!x)throw new Error('当前词典快照没有此词条');
 const found=refs?.get(id),supplement=supplements?.get(id);
 const merged=found?.length||supplement?.length?{...x,...(found?.length?{chineseReferences:found}:{}),...(supplement?.length?{chineseSupplements:supplement}:{})}:x;
 const enriched=hasJapaneseMetadata(m)?await attachJapanese(merged,japanese):merged;
 if(view==='study')return studyFields(enriched);
 const withLearning=hasJapaneseLearningMetadata(m)?await attachJapaneseLearning(enriched,learning):enriched;
 if(view==='lesson')return withLearning;
 const complete=hasPitchMetadata(m)?await attachPitchAccent(withLearning,accent):withLearning;
 return attachExpressions(m,complete,root(m),path=>shardJson(m,path));
}
export async function ranked(signal?:AbortSignal):Promise<Hit[]>{return json<Hit[]>('/api/ranked',false,signal)}

export const KANA_ROWS=[['あ','い','う','え','お'],['か','き','く','け','こ'],['さ','し','す','せ','そ'],['た','ち','つ','て','と'],['な','に','ぬ','ね','の'],['は','ひ','ふ','へ','ほ'],['ま','み','む','め','も'],['や','','ゆ','','よ'],['ら','り','る','れ','ろ'],['わ','','','','を'],['ん','other']];
export type KanaRow=[number,string,string,string];
export type BrowsePage={items:Hit[];total:number;page:number;pageSize:number};
function filterKana(rows:KanaRow[],level:string,allowed?:ReadonlySet<number>){
 return level||allowed?rows.filter(r=>(!level||r[3]===level)&&(!allowed||allowed.has(r[0]))):rows;
}
export function kanaPage(rows:KanaRow[],level:string,page:number,allowed?:ReadonlySet<number>):BrowsePage{
 return pageRows(filterKana(rows,level,allowed),page);
}
function pageRows(filtered:KanaRow[],page:number):BrowsePage{
 const pageSize=60;const p=Math.max(1,Math.min(Math.max(1,Math.ceil(filtered.length/pageSize)),Number.isFinite(page)?Math.floor(page):1));
 return {items:filtered.slice((p-1)*pageSize,p*pageSize).map(r=>({id:r[0],form:r[1],reading:r[2]})),total:filtered.length,page:p,pageSize};
}
// One active filter per immutable cached shard, collected with its LRU entry.
const filteredBrowse=new WeakMap<KanaRow[],{level:string;allowed?:ReadonlySet<number>;rows:KanaRow[]}>();
function cachedKanaPage(rows:KanaRow[],level:string,page:number,allowed?:ReadonlySet<number>):BrowsePage{
 if(!level&&!allowed)return pageRows(rows,page);
 let cached=filteredBrowse.get(rows);
 if(!cached||cached.level!==level||cached.allowed!==allowed){
  cached={level,allowed,rows:filterKana(rows,level,allowed)};
  filteredBrowse.set(rows,cached);
 }
 return pageRows(cached.rows,page);
}
export const POS_OPTIONS=[
 {id:'',label:'全部词性'},{id:'noun',label:'名词'},{id:'verb',label:'动词'},
 {id:'adj-i',label:'イ形容词'},{id:'adj-na',label:'ナ形容词'},{id:'adj-no',label:'ノ形容词'},
 {id:'adj-pn',label:'连体词'},{id:'adj-other',label:'其他形容词'},{id:'adverb',label:'副词'},
 {id:'pronoun',label:'代词'},{id:'conjunction',label:'接续词'},{id:'expression',label:'惯用表达'},
 {id:'particle',label:'助词'},{id:'auxiliary',label:'助动词等'},{id:'interjection',label:'感叹词'},
 {id:'prefix-suffix',label:'接头・接尾辞'},{id:'number-counter',label:'数词・量词'},{id:'other',label:'其他／未分类'}
] as const;
export function posLabel(pos:string){return POS_OPTIONS.find(x=>x.id===pos)?.label??pos}
function posRows(m:Manifest,pos:string){return cachedRows(m,'pos/'+(pos||'all')+'.json')}
export async function browse(m:Manifest,group:string,level:string,page=1,pos='',signal?:AbortSignal):Promise<BrowsePage>{
 if(!group||(group!=='all'&&!KANA_ROWS.flat().includes(group)))throw new Error('无效的五十音分类');
 if(!m.kanaIndex)throw new Error('当前词典版本没有五十音索引，请更新数据');
 if((group==='all'||pos)&&!m.posIndex)throw new Error('当前数据尚无词性索引');
 if(pos&&!POS_OPTIONS.some(x=>x.id===pos))throw new Error('无效的词性');
 if(m.mode==='local')return json<BrowsePage>('/api/kana?'+new URLSearchParams({group,level,page:String(page),pos}),false,signal);
 if(m.browseIndex===1){
  const scope=group==='all'||group==='other'?group:String(group.codePointAt(0));
  return pagedBrowse(m,scope,level,page,pos||'all',POS_OPTIONS.map(option=>option.id||'all'),{load:path=>shardJson(m,path),key:path=>shardKey(m,path)});
 }
 if(group==='all')return cachedKanaPage(await posRows(m,pos),level,page);
 const name=group==='other'?'other':String(group.codePointAt(0));
 const [rows,allowed]=await Promise.all([cachedRows(m,'kana/'+name+'.json'),pos?posMembership(m,pos):Promise.resolve(undefined)]);
 return cachedKanaPage(rows,level,page,allowed);
}

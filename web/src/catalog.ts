import {createAsyncLru} from './cache.ts';
import {openPublicManifest,readVerifiedShard} from './public-integrity.ts';
export type Manifest={mode:'local'|'public';kanaIndex?:boolean;kanaCounts?:Record<string,number>;posIndex?:boolean;posCounts?:Record<string,number>;snapshot:string;created:string;version?:string;integrityHash?:string;entries:number;levelCount?:number;chineseCount?:number;chineseReferenceCount?:number;chineseReferenceOnlyCount?:number;chineseCandidateCount?:number;chineseSupplementCount?:number;chineseSupplementEntryCount?:number;chineseRevisionCount?:number;chineseRevisionEntryCount?:number;exampleCount?:number;sources:string[];credits:Record<string,string>;license:string;modifications?:string};
export type Hit={id:number;form:string;reading:string;tier?:string;score?:number};
export type IndexRow=[string,number,string,string,string,string];
export type Sense={id:number;glosses:{lang:string;text:string;kind:string|null}[];pos:string[];restrictions:{type:string;value:string}[];notes:string[]};
export type ChineseReference={sourceSense:number;status:'unmatched'|'ambiguous'|'restricted_review';glosses:string[];candidate?:{sense:number;method:'normalized_equal'|'overlap_review';sharedGlosses:string[]}};
export type ChineseSupplement={id:number;sense:number;sourceHash:string;glosses:string[];source:'JMdict';method:'ai_assisted'|'human';reviewStatus:'unreviewed'|'reviewed'};
export type ChineseRevision={id:number;sense:number;sourceId:string;sourceSense:number;sourceHash:string;originalGlosses:string[];glosses:string[];source:'Tomoshi';method:'ai_assisted'|'human';reviewStatus:'unreviewed'|'reviewed';reason:string;evidence:string[]};
export type Entry={chineseRevisions?:ChineseRevision[];chineseSupplements?:ChineseSupplement[];chineseReferences?:ChineseReference[];id:number;forms:string[];readings:string[];pairs?:{form:string;reading:string}[];senses:Sense[];levels?:{source:string;level:string}[];translations?:{source_id?:string;source_sense?:number;master_sense:number;glosses:{text:string}[];review_status:string}[];examples?:{sense:number;source_type:string;source_id:string;ja:string;en:string;target:string}[];notes?:{id:number;source_table:string;source_key:string;locale:string;data:unknown;review_status:string}[];frequencies?:Record<string,{lemma:string;reading:string;pos:string;rank:number;frequency:number;pmw:number}[]>;priority?:{tier:string;score:number;features:unknown};examEvidence?:{word_id:string;lemma:string;session:string;role:string;evidence_class:string;review_status:string;candidates:number}[]};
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
 if(['localhost','127.0.0.1'].includes(location.hostname)){
  const r=await fetch('/api/manifest',{cache:'no-store'}).catch(()=>null);
  if(r?.ok&&r.headers.get('content-type')?.includes('application/json'))return r.json();
 }return openPublicManifest('./data/');
}
let publicDataBase='./data/';
/** Only the dedicated worker supplies an absolute page-relative base. */
export function setPublicDataBase(base:string){publicDataBase=base}
function root(m:Manifest){return publicDataBase+m.version+'/'}
const searchCache=createAsyncLru<SearchShard>(8,{maxWeight:100000,weight:s=>s.rows.length});
const detailCache=createAsyncLru<Entry[]>(8,{maxWeight:2500,weight:rows=>rows.length});
const referenceCache=createAsyncLru<Map<number,ChineseReference[]>>(2);
async function chineseReferences(m:Manifest){
 const path='chinese-references.json';
 return referenceCache.get(shardKey(m,path),async()=>{
  const rows=await shardJson<{id:number;references:ChineseReference[]}[]>(m,path);
  const refs=new Map<number,ChineseReference[]>();
  for(const row of rows){
   if(!Number.isSafeInteger(row.id)||row.id<=0||refs.has(row.id)||!Array.isArray(row.references)||!row.references.length||row.references.some(r=>!Number.isSafeInteger(r.sourceSense)||r.sourceSense<0||!['unmatched','ambiguous','restricted_review'].includes(r.status)||!Array.isArray(r.glosses)||!r.glosses.length||r.glosses.some(g=>typeof g!=='string'||!g.trim())))throw new Error('中文参考释义格式无效');
   for(const r of row.references){
    const p=r.candidate;
    if(p!==undefined&&(r.status!=='unmatched'||!p||!Number.isSafeInteger(p.sense)||p.sense<=0||!['normalized_equal','overlap_review'].includes(p.method)||!Array.isArray(p.sharedGlosses)||p.sharedGlosses.length<(p.method==='overlap_review'?2:1)||p.sharedGlosses.some(g=>typeof g!=='string'||!g.trim())))throw new Error('中文候选义项格式无效');
   }
   refs.set(row.id,row.references);
  }
  if(refs.size!==m.chineseReferenceCount)throw new Error('中文参考释义数量不一致');
  return refs;
 });
}
const supplementCache=createAsyncLru<Map<number,ChineseSupplement[]>>(2);
function chineseSupplements(m:Manifest){
 const path='chinese-supplements.json';
 return supplementCache.get(shardKey(m,path),async()=>{
  const rows=await shardJson<ChineseSupplement[]>(m,path),groups=new Map<number,ChineseSupplement[]>(),keys=new Set<string>();
  for(const r of rows){
   const key=r.id+':'+r.sense;
   if(!Number.isSafeInteger(r.id)||r.id<=0||!Number.isSafeInteger(r.sense)||r.sense<=0||keys.has(key)||!(/^[a-f0-9]{64}$/).test(r.sourceHash)||r.source!=='JMdict'||!['ai_assisted','human'].includes(r.method)||!['unreviewed','reviewed'].includes(r.reviewStatus)||!Array.isArray(r.glosses)||!r.glosses.length||r.glosses.some(g=>typeof g!=='string'||!g.trim()))throw new Error('中文补充译文格式无效');
   keys.add(key);const list=groups.get(r.id)??[];list.push(r);groups.set(r.id,list);
  }
  if(keys.size!==m.chineseSupplementCount||groups.size!==m.chineseSupplementEntryCount)throw new Error('中文补充译文数量不一致');
  return groups;
 });
}
const revisionCache=createAsyncLru<Map<number,ChineseRevision[]>>(2);
function chineseRevisions(m:Manifest){
 const path='chinese-revisions.json';
 return revisionCache.get(shardKey(m,path),async()=>{
  const rows=await shardJson<ChineseRevision[]>(m,path),groups=new Map<number,ChineseRevision[]>(),keys=new Set<string>();
  const texts=(value:unknown):value is string[]=>Array.isArray(value)&&value.length>0&&value.every(g=>typeof g==='string'&&g.trim().length>0);
  const evidence=(value:unknown)=>texts(value)&&new Set(value).size===value.length&&value.every(url=>{
   try{const parsed=new URL(url);return !/\s/.test(url)&&['http:','https:'].includes(parsed.protocol)&&!!parsed.hostname&&!parsed.username&&!parsed.password}catch{return false}
  });
  if(!Array.isArray(rows))throw new Error('中文修订译文格式无效');
  for(const r of rows){
   if(!r||typeof r!=='object')throw new Error('中文修订译文格式无效');
   const key=r.id+':'+r.sense+':'+r.sourceSense;
   if(!Number.isSafeInteger(r.id)||r.id<=0||!Number.isSafeInteger(r.sense)||r.sense<=0||r.sourceId!==String(r.id)||!Number.isSafeInteger(r.sourceSense)||r.sourceSense<0||keys.has(key)||!(/^[a-f0-9]{64}$/).test(r.sourceHash)||r.source!=='Tomoshi'||r.method!=='ai_assisted'||r.reviewStatus!=='unreviewed'||!texts(r.originalGlosses)||!texts(r.glosses)||new Set(r.glosses).size!==r.glosses.length||typeof r.reason!=='string'||!r.reason.trim()||!evidence(r.evidence))throw new Error('中文修订译文格式无效');
   keys.add(key);const list=groups.get(r.id)??[];list.push(r);groups.set(r.id,list);
  }
  if(keys.size!==m.chineseRevisionCount||groups.size!==m.chineseRevisionEntryCount)throw new Error('中文修订译文数量不一致');
  return groups;
 });
}
const browseCache=createAsyncLru<KanaRow[]>(5,{maxWeight:260000,weight:rows=>rows.length});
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
async function posMembership(m:Manifest,pos:string){
 const rows=await posRows(m,pos);let ids=memberships.get(rows);
 if(!ids){ids=new Set(rows.map(r=>r[0]));memberships.set(rows,ids)}
 return ids
}
export async function search(m:Manifest,q:string,reading:string,level:string,pos='',signal?:AbortSignal):Promise<Hit[]>{
 const term=q.trim()||reading.trim(),key=norm(term);if(!key&&!level&&!pos)return [];
 if(pos&&(!m.posIndex||!POS_OPTIONS.some(x=>x.id===pos)))throw new Error('无效或不可用的词性索引');
 if(m.mode==='local')return json<Hit[]>('/api/search?'+new URLSearchParams({q:term,reading,level,pos}),false,signal);
 if(!key){
  if(m.posIndex)return (await browse(m,'all',level,1,pos)).items;
  const rows=await shardJson<[number,string,string][]>(m,'levels/'+level+'.json',true);
  return rows.slice(0,60).map(r=>({id:r[0],form:r[1],reading:r[2]}));
 }
 const [rows,allowed]=await Promise.all([searchRows(m,'search/'+((key.codePointAt(0)??0)%256)+'.json'),pos?posMembership(m,pos):Promise.resolve(undefined)]);
 return chooseIndexed(rows,term,reading,level,60,allowed);
}
export async function detail(m:Manifest,id:number,signal?:AbortSignal):Promise<Entry>{
 if(m.mode==='local')return json<Entry>('/api/entry/'+id,false,signal);
 const [rows,refs,supplements,revisions]=await Promise.all([detailRows(m,'entries/'+(id%1024)+'.json'),m.chineseReferenceCount?chineseReferences(m):Promise.resolve(undefined),m.chineseSupplementCount?chineseSupplements(m):Promise.resolve(undefined),m.chineseRevisionCount?chineseRevisions(m):Promise.resolve(undefined)]);
 const x=rows.find(r=>r.id===id);
 if(!x)throw new Error('当前词典快照没有此词条');
 const found=refs?.get(id),supplement=supplements?.get(id),revision=revisions?.get(id);
 if(found?.length||supplement?.length||revision?.length)return {...x,...(found?.length?{chineseReferences:found}:{}),...(supplement?.length?{chineseSupplements:supplement}:{}),...(revision?.length?{chineseRevisions:revision}:{})};
 return x;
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
 if(group==='all')return cachedKanaPage(await posRows(m,pos),level,page);
 const name=group==='other'?'other':String(group.codePointAt(0));
 const [rows,allowed]=await Promise.all([cachedRows(m,'kana/'+name+'.json'),pos?posMembership(m,pos):Promise.resolve(undefined)]);
 return cachedKanaPage(rows,level,page,allowed);
}

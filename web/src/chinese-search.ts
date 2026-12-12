/** Reverse Chinese definition lookup over integrity-verified, lazy shards. */
import {createAsyncLru,createSearchCache} from './cache.ts';
import {chineseQueries} from './chinese-query.ts';
import {compareRank,loadRanks} from './search-rank.ts';
import type {Manifest,Hit} from './catalog.ts';
type Posting=[number,number,number];
type Term=[string,Posting[]];
type Meta=[number,string,[string,string][],[number,number,number[]][]];
type Read=<T>(path:string)=>Promise<T>;
const TERM_BUCKETS=128,ENTRY_BUCKETS=256;
function han(c:string){const n=c.codePointAt(0)??0;return n>=0x3400&&n<=0x4dbf||n>=0x4e00&&n<=0x9fff||n>=0xf900&&n<=0xfaff||n>=0x20000&&n<=0x2ffff||n>=0x30000&&n<=0x323af}
function normalized(value:string){return value.normalize('NFKC').trim()}
export function hasHan(value:string){return [...normalized(value)].some(han)}
const kana=(s:string)=>normalized(s).replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96));
const terms=createSearchCache<Term[]>(2,{maxWeight:160000,weight:rows=>rows.reduce((n,r)=>n+1+r[1].length,0)});
const metadata=createSearchCache<Map<number,Meta>>(24,{maxWeight:30000,weight:rows=>rows.size});
const positive=(v:unknown):v is number=>Number.isSafeInteger(v)&&Number(v)>0;
const natural=(v:unknown):v is number=>Number.isSafeInteger(v)&&Number(v)>=0;
const revisions=createAsyncLru<Set<string>>(2);
const revisionKey=(id:number,sense:number,text:string)=>id+'/'+sense+'/'+text;
function loadRevisions(read:Read,key:(p:string)=>string){
 const path='zh-search/revisions.json';
 return revisions.get(key(path),async()=>{
  const rows=await read<[number,number,string][]>(path),result=new Set<string>();
  if(!Array.isArray(rows)||!rows.length)throw Error('中文修订索引无效');
  for(const row of rows){
   if(!Array.isArray(row)||row.length!==3||!positive(row[0])||!natural(row[1])||
      typeof row[2]!=='string'||!row[2]||row[2]!==normalized(row[2]))throw Error('中文修订记录无效');
   result.add(revisionKey(row[0],row[1],row[2]));
  }
  if(result.size!==rows.length)throw Error('中文修订记录重复');
  return result;
 });
}
function parseTerms(rows:Term[],bucket:number){
 if(!Array.isArray(rows))throw Error('中文释义索引格式无效');
 for(const row of rows){
  if(!Array.isArray(row)||row.length!==2||typeof row[0]!=='string'||!row[0]||row[0]!==normalized(row[0])||![...row[0]].some(c=>han(c)&&(c.codePointAt(0)??0)%TERM_BUCKETS===bucket)||!Array.isArray(row[1])||!row[1].length)throw Error('中文释义分片无效');
  for(const p of row[1])if(!Array.isArray(p)||p.length!==3||!positive(p[0])||!natural(p[1])||!natural(p[2])||p[2]>4||(p[2]===4)!==(p[1]===0))throw Error('中文释义索引记录无效');
 }
 return rows;
}
function parseMeta(rows:Meta[],bucket:number){
 if(!Array.isArray(rows))throw Error('中文检索词条格式无效');
 const map=new Map<number,Meta>();
 for(const row of rows){
  if(!Array.isArray(row)||row.length!==4||!positive(row[0])||row[0]%ENTRY_BUCKETS!==bucket||map.has(row[0])||!['','N1','N2','N3','N4','N5'].includes(row[1])||!Array.isArray(row[2])||!row[2].length||!Array.isArray(row[3])||!row[3].length)throw Error('中文检索词条无效');
  for(const pair of row[2])if(!Array.isArray(pair)||pair.length!==2||pair.some((s:unknown)=>typeof s!=='string'||!s))throw Error('中文检索表记读音无效');
  for(const scope of row[3])if(!Array.isArray(scope)||scope.length!==3||!natural(scope[0])||!natural(scope[1])||scope[1]>4||!Array.isArray(scope[2])||!scope[2].length||scope[2].some((i:unknown)=>!natural(i)||i>=row[2].length))throw Error('中文检索义项范围无效');
  map.set(row[0],row);
 }
 return map;
}
let segmenter:Intl.Segmenter|undefined;
// A two-character query can straddle unrelated words, e.g. 立即 | 使用.
// Keep longer substring searches and exact / prefix matching independent of ICU.
function wholeWord(text:string,q:string){
 if(typeof Intl.Segmenter!=='function')return false;
 segmenter??=new Intl.Segmenter('zh',{granularity:'word'});
 const words=segmenter.segment(text);
 for(let i=text.indexOf(q);i>=0;i=text.indexOf(q,i+1)){
  const last=words.containing(i+q.length-1);
  if(words.containing(i)?.index===i&&last&&last.index+last.segment.length===i+q.length)return true;
 }
 return false;
}
export function meaningRank(text:string,q:string){
 if(!text.includes(q))return -1;
 const parts=text.split(/[;、,，；。]/u).map(s=>s.trim());
 if(parts.some(s=>s===q||s.startsWith(q+'(')))return 0;
 if(parts.some(s=>s.startsWith(q)))return 1;
 if([...q].length===2&&[...q].every(han)&&!wholeWord(text,q))return -1;
 return 2;
}
export const meaningSourceLabels=['JMdict 中文释义','源译文','补充译文','AI辅助学习说明 · 未人工审校','未对齐参考译文'] as const;
export async function searchChinese(m:Manifest,query:string,reading:string,level:string,allowed:(id:number)=>boolean,read:Read,key:(p:string)=>string,signal?:AbortSignal,limit=60):Promise<Hit[]>{
 const q=normalized(query),first=[...q].find(han);
 if(!first||q.length>100)return [];
 if(m.chineseSearch!==1||m.chineseSearchTermBuckets!==TERM_BUCKETS||m.chineseSearchEntryBuckets!==ENTRY_BUCKETS)throw Error('中文检索能力标记无效');
 // An unavailable optional converter must not break literal Chinese search.
 const queries=await chineseQueries(q).catch(()=>[q]);
 const buckets=[...new Set(queries.map(v=>[...v].find(han)!.codePointAt(0)!%TERM_BUCKETS))];
 const [shards,ranks,revised]=await Promise.all([Promise.all(buckets.map(bucket=>{
  const path='zh-search/terms/'+bucket+'.json';
  return terms.get(key(path),async()=>parseTerms(await read<Term[]>(path),bucket));
 })),m.englishSearch===1?loadRanks(read,key):undefined,m.chineseSearchRevisions===1?loadRevisions(read,key):undefined]);
 signal?.throwIfAborted();
 const candidates:{text:string;rank:number;posting:Posting;match:string}[]=[];
 const visited=new Set<string>();
 for(const index of shards)for(const [text,postings] of index){
  let rank=-1,match='';
  for(const candidate of queries){
   const score=meaningRank(text,candidate);
   if(score>=0&&(rank<0||score<rank)){rank=score;match=candidate}
  }
  if(rank<0||visited.has(text))continue;
  visited.add(text);
  for(const posting of postings)if(allowed(posting[0]))candidates.push({text,rank,posting,match});
 }
 // Source-bound results precede unconfirmed references at the same
 // match quality. Shorter matches and entry IDs provide deterministic ties.
 candidates.sort((a,b)=>a.rank-b.rank||a.posting[2]-b.posting[2]||
  Number(b.text.startsWith(b.match))-Number(a.text.startsWith(a.match))||
  compareRank(ranks,a.posting[0],b.posting[0],a.posting[1],b.posting[1])||a.text.length-b.text.length||a.posting[0]-b.posting[0]||a.posting[1]-b.posting[1]||(a.text<b.text?-1:a.text>b.text?1:0));
 const result:Hit[]=[],seen=new Set<number>(),readKey=kana(reading);
 const batchSize=Math.min(16,limit);
 for(let start=0;start<candidates.length&&result.length<limit;start+=batchSize){
  signal?.throwIfAborted();
  const batch=candidates.slice(start,start+batchSize).filter(x=>!seen.has(x.posting[0]));
  const unique=[...new Set(batch.map(x=>x.posting[0]%ENTRY_BUCKETS))];
  const maps=new Map(await Promise.all(unique.map(async n=>{
   const p='zh-search/entries/'+n+'.json';
   return [n,await metadata.get(key(p),async()=>parseMeta(await read<Meta[]>(p),n))] as const;
  })));
  for(const {text,match,posting:[id,sense,source]} of batch){
   if(seen.has(id))continue;
   const row=maps.get(id%ENTRY_BUCKETS)?.get(id);
   if(!row)throw Error('中文检索索引缺少词条');
   if(level&&row[1]!==level)continue;
   const scope=row[3].find(s=>s[0]===sense&&s[1]===source);
   if(!scope)throw Error('中文检索索引缺少义项范围');
   const pair=scope[2].map(i=>row[2][i]).find(p=>!readKey||kana(p[1])===readKey);
   if(!pair)continue;
   const meaningRevised=(source===1||source===4)&&revised?.has(revisionKey(id,sense,text));
   seen.add(id);result.push({id,form:pair[0],reading:pair[1],matchedMeaning:text,meaningSource:source,meaningSense:sense,meaningRevised,meaningLanguage:'zh',matchedQuery:match,level:row[1]});
   if(result.length===limit)break;
  }
 }
 return result;
}

import {createSearchCache} from './cache.ts';
import type {Hit,Manifest} from './catalog.ts';
import {compareRank,loadRanks} from './search-rank.ts';
import type {Reader} from './search-rank.ts';

type Term=[number,number,number,string];
type Pair=[string,string];
type Scope=[number,Pair[]];
type Group=[number,Scope[]];
const terms=createSearchCache<Term[]>(4,{maxWeight:140000,weight:rows=>rows.length});
const pairs=createSearchCache<Map<number,Scope[]>>(32,{maxWeight:44000,weight:m=>m.size});
const normalize=(text:string)=>text.normalize('NFKC').toLowerCase().trim().replace(/\s+/g,' ');
const kana=(text:string)=>text.normalize('NFKC').trim().replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96));
const id=(n:unknown)=>Number.isSafeInteger(n)&&Number(n)>0;
const words=(text:string)=>text.match(/[a-z0-9]{2,}/g)??[];
const bucket=(token:string)=>(token.charCodeAt(0)*37+token.charCodeAt(1))%251;

// Read one prefix shard even for a multi-word search. A longer word avoids
// downloading the very common "to" bucket for infinitives.
export function englishBucket(text:string){
 const [token]=words(normalize(text)).sort((a,b)=>b.length-a.length);
 return token?bucket(token):undefined;
}
export function englishRank(text:string,query:string){
 const value=normalize(text),q=normalize(query);
 if(!q)return -1;
 if(!value.includes(q))return -1;
 const head=value.split(' (',1)[0];
 if(value===q||value==='to '+q||head===q||head==='to '+q)return 0;
 let best=-1;
 for(let i=value.indexOf(q);i>=0;i=value.indexOf(q,i+1)){
  if(i&&/[a-z0-9]/.test(value[i-1]))continue;
  const full=!/[a-z0-9]/.test(value[i+q.length]??'');
  const rank=(full?1:3)+(i===0||value.slice(0,i)==='to '?0:1);
  best=best<0?rank:Math.min(best,rank);
 }
 return best;
}
function parseTerms(rows:Term[],part:number){
 for(const row of rows){
  if(!Array.isArray(row)||row.length!==4||!id(row[0])||!id(row[1])||!Number.isSafeInteger(row[2])||row[2]<0||typeof row[3]!=='string'||
     !words(normalize(row[3])).some(w=>bucket(w)===part))throw Error('Invalid English search postings');
 }
 return rows;
}
function parseGroups(rows:Group[],part:number){
 const map=new Map<number,Scope[]>();
 for(const row of rows){
  if(!Array.isArray(row)||row.length!==2||!id(row[0])||row[0]%193!==part||map.has(row[0])||
     !Array.isArray(row[1])||!row[1].length)throw Error('Invalid English entry bucket');
  const seen=new Set<number>();
  for(const scope of row[1]){
   if(!Array.isArray(scope)||scope.length!==2||!id(scope[0])||seen.has(scope[0])||
      !Array.isArray(scope[1])||!scope[1].length||scope[1].some(pair=>!Array.isArray(pair)||pair.length!==2||
        pair.some((s:unknown)=>typeof s!=='string'||!s.trim())))throw Error('Invalid English sense scope');
   seen.add(scope[0]);
  }
  map.set(row[0],row[1]);
 }
 return map;
}
export async function searchEnglish(m:Manifest,q:string,reading:string,level:string,allowed:(id:number)=>boolean,
 read:Reader,key:(p:string)=>string,limit:number,relatedTo?:number,signal?:AbortSignal){
 if(m.englishSearch!==1||m.englishTermBuckets!==251||m.englishPairBuckets!==193)throw Error('English index unavailable');
 const part=englishBucket(q);
 if(part===undefined||q.length>100)return [];
 const path='en-search/terms/'+part+'.json';
 const [rows,ranks]=await Promise.all([terms.get(key(path),async()=>parseTerms(await read<Term[]>(path),part)),loadRanks(read,key)]);
 signal?.throwIfAborted();
 const candidates:{eid:number;sense:number;position:number;text:string;rank:number}[]=[];
 const query=normalize(q);
 for(const [eid,sense,position,text] of rows){
  if(eid===relatedTo||(level&&ranks.get(eid)?.level!==level)||!allowed(eid))continue;
  const rank=englishRank(text,query);
  if(rank<0||(relatedTo!==undefined&&rank!==0))continue;
  candidates.push({eid,sense,position,text,rank});
 }
 candidates.sort((a,b)=>a.rank-b.rank||Number(b.position===0)-Number(a.position===0)||
  compareRank(ranks,a.eid,b.eid,a.sense,b.sense)||a.position-b.position||a.text.length-b.text.length||
  a.eid-b.eid||a.sense-b.sense);
 const result:Hit[]=[],seen=new Set<number>(),rk=kana(reading);
 const batchSize=Math.min(12,limit);
 for(let start=0;start<candidates.length&&result.length<limit;start+=batchSize){
  signal?.throwIfAborted();
  const batch=candidates.slice(start,start+batchSize).filter(c=>!seen.has(c.eid));
  const maps=new Map(await Promise.all([...new Set(batch.map(c=>c.eid%193))].map(async n=>{
   const p='en-search/pairs/'+n+'.json';
   return [n,await pairs.get(key(p),async()=>parseGroups(await read<Group[]>(p),n))] as const;
  })));
  for(const {eid,sense,text} of batch){
   if(seen.has(eid))continue;
   const choices=maps.get(eid%193)?.get(eid)?.find(row=>row[0]===sense)?.[1];
   if(!choices)throw Error('Missing English sense scope');
   const pair=choices.find(p=>!rk||kana(p[1])===rk);
   if(!pair)continue;
   result.push({id:eid,form:pair[0],reading:pair[1],matchedMeaning:text,meaningSense:sense,
    meaningLanguage:'en',matchedQuery:query,level:ranks.get(eid)?.level});
   seen.add(eid);
   if(result.length>=limit)break;
  }
 }
 return result;
}

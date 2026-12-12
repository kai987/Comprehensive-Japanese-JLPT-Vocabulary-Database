import {createAsyncLru} from './cache.ts';

export type Reader=<T>(path:string)=>Promise<T>;
type Counts=[number,number][];
export type Rank={level:string;examples:Counts;total:number};
export type Ranks=ReadonlyMap<number,Rank>;
const cache=createAsyncLru<Ranks>(2);
export function loadRanks(read:Reader,key:(p:string)=>string){
 const path='en-search/rank.json';
 return cache.get(key(path),async()=>{
  const rows=await read<[number,string,Counts][]>(path),map=new Map<number,Rank>();
  for(const row of rows){
   if(!Array.isArray(row)||row.length!==3||!Number.isSafeInteger(row[0])||row[0]<1||map.has(row[0])||
      typeof row[1]!=='string'||!/^(?:N[1-5])?$/.test(row[1])||!Array.isArray(row[2]))
    throw Error('Invalid public search ranks');
   let previous=0,total=0;
   for(const pair of row[2]){
    if(!Array.isArray(pair)||pair.length!==2||!Number.isSafeInteger(pair[0])||pair[0]<=previous||
       !Number.isSafeInteger(pair[1])||pair[1]<1)throw Error('Invalid public example counts');
    previous=pair[0];total+=pair[1];
   }
   map.set(row[0],{level:row[1],examples:row[2],total});
  }
  return map;
 });
}

// Compare within a relevance tier. Only count example sentences linked to
// the matching sense. Japanese spelling suggestions can use the entry total.
function examples(row:Rank|undefined,sense?:number){
 return sense===undefined?row?.total??0:row?.examples.find(x=>x[0]===sense)?.[1]??0;
}
export function compareRank(ranks:Ranks|undefined,a:number,b:number,sa?:number,sb?:number){
 const x=ranks?.get(a),y=ranks?.get(b);
 return Number(!!y?.level)-Number(!!x?.level)||Number(sb===1)-Number(sa===1)||
  examples(y,sb)-examples(x,sa)||Number(y?.level.slice(1)||0)-Number(x?.level.slice(1)||0);
}

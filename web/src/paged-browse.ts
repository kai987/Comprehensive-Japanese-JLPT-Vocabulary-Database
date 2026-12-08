/** Versioned browse blocks preserve the legacy index order and display pairs. */
import {createAsyncLru} from './cache.ts';
import type {BrowsePage,KanaRow,Manifest} from './catalog.ts';

export const BROWSE_BLOCK_SIZE=960;
const PAGE_SIZE=60;
type Count={total:number;rows?:KanaRow[]};
type Source={load:(path:string)=>Promise<unknown>;key:(path:string)=>string};
const countCache=createAsyncLru<Map<string,Count>>(32,{maxWeight:24000,weight:counts=>[...counts.values()].reduce((n,c)=>n+(c.rows?.length??0),0)});
const blockCache=createAsyncLru<KanaRow[]>(8,{maxWeight:8*BROWSE_BLOCK_SIZE,weight:rows=>rows.length});
function require(ok:unknown):asserts ok{if(!ok)throw new Error('分页浏览索引无效')}
function checkedRows(value:unknown,total:number,level:string):KanaRow[]{
 require(Array.isArray(value)&&value.length===total);
 const ids=new Set<number>();
 for(const row of value){
  require(Array.isArray(row)&&row.length===4&&Number.isSafeInteger(row[0])&&row[0]>0&&!ids.has(row[0])&&typeof row[1]==='string'&&!!row[1]&&typeof row[2]==='string'&&!!row[2]&&typeof row[3]==='string'&&/^(?:N[1-5])?$/.test(row[3])&&(!level||row[3]===level));
  ids.add(row[0]);
 }
 return value as KanaRow[];
}
async function counts(m:Manifest,scope:string,level:string,posKeys:readonly string[],source:Source){
 const path='browse/'+scope+'-'+(level||'all')+'.json';
 return countCache.get(source.key(path),async()=>{
  const raw=await source.load(path),result=new Map<string,Count>();
  require(Array.isArray(raw)&&raw.length===posKeys.length);
  for(const [i,pos] of posKeys.entries()){
   const row=raw[i];require(Array.isArray(row)&&row[0]===pos&&Number.isSafeInteger(row[1])&&row[1]>=0&&row[1]<=m.entries);
   const total=row[1];
   require(row.length===(total<=BROWSE_BLOCK_SIZE?3:2));
   if(!level){
    if(scope==='all')require(total===(m.posCounts?.[pos]??(pos==='all'?m.entries:total)));
    else if(pos==='all'){
     const group=scope==='other'?'other':String.fromCodePoint(Number(scope));
     require(total===(m.kanaCounts?.[group]??total));
    }
   }
   result.set(pos,{total,...(row.length===3?{rows:checkedRows(row[2],total,level)}:{})});
  }
  return result;
 });
}
export async function pagedBrowse(m:Manifest,scope:string,level:string,page:number,pos:string,posKeys:readonly string[],source:Source):Promise<BrowsePage>{
 require(m.browseIndex===1&&m.browseBlockSize===BROWSE_BLOCK_SIZE&&/^(?:N[1-5])?$/.test(level));
 const entry=(await counts(m,scope,level,posKeys,source)).get(pos);require(entry);
 const {total}=entry,p=Math.max(1,Math.min(Math.max(1,Math.ceil(total/PAGE_SIZE)),Number.isFinite(page)?Math.floor(page):1));
 const start=(p-1)*PAGE_SIZE,block=Math.floor(start/BROWSE_BLOCK_SIZE);
 let rows=entry.rows;
 if(!rows){
  const path='browse/'+scope+'-'+(level||'all')+'-'+pos+'-'+block+'.json';
  rows=await blockCache.get(source.key(path),async()=>checkedRows(await source.load(path),Math.min(BROWSE_BLOCK_SIZE,total-block*BROWSE_BLOCK_SIZE),level));
 }
 const offset=entry.rows?start:start% BROWSE_BLOCK_SIZE;
 return {items:rows.slice(offset,offset+PAGE_SIZE).map(r=>({id:r[0],form:r[1],reading:r[2]})),total,page:p,pageSize:PAGE_SIZE};
}

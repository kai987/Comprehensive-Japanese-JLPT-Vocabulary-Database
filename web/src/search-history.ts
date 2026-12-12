import {POS_OPTIONS} from './catalog.ts';
import type {SearchMode} from './catalog.ts';

export type RecentSearch={query:string;reading:string;level:string;pos:string;mode:SearchMode};
const storageKey='jlpt-recent-searches-v1';
const limit=12;
function valid(item:RecentSearch){
 return !!item&&typeof item.query==='string'&&typeof item.reading==='string'&&
  item.query.length<=100&&item.reading.length<=100&&!!(item.query.trim()||item.reading.trim())&&
  typeof item.level==='string'&&/^(?:N[1-5])?$/.test(item.level)&&
  POS_OPTIONS.some(row=>row.id===item.pos)&&['auto','zh','en'].includes(item.mode)&&
  (item.mode==='auto'||!!item.query.trim());
}
export function rememberSearch(rows:RecentSearch[],item:RecentSearch){
 if(!valid(item))return rows;
 const key={...item,query:item.query.trim(),reading:item.reading.trim()};
 return [key,...rows.filter(r=>r.query!==key.query||r.reading!==key.reading||
  r.mode!==key.mode||r.level!==key.level||r.pos!==key.pos)].slice(0,limit);
}
export function recentSearches():RecentSearch[]{
 try{
  const raw=sessionStorage.getItem(storageKey);
  if(!raw||raw.length>32768)return [];
  const rows=JSON.parse(raw);
  return Array.isArray(rows)?rows.filter(valid).slice(0,limit):[];
 }catch{return []}
}
export function saveSearches(rows:RecentSearch[]){
 try{
  if(rows.length)sessionStorage.setItem(storageKey,JSON.stringify(rows));
  else sessionStorage.removeItem(storageKey);
 }catch{/* Session storage is optional. */}
}

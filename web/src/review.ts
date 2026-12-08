import {createEmptyCard,fsrs,Rating} from 'ts-fsrs';
import type {Grade} from 'ts-fsrs';
import {norm} from './catalog.ts';
import type {Entry} from './catalog.ts';
import {signature} from './entry-signature.ts';
export {signature} from './entry-signature.ts';

export const ENGINE='ts-fsrs@5.4.2/FSRS-6/0.9/no-fuzz';
const scheduler=fsrs({request_retention:0.9,enable_fuzz:false});
export type Pair={form:string;reading:string};
export type Binding={snapshot:string;signature:string;at:number;reason:'created'|'unchanged'|'manual'};
export type Review={at:number;grade:Grade};
export type StudyCard={key:string;entryId:number;form:string;reading:string;createdAt:number;bindings:Binding[];reviews:Review[]};
export type Backup={format:'jlpt-study';schema:1;engine:string;cards:StudyCard[]};
export const MAX_BACKUP_CARDS=100000;
const validHash=(x:unknown)=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const validTime=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=0&&x<=8.64e15;
const validText=(x:unknown):x is string=>typeof x==='string'&&x.trim().length>0&&x.length<=1000;
export const cardKey=(id:number,form:string,reading:string)=>JSON.stringify([id,norm(form),norm(reading)]);
export const lastBinding=(c:StudyCard)=>c.bindings[c.bindings.length-1]!;
export function hasPair(entry:Entry,p:Pair){
 return !!entry.pairs?.some(x=>norm(x.form)===norm(p.form)&&norm(x.reading)===norm(p.reading));
}
export async function makeCard(entry:Entry,p:Pair,snapshot:string,at=Date.now()):Promise<StudyCard>{
 if(!hasPair(entry,p)||!validHash(snapshot)||!validTime(at))throw new Error('无效词条身份或快照');
 return {key:cardKey(entry.id,p.form,p.reading),entryId:entry.id,form:p.form,reading:p.reading,createdAt:at,bindings:[{snapshot,signature:await signature(entry),at,reason:'created'}],reviews:[]};
}
export function replay(c:StudyCard){
 let state=createEmptyCard(new Date(c.createdAt));let prior=c.createdAt;
 for(let i=0;i<c.reviews.length;i++){
  const r=c.reviews[i]!;
  if(!validTime(r.at)||r.at<prior||(i>0&&r.at===prior)||![1,2,3,4].includes(r.grade)||r.at<state.due.getTime())throw new Error('复习历史无效');
  state=scheduler.next(state,new Date(r.at),r.grade).card;prior=r.at;
 }return state;
}
export type ScheduledCard={card:StudyCard;due:number};
/** A fresh schedule for an immutable UI card list. No global mutable-history cache. */
export function scheduleCards(cards:readonly StudyCard[]):ScheduledCard[]{
 return cards.map(card=>({card,due:replay(card).due.getTime()})).sort((a,b)=>a.due-b.due||a.card.key.localeCompare(b.card.key));
}
export function dueFromSchedule(schedule:readonly ScheduledCard[],now=Date.now()){
 let lo=0,hi=schedule.length;
 while(lo<hi){const mid=lo+Math.floor((hi-lo)/2);if(schedule[mid]!.due<=now)lo=mid+1;else hi=mid}
 return schedule.slice(0,lo).map(x=>x.card);
}
export function dueCards(cards:StudyCard[],now=Date.now()){
 return dueFromSchedule(scheduleCards(cards),now);
}
export function preview(c:StudyCard,now=Date.now()){
 const state=replay(c);
 // Each grade receives a separate state, just as the original replay-per-grade path.
 return [Rating.Again,Rating.Hard,Rating.Good,Rating.Easy].map(grade=>({grade,due:scheduler.next(structuredClone(state),new Date(now),grade as Grade).card.due.getTime()}));
}
export function appendReview(c:StudyCard,grade:Grade,at=Date.now()):StudyCard{
 const state=replay(c);
 if(!validTime(at)||at<state.due.getTime()||(c.reviews.length&&at<=c.reviews[c.reviews.length-1]!.at)||![1,2,3,4].includes(grade))throw new Error('尚未到期或复习时间无效');
 const out={...c,reviews:[...c.reviews,{at,grade}]};replay(out);return out;
}
export function bindingStatus(c:StudyCard,entry:Entry,snapshot:string,sig:string){
 if(entry.id!==c.entryId||!hasPair(entry,c))return 'unavailable';
 if(lastBinding(c).signature!==sig)return 'changed';
 return lastBinding(c).snapshot===snapshot?'current':'unchanged';
}
export function rebind(c:StudyCard,entry:Entry,snapshot:string,sig:string,manual=false,at=Date.now()):StudyCard{
 const status=bindingStatus(c,entry,snapshot,sig);
 if(!validHash(snapshot)||!validHash(sig)||!validTime(at)||at<lastBinding(c).at||status==='unavailable'||(status==='changed'&&!manual))throw new Error('词条变更需要人工核对，不会自动覆盖');
 if(status==='current')return c;
 return {...c,bindings:[...c.bindings,{snapshot,signature:sig,at,reason:status==='changed'?'manual':'unchanged'}]};
}
function record(value:unknown):StudyCard{
 if(!value||typeof value!=='object')throw new Error('备份词条格式无效');
 const c=value as StudyCard;
 if(!Number.isSafeInteger(c.entryId)||c.entryId<=0||!validText(c.form)||!validText(c.reading)||c.key!==cardKey(c.entryId,c.form,c.reading)||!validTime(c.createdAt)||!Array.isArray(c.bindings)||!c.bindings.length||c.bindings.length>10000||!Array.isArray(c.reviews)||c.reviews.length>100000)throw new Error('备份词条字段无效');
 let prior=c.createdAt;
 const bindings=c.bindings.map((b,i)=>{
  if(!b||!validHash(b.snapshot)||!validHash(b.signature)||!validTime(b.at)||b.at<prior||(!i?(b.reason!=='created'||b.at!==c.createdAt):!['unchanged','manual'].includes(b.reason)))throw new Error('版本历史无效');
  prior=b.at;return {snapshot:b.snapshot,signature:b.signature,at:b.at,reason:b.reason};
 });
 const reviews=c.reviews.map(r=>{if(!r||!validTime(r.at)||![1,2,3,4].includes(r.grade))throw new Error('复习记录无效');return {at:r.at,grade:r.grade}});
 const out:StudyCard={key:c.key,entryId:c.entryId,form:c.form,reading:c.reading,createdAt:c.createdAt,bindings,reviews};replay(out);return out;
}
export function backup(cards:StudyCard[]):Backup{return {format:'jlpt-study',schema:1,engine:ENGINE,cards}}
export function parseBackup(input:unknown):StudyCard[]{
 if(!input||typeof input!=='object')throw new Error('备份格式无效');
 const b=input as Backup;
 if(b.format!=='jlpt-study'||b.schema!==1||b.engine!==ENGINE||!Array.isArray(b.cards)||b.cards.length>MAX_BACKUP_CARDS)throw new Error('不兼容的备份版本或算法');
 const seen=new Set<string>();
 return b.cards.map(x=>{const c=record(x);if(seen.has(c.key))throw new Error('备份有重复词条');seen.add(c.key);return c});
}
function prefix<T>(a:T[],b:T[]){return a.length<=b.length&&a.every((v,i)=>JSON.stringify(v)===JSON.stringify(b[i]))}
function bindingPrefix(a:Binding[],b:Binding[]){
 return a.length<=b.length&&a.every((x,i)=>{
  const y=b[i]!;
  return x.snapshot===y.snapshot&&x.signature===y.signature&&x.reason===y.reason&&(x.at===y.at||x.reason==='unchanged');
 });
}
function mergedBindings(a:Binding[],b:Binding[],longer:Binding[]){
 // Equivalent automatic observations retain the earliest real observation.
 // Pointwise minima of two monotone prefixes remain monotone; manual and
 // creation times have already been required to agree exactly.
 return longer.map((binding,i)=>i<a.length&&i<b.length&&binding.reason==='unchanged'
  ?{...binding,at:Math.min(a[i]!.at,b[i]!.at)}:binding);
}
export function mergeCards(existing:StudyCard[],incoming:StudyCard[]):StudyCard[]{
 const out=new Map(existing.map(c=>[c.key,c]));
 for(const b of incoming){
  const a=out.get(b.key);if(!a){out.set(b.key,b);continue}
  if(a.createdAt!==b.createdAt||a.form!==b.form||a.reading!==b.reading)throw new Error('独立创建的同词条发生冲突，保留原库：'+b.form);
  const extendsA=bindingPrefix(a.bindings,b.bindings)&&prefix(a.reviews,b.reviews);
  const extendsB=bindingPrefix(b.bindings,a.bindings)&&prefix(b.reviews,a.reviews);
  if(!extendsA&&!extendsB)throw new Error('复习历史分叉，保留原库：'+b.form);
  const longer=extendsA?b:a;
  const merged={...longer,bindings:mergedBindings(a.bindings,b.bindings,longer.bindings)};
  if(JSON.stringify(merged)!==JSON.stringify(a))out.set(b.key,merged);
 }return [...out.values()];
}
function req<T>(r:IDBRequest<T>):Promise<T>{return new Promise((resolve,reject)=>{r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}
function openDB():Promise<IDBDatabase>{
 return new Promise((resolve,reject)=>{
  const r=indexedDB.open('comprehensive-japanese-jlpt-study-v1',1);
  r.onupgradeneeded=()=>{if(!r.result.objectStoreNames.contains('cards'))r.result.createObjectStore('cards',{keyPath:'key'})};
  r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.onblocked=()=>reject(new Error('关闭其他页面后重试'));
 });
}
async function tx<T>(mode:IDBTransactionMode,run:(s:IDBObjectStore)=>Promise<T>):Promise<T>{
 const d=await openDB();const t=d.transaction('cards',mode);
 const done=new Promise<void>((resolve,reject)=>{t.oncomplete=()=>resolve();t.onabort=()=>reject(t.error??new Error('存储操作回滚'));t.onerror=()=>reject(t.error??new Error('存储失败'))});
 try{const result=await run(t.objectStore('cards'));await done;return result}
 catch(e){try{t.abort()}catch{}await done.catch(()=>{});throw e}
 finally{d.close()}
}
export async function loadCards(){return tx('readonly',async s=>(await req(s.getAll())).map(record))}
export async function saveNew(c:StudyCard){
 record(c);return tx('readwrite',async s=>{if(await req(s.get(c.key)))return false;await req(s.add(c));return true});
}
export async function updateCard(expected:StudyCard,next:StudyCard){
 record(next);if(next.key!==expected.key)throw new Error('不能覆盖其他词条');
 return tx('readwrite',async s=>{const old=await req(s.get(expected.key));if(!old||JSON.stringify(record(old))!==JSON.stringify(record(expected)))throw new Error('另一页面已修改记录，请重新加载');await req(s.put(next));return next});
}
export async function importCards(input:unknown){
 const incoming=parseBackup(input);
 return tx('readwrite',async s=>{
  const old=(await req(s.getAll())).map(record),merged=mergeCards(old,incoming),unchanged=new Set(old);
  for(const c of merged)if(!unchanged.has(c))await req(s.put(c));
  return merged.length;
 });
}

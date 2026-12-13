import type {Entry,Manifest,Sense} from './catalog.ts';
import {norm} from './catalog.ts';
import {signature} from './entry-signature.ts';
import type {Pair,StudyCard} from './review.ts';
import {cardKey} from './review.ts';
import {applies} from './study-meaning.ts';

export type Collection={id:string;name:string};
export type Annotation={id:string;number:number;fingerprint:string;note:string};
export type Word=Pair&{id:string;entryId:number;levels:string[];snapshot:string;signature:string;pairFingerprint?:string;
 note:string;senses:Annotation[];lists:string[];verified?:true};
export type Book={lists:Collection[];words:Word[]};
export const emptyBook=():Book=>({lists:[],words:[]});
export const identity=(entryId:number,pair:Pair)=>JSON.stringify([entryId,pair.form,pair.reading]);
export const wordKey=(word:Word)=>identity(word.entryId,word);
export const newId=()=>crypto.randomUUID();
export const maxNote=4000;
const uuid=(s:unknown)=>typeof s==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(s);
const hash=(s:unknown)=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const validNumber=(n:unknown)=>typeof n==='number'&&Number.isSafeInteger(n)&&n>0;
const text=(s:unknown,max:number)=>typeof s==='string'&&s.length<=max;
const exact=(s:unknown,max:number)=>text(s,max)&&typeof s==='string'&&!!s.trim()&&s.trim()===s;
// Reuse the field allowlists across all records. Only a local record can
// carry the verification receipt, including when a file has a valid checksum.
const bookFields=new Set(['words','lists']);
const listFields=new Set(['id','name']);
const wordFields=new Set(['id','entryId','form','reading','snapshot','signature','pairFingerprint','levels','note','senses','lists']);
const localWordFields=new Set([...wordFields,'verified']);
const senseFields=new Set(['id','number','fingerprint','note']);
const shape=(row:object,fields:ReadonlySet<string>)=>!!row&&typeof row==='object'&&!Array.isArray(row)&&Object.keys(row).every(k=>fields.has(k));
const unique=(items:unknown[])=>items.length<2||new Set(items).size===items.length;
function check(ok:unknown):asserts ok{if(!ok)throw Error('备份格式无效')}

// The verified flag is a local receipt. Downloaded JSON, even with a valid
// checksum, cannot grant itself permission to create a review card.
export function validateBook(raw:unknown,local=false):Book{
 const data=raw as Book;
 check(shape(data,bookFields)&&Array.isArray(data.words)&&data.words.length<=20000&&Array.isArray(data.lists)&&data.lists.length<=500);
 const ids=new Set<string>();
 function claim(id:string){check(uuid(id)&&!ids.has(id));ids.add(id)}
 const lists=data.lists.map(row=>{
  check(shape(row,listFields)&&exact(row.name,80));claim(row.id);
  return {id:row.id,name:row.name};
 });
 check(unique(lists.map(l=>norm(l.name).toLowerCase())));
 const memberships=new Set(lists.map(l=>l.id));
 const words=data.words.map(row=>{
  check(shape(row,local?localWordFields:wordFields));
  claim(row.id);
  check(validNumber(row.entryId)&&exact(row.form,1000)&&exact(row.reading,1000)&&hash(row.snapshot)&&hash(row.signature));
  check(row.pairFingerprint===undefined||hash(row.pairFingerprint));
  check(Array.isArray(row.levels)&&row.levels.length<=5&&unique(row.levels)&&row.levels.every(l=>typeof l==='string'&&/^N[1-5]$/.test(l)));
  check(Array.isArray(row.lists)&&unique(row.lists)&&row.lists.every(l=>memberships.has(l)));
  check(text(row.note,maxNote)&&Array.isArray(row.senses)&&row.senses.length<=256);
  const senses=row.senses.map(a=>{
   check(shape(a,senseFields)&&validNumber(a.number)&&hash(a.fingerprint)&&text(a.note,maxNote));
   claim(a.id);return {id:a.id,number:a.number,fingerprint:a.fingerprint,note:a.note};
  });
  check(unique(senses.map(a=>a.number))&&(row.verified===undefined||local&&row.verified===true));
  return {id:row.id,entryId:row.entryId,form:row.form,reading:row.reading,snapshot:row.snapshot,signature:row.signature,
   ...(row.pairFingerprint?{pairFingerprint:row.pairFingerprint}:{}),levels:row.levels,note:row.note,senses,lists:row.lists,...(row.verified?{verified:true as const}:{})};
 });
 check(unique(words.map(wordKey)));
 const book={lists,words};
 check(new TextEncoder().encode(JSON.stringify(book)).length<=32*1024*1024);
 return book;
}
export function portable(word:Word){
 const {verified:_,...record}=word;
 return record;
}
export function withoutList(book:Book,id:string):Book{
 return {lists:book.lists.filter(l=>l.id!==id),words:book.words.map(w=>({...w,lists:w.lists.filter(l=>l!==id)}))};
}

export type Target={number:number;fingerprint:string;label:string};
export type Source=Pair&{entryId:number;levels:string[];snapshot:string;signature:string;pairFingerprint:string;targets:Target[]};
// Sense ordinals are local to a snapshot. Hash the source semantics without
// the ordinal and carry forward inherited POS even across restricted senses.
export async function sourceFor(entry:Entry,pair:Pair,snapshot:string):Promise<Source>{
 if(!hash(snapshot)||!entry.pairs?.some(p=>p.form===pair.form&&p.reading===pair.reading))throw Error('pair');
 let pos:string[]=[];
 const pending:Promise<Target>[]=[];
 for(const s of entry.senses){
  if(s.pos.length)pos=s.pos;
  if(applies(s,pair))pending.push(target(s,pos));
 }
 const levels=[...new Set((entry.levels??[]).map(l=>l.level).filter(l=>/^N[1-5]$/.test(l)))];
 const targets=await Promise.all(pending);
 // A word note applies to the complete set of meanings for this exact pair.
 // Reordering ordinals is safe. An added or removed meaning needs confirmation.
 const pairFingerprint=await digest([entry.id,pair.form,pair.reading,targets.map(s=>s.fingerprint).sort()]);
 return {form:pair.form,reading:pair.reading,entryId:entry.id,snapshot,levels,signature:await signature(entry),pairFingerprint,targets};
}
async function digest(projection:unknown){
 const data=JSON.stringify(projection);
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(data));
 return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
}
async function target(s:Sense,pos:string[]):Promise<Target>{
 const fingerprint=await digest([s.glosses.map(g=>[g.lang,g.text,g.kind??null]),pos,s.restrictions.map(r=>[r.type,r.value]),s.notes]);
 return {number:s.id,fingerprint,
  label:(s.glosses.find(g=>g.lang==='eng')??s.glosses[0])?.text??''};
}
export function sameMeanings(word:Word,source:Source){
 return wordKey(word)===identity(source.entryId,source)&&
  (word.signature===source.signature||word.pairFingerprint===source.pairFingerprint);
}
export function suggestedBindings(word:Word,source:Source){
 const exact=wordKey(word)===identity(source.entryId,source);
 const candidates=word.senses.map(a=>{
  if(!exact)return;
  const matches=source.targets.filter(t=>t.fingerprint===a.fingerprint);
  if(matches.length===1)return matches[0]!.number;
 });
 return candidates.map(n=>n&&candidates.filter(v=>v===n).length===1?n:0);
}
export function verifiedWord(source:Source,word:Word|undefined,choices:number[],confirm=false):Word{
 const {targets,...fields}=source;
 if(!word)return {...fields,id:newId(),note:'',senses:[],lists:[],verified:true};
 const suggested=suggestedBindings(word,source);
 if(!unique(choices)||word.senses.length!==choices.length)throw Error('unresolved');
 if(!confirm&&(!sameMeanings(word,source)||choices.some((n,i)=>suggested[i]!==n)))throw Error('unresolved');
 const senses=word.senses.map((a,i)=>{
  const match=targets.find(t=>t.number===choices[i]);
  if(!match)throw Error('unresolved');
  return {...a,number:match.number,fingerprint:match.fingerprint};
 });
 return {...word,...fields,senses,verified:true};
}
export type Availability='ready'|'outside'|'check'|'missing'|'changed'|'unavailable';
export function availability(word:Word,meta?:Manifest):Availability{
 if(!meta)return 'unavailable';
 if(!word.verified||word.snapshot!==meta.snapshot)return 'check';
 return meta.offlineLevel&&!word.levels.includes(meta.offlineLevel)?'outside':'ready';
}
export function notebookCard(word:Word,meta:Manifest|undefined,at=Date.now()):StudyCard{
 if(availability(word,meta)!=='ready')throw Error('unresolved');
 const {entryId,form,reading,snapshot,signature}=word;
 return {entryId,form,reading,key:cardKey(entryId,form,reading),createdAt:at,reviews:[],bindings:[{snapshot,signature,at,reason:'created'}]};
}
export const searchable=(word:Word)=>[word.form,word.reading,word.note,...word.senses.map(a=>a.note)].map(s=>norm(s).toLowerCase()).join('\n');

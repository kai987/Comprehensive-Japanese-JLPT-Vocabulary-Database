import type {Entry,Manifest} from '../catalog.ts';
import {applies} from '../study-meaning.ts';
import checks from './checks.json' with {type:'json'};

type DictionaryIndex={snapshot:string;rows:[number,number,string,string,string][]};
type Thesaurus={records:[number,string,string,string,string,string[]][];contrasts:[number,number,string][]};
type Word={id:number;sense:number;level:string;form:string;reading:string};
export type Candidate=Word&{
 record:number;code:string;location:string;category:string;lemmas:string[];
};
type Contrast={word:Candidate;type:string};
export type Index={entries:Map<number,Candidate>;groups:Map<string,Candidate[]>;contrasts:Map<number,Contrast>};
export type Relations={word:Candidate;related:Candidate[];contrast?:Contrast;limited:boolean};

export function supported(meta:Manifest){
 return meta.mode==='public'&&meta.snapshot===checks.snapshot&&
  (meta.offlineLevel?meta.sourceInventory:meta.integrityHash)===checks.inventory;
}

function pairKey(form:string,reading:string){
 // Fold kana in the reading only. Keep the exact written form, length and long-vowel marks.
 const kana=reading.normalize('NFC').replace(/[ァ-ヶヽヾ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96));
 return JSON.stringify([form.normalize('NFC'),kana]);
}

// Join independently attributed, digest-pinned resources in memory only.
export function indexWords(dictionary:DictionaryIndex,wlsp:Thesaurus):Index{
 if(dictionary.snapshot!==checks.snapshot)throw Error('wlsp-snapshot');
 const pairs=new Map<string,Word>();
 for(const [id,sense,level,form,reading] of dictionary.rows){
  const key=pairKey(form,reading);
  if(pairs.has(key))throw Error('wlsp-ambiguous-pair');
  pairs.set(key,{id,sense,level,form,reading});
 }
 const entries=new Map<number,Candidate>(),records=new Map<number,Candidate>();
 const groups=new Map<string,Candidate[]>(),contrasts=new Map<number,Contrast>();
 for(const [record,form,reading,location,category,lemmas] of wlsp.records){
  const match=pairs.get(pairKey(form,reading));
  if(!match||records.has(record)||entries.has(match.id))throw Error('wlsp-binding');
  const code=location.split('-')[0];
  const word={...match,record,location,code,category,lemmas};
  entries.set(word.id,word);
  records.set(record,word);
  if(lemmas.length){
   const group=groups.get(code)??[];
   group.push(word);
   groups.set(code,group);
  }
 }
 for(const [a,b,type] of wlsp.contrasts){
  const left=records.get(a),right=records.get(b);
  if(!left||!right||left===right||left.code!==right.code||contrasts.has(left.id)||contrasts.has(right.id))
   throw Error('wlsp-contrast');
  contrasts.set(left.id,{word:right,type});
  contrasts.set(right.id,{word:left,type});
 }
 return {entries,groups,contrasts};
}

export function relationsFor(index:Index,meta:Manifest,entry:Entry):Relations|undefined{
 if(!supported(meta))return;
 const word=index.entries.get(entry.id);
 const level=meta.offlineLevel;
 if(!word||(level&&word.level!==level)||!entry.levels?.some(l=>l.level===word.level))return;
 const sense=entry.senses.find(s=>s.id===word.sense);
 if(!sense||!applies(sense,word)||!entry.pairs?.some(p=>p.form===word.form&&p.reading===word.reading))return;
 if(word.lemmas.length&&!(entry.pitchAccentStatus==='available'&&entry.pitchAccents?.some(p=>
  p.form===word.form&&p.reading===word.reading&&word.lemmas.includes(p.lemmaId)&&p.senseIds.includes(word.sense))))return;
 const other=index.contrasts.get(word.id);
 const contrast=other&&(!level||other.word.level===level)?other:undefined;
 const group=word.lemmas.length?index.groups.get(word.code)??[]:[];
 const pool=group.filter(w=>w.id!==word.id&&w.id!==other?.word.id);
 const within=pool.filter(w=>!level||w.level===level);
 // Nearby paragraphs in WLSP take precedence. A common category does not imply synonymy.
 const distance=(w:Candidate)=>w.location.slice(0,-3)===word.location.slice(0,-3)?0:
  w.location.slice(0,-6)===word.location.slice(0,-6)?1:2;
 const related=within.sort((a,b)=>distance(a)-distance(b)||Math.abs(a.record-word.record)-
  Math.abs(b.record-word.record)||a.record-b.record).slice(0,5);
 return {word,related,contrast,limited:within.length<pool.length||other!==contrast};
}

export async function verifiedJson<T>(raw:ArrayBuffer,expected:string):Promise<T>{
 const hash=await crypto.subtle.digest('SHA-256',raw);
 if(Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('')!==expected)
  throw Error('wlsp-integrity');
 return JSON.parse(new TextDecoder().decode(raw));
}

export async function read<T>(url:URL,expected:string){
 const response=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',redirect:'error'});
 if(!response.ok)throw Error('wlsp-unavailable');
 return verifiedJson<T>(await response.arrayBuffer(),expected);
}

let pending:Promise<Index>|undefined;
export function loadIndex(){
 return pending??=Promise.all([
  read<DictionaryIndex>(new URL('./dictionary.json',import.meta.url),checks.dictionary),
  read<Thesaurus>(new URL('./wlsp.json',import.meta.url),checks.wlsp)
 ]).then(([dictionary,wlsp])=>indexWords(dictionary,wlsp))
  .catch(error=>{pending=undefined;throw error});
}

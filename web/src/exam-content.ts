import bank from './exam-bank.json' with {type:'json'};
import variants from './reading-variants.json' with {type:'json'};
import {norm} from './catalog.ts';
import type {Entry,Manifest} from './catalog.ts';
import {signature} from './entry-signature.ts';
import {applies} from './study-meaning.ts';

export type Paper=typeof bank.sets[number];
export type Item=Paper['questions'][number];
export type Bound={item:Item;entry:Entry};
export const papers=bank.sets;
export const {credit,license}=bank;
const ambiguous=new Set(variants.map(([form])=>norm(form)));
// A changed inventory may introduce a reading under a different entry.
// Single-level downloads carry the same parent inventory as the online catalog.
export const approvedInventory='b002bde993d13bb61f13bbe0df13569e60d91ef9a93603a729804937a21fd3dd';
// Exact checked builds only. Keep existing downloaded catalogs eligible.
export const expressionInventory='e81c5a1a67fe5712f217eb3463a6ca130ed85275dcab1e312373ac96bcb637d7';
const inventories=new Set([approvedInventory,expressionInventory,
 // Reproducible source build used by the local release audit.
 '64882d30c00944c3d46a1b52a3f14b45c2c35a10f8ba0bdd5c03838b7e9545da',
]);
const source='https://www.edrdg.org/';
export const licenseUrl='https://creativecommons.org/licenses/by-sa/4.0/';
export const sourceUrl=source;

export function paperById(id:string){
 return papers.find(p=>p.id===id);
}

export function allowed(meta:Manifest,set:Paper){
 return meta.mode==='public'&&meta.snapshot===bank.snapshot&&
  (!meta.offlineLevel||meta.offlineLevel===set.level)&&
  inventories.has((meta.offlineLevel?meta.sourceInventory:meta.integrityHash)??'');
}

// Only the checked reading format is publishable. A review label alone
// cannot turn any form of context question into an eligible item.
export async function verifyPaper(set:Paper){
 const {digest,...data}=set;
 const raw=new TextEncoder().encode(JSON.stringify(data));
 const actual=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw)),v=>v.toString(16).padStart(2,'0')).join('');
 return actual===digest&&bank.source===source&&bank.credit==='JMdict © EDRDG'&&bank.license==='CC BY-SA 4.0'&&
  set.category==='reading'&&set.review==='catalog-checked'&&/^N[1-5]-[AB]-v1$/.test(set.id)&&
  set.id.startsWith(set.level+'-')&&set.questions.length===10&&
  new Set(set.questions.map(q=>q.entryId)).size===10&&new Set(set.questions.map(q=>norm(q.form))).size===10&&
  set.questions.every((q,n)=>q.id===set.id+'-'+String(n+1).padStart(2,'0'));
}

// The variants table is built across the complete public catalog, including
// entries outside a single installed level. Only single-reading words qualify.
export async function bindReading(item:Item,entry:Entry,level:string):Promise<Bound>{
 const {form,reading,choices,sense}=item;
 const options=choices.map(norm);
 const target=entry.senses.find(s=>s.id===sense);
 if(entry.id!==item.entryId||!entry.levels?.some(l=>l.level===level)||
    !entry.pairs?.some(p=>p.form===form&&p.reading===reading)||
    entry.forms.length!==1||entry.forms[0]!==form||entry.readings.length!==1||entry.readings[0]!==reading||
    !/^\p{Script=Han}{2,3}$/u.test(form)||ambiguous.has(norm(form))||
    !target||!target.glosses.length||target.notes.includes('&uk;')||!applies(target,item)||
    choices.length!==4||!choices.includes(reading)||new Set(options).size!==4||
    !options.every(v=>/^[ぁ-ゖー]+$/u.test(v))||
    options.some((v,i)=>choices[i]!==reading&&entry.pairs!.some(p=>norm(p.reading)===v))||
    await signature(entry)!==item.sourceHash)throw Error('Unavailable exam item');
 return {item,entry};
}

type ReadEntry=(id:number)=>Promise<Entry>;
export async function bindPaper(meta:Manifest,set:Paper,read:ReadEntry):Promise<Bound[]>{
 if(!allowed(meta,set)||!await verifyPaper(set))throw Error('Unavailable practice set');
 return Promise.all(set.questions.map(async q=>bindReading(q,await read(q.entryId),set.level)));
}

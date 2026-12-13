import {courseProof,validLevel} from './learning-path.ts';
import type {Course} from './learning-path.ts';
import {emptyBook,portable,wordKey} from './notebook.ts';
import {backup} from './review.ts';
import {checksum,decodeProgress,encodeProgress} from './progress-format.ts';
import type {LocalData,Incoming,SavedLesson} from './progress-format.ts';
import {previewProgress} from './progress-restore.ts';
import {maxTransferBytes,sealTransfer,unsealTransfer} from './transfer-file.ts';

export const levels=['N5','N4','N3','N2','N1'];
export type Selection={levels:string[];unassigned:boolean;review:boolean;preferences:boolean;notebook:boolean;notes:boolean};
export const defaultSelection=():Selection=>({levels:[...levels],unassigned:false,review:true,preferences:true,notebook:false,notes:false});
export type Transfer={selection:Selection;records:Incoming};

function check(ok:unknown):asserts ok{if(!ok)throw Error('invalid-transfer')}
function selectionOf(value:Selection):Selection{
 check(value&&typeof value==='object'&&Array.isArray(value.levels)&&value.levels.length<=5);
 const {levels,unassigned,review,preferences,notebook,notes}=value;
 check(levels.every(validLevel)&&new Set(levels).size===levels.length);
 check([unassigned,review,preferences,notebook,notes].every(v=>typeof v==='boolean'));
 check((levels.length||unassigned||review||preferences||notebook)&&(!notes||notebook));
 return {levels,unassigned,review,preferences,notebook,notes};
}
function included(row:SavedLesson,known:Map<string,string>,scope:Selection){
 const level=known.get(row.key)??row.level;
 return level?scope.levels.includes(level):scope.unassigned;
}

// The only data source is the existing progress projection. No database
// enumeration, unfiltered settings, session journals or offline caches.
async function collect(local:LocalData,active:Course[],scope:Selection):Promise<Incoming>{
 const known=new Map([...local.courses,...active].map(c=>[c.key,c.level]));
 const take=(r:SavedLesson)=>included(r,known,scope);
 const notebook=scope.notebook?local.notebook??emptyBook():undefined;
 const selected:LocalData={
  cards:scope.review?local.cards:[],settings:scope.preferences?local.settings:{},
  lessons:local.lessons.filter(take),held:local.held.filter(take),courses:local.courses,
  ...(notebook?{notebook:{lists:notebook.lists,words:notebook.words.map(w=>scope.notes?w:{...w,note:'',senses:[]})}}:{})
 };
 return decodeProgress(await encodeProgress(selected,active,scope.notebook));
}

// Use a deterministic allowlisted projection on both ends. Re-encoding a
// validated import also rejects duplicate JSON keys and unexpected fields
// that the legacy JSON readers might otherwise ignore.
async function serialize({selection,records}:Transfer){
 const {cards,lessons,courses,settings,notebook}=records;
 const scope=selectionOf(selection);
 check(scope.review||!cards.length);
 check(scope.preferences||!Object.keys(settings).length);
 check(scope.notebook===!!notebook);
 check(!notebook||scope.notes||notebook.words.every(w=>w.note===''&&!w.senses.length));
 const known=new Map(courses.map(c=>[c.key,c.level]));
 const used=new Set(lessons.map(r=>r.key));
 check(lessons.every(r=>included(r,known,scope)));
 check(courses.every(c=>used.has(c.key)&&scope.levels.includes(c.level)));
 const data={review:backup(cards),lessons,courses:courses.map(courseProof),settings,
  ...(notebook?{notebook:{lists:notebook.lists,words:notebook.words.map(portable)}}:{})};
 const progress={format:'jlpt-progress',schema:notebook?2:1,data,sha256:await checksum(data)};
 return JSON.stringify({selection:scope,progress});
}

export async function createTransfer(local:LocalData,active:Course[],options:Selection,password:string){
 const selection=selectionOf(options);
 const records=await collect(local,active,selection);
 const plain=new TextEncoder().encode(await serialize({selection,records}));
 try{
  if(plain.length>maxTransferBytes)throw Error('transfer-size');
  return await sealTransfer(plain,password);
 }finally{plain.fill(0)}
}

export async function openTransfer(file:Blob,password:string):Promise<Transfer>{
 const bytes=await unsealTransfer(file,password);
 try{
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);
  const raw=JSON.parse(text);
  const selection=selectionOf(raw.selection);
  check(raw.progress?.format==='jlpt-progress'&&raw.progress.schema===(selection.notebook?2:1));
  const records=await decodeProgress(JSON.stringify(raw.progress));
  const transfer={selection,records};
  check(text===await serialize(transfer));
  return transfer;
 }finally{bytes.fill(0)}
}

export async function previewTransfer(local:LocalData,transfer:Transfer,active:Course[]){
 // All changed review histories use the ordinary per-record conflict
 // decision. Never splice or deduplicate events from two different histories.
 const plan=await previewProgress(local,transfer.records,active);
 if(transfer.selection.notebook){
  for(const item of plan.items){
   if(item.kind!=='word'||!item.old)continue;
   const {old,next}=item;
   // Absence does not delete collection memberships. Metadata-only files
   // cannot move existing notes to another entry or wipe their bindings.
   const lists=[...new Set([...old.lists,...next.lists])];
   if(!transfer.selection.notes){
    check(wordKey(old)===wordKey(next));
    item.next={...old,lists};
   }else item.next={...next,lists};
   item.status=JSON.stringify(old)===JSON.stringify(item.next)?'same':'conflict';
  }
 }
 return plan;
}

import {bindExercise,dictationSet} from './dictation.ts';
import {browse,detail} from './catalog-client.ts';
import type {Hit,Manifest} from './catalog.ts';
import {bindingStatus,signature} from './review.ts';
import {levels,question,shuffled} from './practice.ts';
import {lessonPair} from './learning-path.ts';
import type {QuizMode,Question} from './practice.ts';
import type {WeakWord} from './study-progress.ts';

async function weakQuestions(meta:Manifest,weak:WeakWord[],signal:AbortSignal){
 // A removed entry must not block practice for the remaining verified cards.
 const rows=await Promise.allSettled(weak.slice(0,10).map(async({card})=>{
  const entry=await detail(meta,card.entryId,signal,'study');
  const status=bindingStatus(card,entry,meta.snapshot,await signature(entry));
  if(status==='current'||status==='unchanged')return question('weak',entry,card,[]);
 }));
 signal.throwIfAborted();
 const verified=rows.flatMap(row=>row.status==='fulfilled'&&row.value?[row.value]:[]);
 const failed=rows.find(row=>row.status==='rejected');
 if(!verified.length&&failed)throw failed.reason;
 return verified;
}

async function levelPool(meta:Manifest,level:string,signal:AbortSignal){
 if(!levels.some(l=>l===level))throw Error('Invalid level');
 const load=(page:number)=>browse(meta,'all',level,page,'',signal);
 const first=await load(1);
 if(!Number.isSafeInteger(first.pageSize)||first.pageSize<1||!Number.isSafeInteger(first.total)||
    first.total<0||first.total>meta.entries)throw Error('Invalid level count');
 const count=Math.ceil(first.total/first.pageSize);
 const pages=shuffled(Array.from({length:count},(_,i)=>i+1)).slice(0,3);
 const sampled=await Promise.all(pages.map(page=>page===1?first:load(page)));
 const unique=new Map<number,Hit>();
 for(const {items} of sampled)for(const row of items)unique.set(row.id,row);
 return shuffled([...unique.values()]);
}

export async function createQuestions(meta:Manifest,mode:QuizMode,level:string,weak:WeakWord[],signal:AbortSignal){
 if(mode==='weak')return weakQuestions(meta,weak,signal);
 const pool=await levelPool(meta,level,signal);
 const size=mode==='exam'?10:5;
 const questions:Question[]=[];
 const seen=new Set<string>();
 const candidates=pool.filter(h=>mode!=='reading'||/\p{Script=Han}/u.test(h.form));
 // Bounded batches keep a sparse or damaged catalog from triggering a scan.
 for(let i=0;i<Math.min(30,candidates.length)&&questions.length<size;i+=3){
  signal.throwIfAborted();
  const batch=candidates.slice(i,i+3);
  const entries=await Promise.all(batch.map(h=>detail(meta,h.id,signal,'practice')));
  for(const [index,entry] of entries.entries()){
   const pair=lessonPair(entry,batch[index]);
   if(!pair||seen.has(pair.form)||!entry.levels?.some(l=>l.level===level))continue;
   const kind=mode==='exam'?(questions.length%2?'sentence':'reading'):mode;
   const q=question(kind,entry,pair,pool);
   if(q){questions.push(q);seen.add(pair.form)}
   if(questions.length===size)return questions;
  }
 }
 return [];
}

export async function loadDictation(meta:Manifest,level:string,signal:AbortSignal){
 const set=dictationSet(level,meta.offlineLevel);
 const items=await Promise.allSettled(set.map(async text=>{
  const entry=await detail(meta,text.id,signal,'dictation');
  return bindExercise(text,entry);
 }));
 signal.throwIfAborted();
 return items.flatMap(item=>item.status==='fulfilled'&&item.value?[item.value]:[]);
}

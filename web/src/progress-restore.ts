import {norm} from './catalog.ts';
import {emptyBook,portable,wordKey} from './notebook.ts';
import type {Collection,Word} from './notebook.ts';
import {readBookIn,writeBookIn,notifyBook} from './notebook-store.ts';
import {progressTransaction,request,stores} from './progress-db.ts';
import {finishPreferences,pendingKey,readSettings,settingNames,settingsChanged} from './progress-settings.ts';
import type {Setting,Settings} from './progress-settings.ts';
import {courseProof,validCheckpoint} from './learning-path.ts';
import type {Checkpoint,Course,Lesson} from './learning-path.ts';
import {backup,parseBackup} from './review.ts';
import type {StudyCard} from './review.ts';
import {announceStudyWrite} from './study-notifications.ts';
import {lessonKey,verifiedCourses} from './progress-format.ts';
import type {LocalData,Incoming,SavedLesson} from './progress-format.ts';

type Change=
 |{kind:'list';next:Collection;old?:Collection;originalName?:string}
 |{kind:'word';next:Word;old?:Word}
 |{kind:'card';next:StudyCard;old?:StudyCard}
 |{kind:'lesson';next:Checkpoint;old?:Checkpoint;level:string;source:SavedLesson}
 |{kind:'held';next:SavedLesson;old?:SavedLesson;reason:'unverified'|'changed'|'ambiguous'}
 |{kind:'setting';name:Setting;next:string;old?:string};
export type Item=Change&{status:'same'|'new'|'conflict'|'migrate'|'hold'};
export type Plan={before:LocalData;items:Item[];courses:Course[]};
const equal=(a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);
const index=(l:Lesson)=>JSON.stringify(l.words.map(w=>[w.id,w.form,w.reading]));
function checkpoint(r:Checkpoint):Checkpoint{
 const {key,lesson,step,answers,best,revision,updated}=r;
 return {key,lesson,step,answers,best,revision,updated};
}

async function snapshot(t:IDBTransaction,includeNotebook:boolean):Promise<LocalData>{
 const [cards,lessons,held,courses,pending,notebook]=await Promise.all([
  request(t.objectStore('cards').getAll()),request(t.objectStore('lessons').getAll()),
  request(t.objectStore('held').getAll()),request(t.objectStore('courses').getAll()),
  request(t.objectStore('settings').get('preferences')),includeNotebook?readBookIn(t):undefined
 ]);
 if(pending)throw Error('请重试应用偏好设置');
 return {cards:parseBackup(backup(cards)),lessons,held,courses,settings:readSettings(),...(notebook?{notebook}:{})};
}
// Complete the existing learner's upgrade on entering Review, independently
// of file selection. The import preview itself only reads stored records.
export function prepareProgress(){
 return progressTransaction(['lessons'],'readonly',async()=>{});
}
export function readLocal(includeNotebook=false){
 return progressTransaction(stores,'readonly',t=>snapshot(t,includeNotebook));
}

function item(change:Change):Item{
 const status=change.old!==undefined?(equal(change.old,change.next)?'same':'conflict'):
  change.kind==='held'?'hold':change.kind==='lesson'&&change.source.key!==change.next.key?'migrate':'new';
 return {...change,status};
}

type Candidate={row:SavedLesson;source?:Course;target?:Course;next?:Checkpoint};
export async function previewProgress(before:LocalData,input:Incoming,active:Course[]):Promise<Plan>{
 const items:Item[]=[];
 const sources=new Map([...await verifiedCourses(before.courses),...input.courses,...active].map(c=>[c.key,c]));
 const byLevel=new Map(active.map(course=>[course.level,course]));
 if(byLevel.size!==active.length)throw Error('备份格式无效');
 const lookup=new Map<string,Map<string,number>>();
 for(const course of active){
  const matches=new Map<string,number>();
  for(const l of course.lessons){
   const key=index(l);
   matches.set(key,matches.has(key)?0:l.number);
  }
  lookup.set(course.key,matches);
 }
 const existing=new Map(before.lessons.map(row=>[lessonKey(row),row]));
 const held=new Map(before.held.map(row=>[lessonKey(row),row]));
 const cards=new Map(before.cards.map(row=>[row.key,row]));
 const targets=new Map<string,number>();
 const candidates:Candidate[]=input.lessons.map(row=>{
  const source=sources.get(row.key);
  if(!source)return {row};
  if((row.level&&row.level!==source.level)||!validCheckpoint(source,row))throw Error('备份格式无效');
  const target=byLevel.get(source.level);
  if(!target)return {row,source};
  // A lesson number is a position, never an identity across snapshots.
  const lesson=lookup.get(target.key)!.get(index(source.lessons[row.lesson-1]));
  if(!lesson)return {row,source,target};
  const next={...checkpoint(row),key:target.key,lesson};
  if(!validCheckpoint(target,next))throw Error('备份格式无效');
  const key=lessonKey(next);
  targets.set(key,(targets.get(key)??0)+1);
  return {row,source,target,next};
 });
 for(const {row,source,target,next} of candidates){
  const ambiguous=next&&row.key!==next.key&&(targets.get(lessonKey(next))??0)>1;
  if(!next||!target||ambiguous){
   // Do not install unknown records in the active lessons store. Retain the
   // original key and all answers for export and later re-evaluation.
   const key=lessonKey(row);
   const old=held.get(key)??existing.get(key);
   const level=source?.level??row.level;
   const value={...checkpoint(row),...(level?{level}:{})};
   items.push(item({kind:'held',next:value,old:old&&{...checkpoint(old),...(level?{level}:{})},
    reason:ambiguous?'ambiguous':target?'changed':'unverified'}));
  }else{
   const key=lessonKey(next),prior=held.get(key);
   // The legacy importer wrote revision last. Object property order
   // must never turn the same checkpoint into a conflict.
   const saved=existing.get(key);
   const old=saved?checkpoint(saved):prior&&!equal(checkpoint(prior),next)?prior:undefined;
   items.push(item({kind:'lesson',source:row,next,old,level:target.level}));
  }
 }
 for(const next of input.cards)items.push(item({kind:'card',next,old:cards.get(next.key)}));
 for(const name of settingNames){
  const next=input.settings[name];
  if(next!==undefined)items.push(item({kind:'setting',name,next,old:before.settings[name]}));
 }
 if(input.notebook){
  if(!before.notebook)throw Error('备份格式无效');
  const lists=new Map(before.notebook.lists.map(l=>[l.id,l]));
  const words=new Map(before.notebook.words.map(w=>[w.id,w]));
  const pairs=new Map(before.notebook.words.map(w=>[wordKey(w),w]));
  const claimed=new Set<string>();
  // Same display name on two devices does not prove a shared collection.
  // Keep both IDs, preview a distinct title, and reuse it on repeat import.
  const names=new Map(before.notebook.lists.map(l=>[norm(l.name).toLowerCase(),l.id]));
  for(const value of input.notebook.lists){
   const old=lists.get(value.id);
   let name=value.name;
   for(let n=2;names.has(norm(name).toLowerCase())&&names.get(norm(name).toLowerCase())!==value.id;n++){
    name=Array.from(value.name).slice(0,35).join('')+' ('+n+')';
   }
   names.set(norm(name).toLowerCase(),value.id);
   items.push(item({kind:'list',next:{id:value.id,name},old,...(name===value.name?{}:{originalName:value.name})}));
  }
  for(const value of input.notebook.words){
   const prior=words.get(value.id)??pairs.get(wordKey(value));
   const id=prior?.id??value.id;
   if(claimed.has(id))throw Error('备份格式无效');
   claimed.add(id);
   items.push(item({kind:'word',next:{...portable(value),id},old:prior&&portable(prior)}));
  }
 }
 return {before,items,courses:[...sources.values()]};
}

export function selected(plan:Plan,replacements:ReadonlySet<number>){
 return plan.items.filter((row,i)=>row.status!=='same'&&(row.status!=='conflict'||replacements.has(i)));
}

// Make a single pass over a finished plan. Filtered pages keep the original
// positions so that a choice applies to the same item after changing filters.
export function indexPreview(items:readonly Item[]){
 const positions:Record<Item['status'],number[]>={new:[],migrate:[],same:[],conflict:[],hold:[]};
 const counts:Record<Item['kind'],number>={lesson:0,held:0,card:0,setting:0,list:0,word:0};
 items.forEach(({kind,status},i)=>{
  counts[kind]++;
  positions[status].push(i);
 });
 const defaultCount=items.length-positions.same.length-positions.conflict.length;
 return {positions,counts,defaultCount};
}

export async function applyProgress(plan:Plan,replacements:ReadonlySet<number>){
 const changes=selected(plan,replacements);
 const next:Settings={};
 for(const row of changes)if(row.kind==='setting')next[row.name]=row.next;
 const settings=Object.keys(next).length>0;
 await progressTransaction(stores,'readwrite',async t=>{
  // Recheck under the same write lock. A card rating or lesson step in
  // another tab between preview and confirmation invalidates this plan.
  const actual=await snapshot(t,!!plan.before.notebook);
  if(!equal(actual,plan.before))throw Error('预览后记录已更改，请重新预览');
  if(changes.some(row=>row.kind==='word'||row.kind==='list')){
   const book=actual.notebook??emptyBook();
   const lists=new Map(book.lists.map(l=>[l.id,l])),words=new Map(book.words.map(w=>[w.id,w]));
   for(const row of changes){
    if(row.kind==='list')lists.set(row.next.id,row.next);
    if(row.kind==='word')words.set(row.next.id,portable(row.next));
   }
   await writeBookIn(t,{lists:[...lists.values()],words:[...words.values()]});
  }
  const keys=new Set<string>();
  for(const row of changes){
   if(row.kind==='card')t.objectStore('cards').put(row.next);
   if(row.kind==='lesson'||row.kind==='held'){
    const value=row.next;
    keys.add(value.key);
    const destination=row.kind==='lesson'?'lessons':'held';
    t.objectStore(destination).put(value);
    t.objectStore(destination==='held'?'lessons':'held').delete([value.key,value.lesson]);
   }
  }
  for(const course of plan.courses)if(keys.has(course.key))t.objectStore('courses').put(courseProof(course));
  if(settings){
   t.objectStore('settings').put({previous:actual.settings,next},'preferences');
   localStorage.setItem(pendingKey,'1');
  }
 });
 if(changes.some(row=>row.kind==='card'))announceStudyWrite();
 if(changes.some(row=>row.kind==='word'||row.kind==='list'))notifyBook();
 if(settings){
  try{await finishPreferences()}catch{return {count:changes.length,pending:true}}
  if(typeof window!=='undefined')window.dispatchEvent(new Event(settingsChanged));
 }
 return {count:changes.length,pending:false};
}

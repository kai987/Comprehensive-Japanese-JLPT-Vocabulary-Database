import {advance,courseSummary,initialCheckpoint,validCheckpoint} from './learning-path.ts';
import type {Course,Checkpoint,LessonAction} from './learning-path.ts';

// Keep learning sessions separate from the stable FSRS card database and its backups.
const storeName='lessons';
export class StaleLesson extends Error {}
function open(){
 return new Promise<IDBDatabase>((resolve,reject)=>{
  const request=indexedDB.open('jlpt-learning-path-v1',1);
  request.onupgradeneeded=()=>request.result.createObjectStore(storeName,{keyPath:['key','lesson']});
  request.onsuccess=()=>resolve(request.result);
  request.onerror=()=>reject(request.error);
  request.onblocked=()=>reject(Error('Storage blocked'));
 });
}
async function transaction<T>(mode:IDBTransactionMode,run:(store:IDBObjectStore,finish:(result:T)=>void,fail:(e:unknown)=>void)=>void){
 const db=await open();
 try{
  return await new Promise<T>((resolve,reject)=>{
   const tx=db.transaction(storeName,mode);
   let result:T;
   tx.oncomplete=()=>resolve(result);
   tx.onabort=()=>reject(tx.error??Error('Storage aborted'));
   run(tx.objectStore(storeName),value=>{result=value},err=>{reject(err);tx.abort()});
  });
 }finally{db.close()}
}

export async function loadLessons(course:Course){
 const rows=await transaction<Checkpoint[]>('readonly',(store,finish)=>{
  const req=store.getAll(IDBKeyRange.bound([course.key,1],[course.key,course.lessons.length]));
  req.onsuccess=()=>finish(req.result);
 });
 return courseSummary(course,rows);
}
export function recordStep(course:Course,expected:Checkpoint,action:LessonAction){
 const next=advance(course,expected,action);
 return transaction<Checkpoint>('readwrite',(store,finish,fail)=>{
  const read=store.get([course.key,expected.lesson]);
  read.onsuccess=()=>{
   const current:Checkpoint=read.result??initialCheckpoint(course,expected.lesson);
   if(!validCheckpoint(course,current)||current.revision!==expected.revision||
      current.step!==expected.step||current.best!==expected.best||current.updated!==expected.updated||
      current.answers.some((answer,i)=>answer!==expected.answers[i])){
    fail(new StaleLesson());return;
   }
   store.put(next);finish(next);
  };
 });
}

const format='jlpt-course-progress';
export function exportLessons(course:Course,rows:Checkpoint[]){
 courseSummary(course,rows);
 return JSON.stringify({format,schema:1,level:course.level,key:course.key,lessons:rows});
}

// Imports fill missing lessons only. Even an older file can be restored
// without replacing a newer score or the current position on this device.
export async function restoreLessons(course:Course,text:string){
 if(text.length>1024*1024)throw Error('Backup too large');
 const data=JSON.parse(text);
 if(data?.format!==format||data.schema!==1||data.key!==course.key||data.level!==course.level||
    !Array.isArray(data.lessons)||data.lessons.length>course.lessons.length)throw Error('Wrong course');
 const rows:Checkpoint[]=data.lessons.map(({key,lesson,step,answers,best,updated}:Checkpoint)=>
  ({key,lesson,step,answers,best,updated,revision:1}));
 courseSummary(course,rows);
 return transaction<number>('readwrite',(store,finish)=>{
  const keys=store.getAllKeys(IDBKeyRange.bound([course.key,1],[course.key,course.lessons.length]));
  keys.onsuccess=()=>{
   const present=new Set(keys.result.map(key=>(key as IDBValidKey[])[1]));
   const missing=rows.filter(row=>!present.has(row.lesson));
   for(const row of missing)store.add(row);
   finish(missing.length);
  };
 });
}

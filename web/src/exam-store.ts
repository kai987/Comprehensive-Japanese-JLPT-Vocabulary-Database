import {request} from './progress-db.ts';
import {transition} from './exam-session.ts';
import type {Command,Session,Report,Change} from './exam-session.ts';

// This store has its own lifetime and never participates in study backup,
// FSRS, mastery or lesson transactions. Persist indexes, never prompt text.
function open(){
 return new Promise<IDBDatabase>((resolve,reject)=>{
  const req=indexedDB.open('jlpt-reading-exams-v1',1);
  req.onupgradeneeded=()=>{
   req.result.createObjectStore('active');
   req.result.createObjectStore('history',{keyPath:'id'});
  };
  req.onerror=()=>reject(req.error);
  req.onsuccess=()=>resolve(req.result);
 });
}

export async function examTransaction(command:Command,clock:()=>number=Date.now):Promise<Session&Change>{
 const db=await open();
 try{
  const tx=db.transaction(['active','history'],'readwrite');
  const done=new Promise<void>((resolve,reject)=>{
   tx.oncomplete=()=>resolve();
   tx.onabort=()=>reject(tx.error??Error('Practice save aborted'));
  });
  try{
   const current=tx.objectStore('active'),results=tx.objectStore('history');
   const [active,history]=await Promise.all([request(current.get('current')),request<Report[]>(results.getAll())]);
   const change=transition({active,history},command,clock());
   if(change.report&&active){
    results.add(change.report);
    current.delete('current');
    history.push(change.report);
   }else if(change.active&&change.active!==active)current.put(change.active,'current');
   await done;
   history.sort((a,b)=>b.updated-a.updated);
   return {...change,history};
  }catch(error){
   try{tx.abort()}catch{/* Already settled. */}
   await done.catch(()=>{});
   throw error;
  }
 }finally{db.close()}
}

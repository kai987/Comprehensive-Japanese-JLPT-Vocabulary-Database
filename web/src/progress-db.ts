import {currentShell,requestRefresh} from './shell-status.ts';
// Keep the existing card store and keys. Putting checkpoints and pending
// preference writes here lets IndexedDB commit a restore in one transaction.
const database='comprehensive-japanese-jlpt-study-v1';
export const stores=['cards','lessons','courses','held','settings'];

export function request<T>(r:IDBRequest<T>){
 return new Promise<T>((resolve,reject)=>{
  r.onsuccess=()=>resolve(r.result);
  r.onerror=()=>reject(r.error);
 });
}

async function open(name:string,upgrade:(db:IDBDatabase)=>void){
 // Do not strand an older offline shell on an unreadable database version.
 // An already compatible database remains usable during an app update.
 const current=await currentShell();
 if(!current)requestRefresh('shell');
 return new Promise<IDBDatabase>((resolve,reject)=>{
  const r=indexedDB.open(name,2);
  let blocked=false;
  r.onupgradeneeded=()=>{
   if(blocked||!current){r.transaction?.abort();reject(Error('请刷新应用版本'));return}
   upgrade(r.result);
  };
  r.onblocked=()=>{blocked=true;requestRefresh('blocked');reject(Error('关闭其他页面后重试'))};
  r.onerror=()=>{
   if(r.error?.name==='VersionError'){
    requestRefresh('storage');reject(Error('请刷新应用版本'));
   }else reject(r.error);
  };
  r.onsuccess=()=>{
   const db=r.result;
   db.onversionchange=()=>{db.close();requestRefresh('storage')};
   if(blocked)db.close();else resolve(db);
  };
 });
}

async function transact<T>(db:IDBDatabase,names:string[],mode:IDBTransactionMode,run:(t:IDBTransaction)=>Promise<T>){
 const t=db.transaction(names,mode);
 const done=new Promise<void>((resolve,reject)=>{
  t.oncomplete=()=>resolve();
  t.onabort=()=>reject(t.error??Error('存储操作回滚'));
 });
 try{
  const value=await run(t);
  await done;
  return value;
 }catch(error){
  try{t.abort()}catch{/* Transaction already ended. */}
  await done.catch(()=>{});
  throw error;
 }
}

// Fence off v1 writers before copying. Keep the original store intact.
// The marker and the copy commit together, including when two tabs upgrade.
async function copyLessons(db:IDBDatabase){
 const migrated=(t:IDBTransaction)=>request(t.objectStore('settings').get('lessonsCopied'));
 if(await transact(db,['settings'],'readonly',migrated))return;
 const old=await open('jlpt-learning-path-v1',d=>{
  if(!d.objectStoreNames.contains('lessons'))d.createObjectStore('lessons',{keyPath:['key','lesson']});
 });
 try{
  const rows=await transact(old,['lessons'],'readonly',t=>request(t.objectStore('lessons').getAll()));
  // Capture matching release lists now, before the next catalog refresh.
  // A legacy checkpoint alone carries only a course hash and lesson number.
  const keys=new Set(rows.map(row=>row.key));
  const profiles=rows.length?(await import('./progress-courses.json',{with:{type:'json'}})).default:[];
  await transact(db,['lessons','courses','settings'],'readwrite',async t=>{
   if(await migrated(t))return;
   for(const row of rows)t.objectStore('lessons').add(row);
   for(const course of profiles)if(keys.has(course.key))t.objectStore('courses').add(course);
   t.objectStore('settings').put(true,'lessonsCopied');
  });
 }finally{old.close()}
}

let initialized:Promise<void>|undefined;
export async function progressTransaction<T>(names:string[],mode:IDBTransactionMode,run:(t:IDBTransaction)=>Promise<T>){
 const db=await open(database,d=>{
  initialized=undefined;
  if(!d.objectStoreNames.contains('cards'))d.createObjectStore('cards',{keyPath:'key'});
  d.createObjectStore('lessons',{keyPath:['key','lesson']});
  d.createObjectStore('courses',{keyPath:'key'});
  d.createObjectStore('held',{keyPath:['key','lesson']});
  d.createObjectStore('settings');
 });
 try{
  if(names.includes('lessons')){
   initialized??=copyLessons(db).catch(error=>{initialized=undefined;throw error});
   await initialized;
  }
  return await transact(db,names,mode,run);
 }finally{db.close()}
}

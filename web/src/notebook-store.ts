import {progressTransaction,request} from './progress-db.ts';
import {emptyBook,validateBook} from './notebook.ts';
import type {Book} from './notebook.ts';

// The existing out-of-line local key store keeps mixed imports atomic without
// upgrading IndexedDB or invalidating a cached V2.7.0 application shell.
const key='personal-notebook-v1';
export const notebookChanged='jlpt-notebook-changed';
export async function readBookIn(t:IDBTransaction){
 const value=await request(t.objectStore('settings').get(key));
 return value===undefined?emptyBook():validateBook(value,true);
}
export function writeBookIn(t:IDBTransaction,book:Book){
 return request(t.objectStore('settings').put(validateBook(book,true),key));
}
export function readBook(){
 return progressTransaction(['settings'],'readonly',readBookIn);
}
export function notifyBook(){
 if(typeof window!=='undefined')window.dispatchEvent(new Event(notebookChanged));
}
export async function saveBook(before:Book,next:Book){
 await progressTransaction(['settings'],'readwrite',async t=>{
  const actual=await readBookIn(t);
  if(JSON.stringify(before)!==JSON.stringify(actual))throw Error('stale');
  await writeBookIn(t,next);
 });
 notifyBook();
}

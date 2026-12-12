import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import {progressTransaction,request} from '../src/progress-db.ts';
import {refreshEvent} from '../src/shell-status.ts';

test('a stale worker blocks a database upgrade without losing v1 data, then a matching shell can proceed',async()=>{
 const name='comprehensive-japanese-jlpt-study-v1',seed={key:'existing'};
 const open=indexedDB.open(name,1);
 open.onupgradeneeded=()=>open.result.createObjectStore('cards',{keyPath:'key'}).add(seed);
 (await request(open)).close();
 const baseURI='https://example.invalid/dictionary/',src=baseURI+'assets/index-new.js';
 const worker=(entry:string)=>({scriptURL:baseURI+'offline.js',postMessage:(_:unknown,[port]:MessagePort[])=>{
  port.postMessage({type:'jlpt-shell',entry});port.close();
 }});
 const serviceWorker={controller:worker(baseURI+'assets/index-old.js')};
 const events=new EventTarget(),reasons:string[]=[];
 events.addEventListener(refreshEvent,e=>reasons.push((e as CustomEvent).detail));
 Object.defineProperty(navigator,'serviceWorker',{value:serviceWorker,configurable:true});
 Object.defineProperty(globalThis,'document',{value:{baseURI,querySelector:()=>({src})},configurable:true});
 Object.defineProperty(globalThis,'window',{value:events,configurable:true});
 const read=()=>progressTransaction(['cards'],'readonly',t=>request(t.objectStore('cards').getAll()));
 try{
  await assert.rejects(read());
  assert.deepEqual(reasons,['shell']);
  const prev=await request(indexedDB.open(name,1));
  assert.equal(prev.version,1);
  assert.deepEqual(await request(prev.transaction('cards').objectStore('cards').getAll()),[seed]);
  prev.close();
  serviceWorker.controller=worker(src);
  assert.deepEqual(await read(),[seed]);
  (await request(indexedDB.open(name,3))).close();
  await assert.rejects(read());
  assert.deepEqual(reasons,['shell','storage']);
  const newer=await request(indexedDB.open(name,3));
  assert.deepEqual(await request(newer.transaction('cards').objectStore('cards').getAll()),[seed]);
  newer.close();
 }finally{
  Reflect.deleteProperty(navigator,'serviceWorker');
  Reflect.deleteProperty(globalThis,'window');
  Reflect.deleteProperty(globalThis,'document');
 }
});

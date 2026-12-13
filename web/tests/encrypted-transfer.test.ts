import 'fake-indexeddb/auto';
import {IDBFactory} from 'fake-indexeddb';
import assert from 'node:assert/strict';
import test,{beforeEach} from 'node:test';
import {randomUUID} from 'node:crypto';
import {createTransfer,defaultSelection,openTransfer,previewTransfer} from '../src/transfer-records.ts';
import {headerSize,maxFileBytes,sealTransfer,unsealTransfer,validPassphrase} from '../src/transfer-file.ts';
import type {Book} from '../src/notebook.ts';
import {validateBook} from '../src/notebook.ts';
import {saveBook,readBook} from '../src/notebook-store.ts';
import type {LocalData} from '../src/progress-format.ts';
import {verifiedCourses,checksum,decodeProgress} from '../src/progress-format.ts';
import {initialCheckpoint} from '../src/learning-path.ts';
import {parseBackup,replay} from '../src/review.ts';
import {readLocal,applyProgress,selected} from '../src/progress-restore.ts';
import legacy from './fixtures/progress-v201.json' with {type:'json'};
import profiles from '../src/progress-courses.json' with {type:'json'};

const courses=await verifiedCourses(profiles);
const pass=()=>randomUUID()+'日本語';
const generate=(n:number)=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const book:Book=validateBook({
 lists:[{id:generate(2),name:'Test'}],
 words:[{id:generate(1),entryId:1207610,form:'掛ける',reading:'かける',levels:['N5'],snapshot:courses[0]!.snapshot,
 signature:'b'.repeat(64),lists:[generate(2)],note:'<img src=x onerror=alert(1)>',senses:[3,4,5,11].map(n=>({
  number:n,id:generate(n+10),fingerprint:n.toString(16).repeat(64),note:'synthetic-'+n
 }))}]
});
function sample():LocalData{
 return {cards:parseBackup(legacy.review),lessons:courses.map(c=>initialCheckpoint(c,1)),held:[],courses:[],
  settings:{goal:'13',level:'N3',theme:'dark',language:'ja',definitions:'zh',hints:'off'},notebook:structuredClone(book)};
}
const bytes=(s:string)=>new TextEncoder().encode(s);
const all=()=>({...defaultSelection(),notebook:true,notes:true});
beforeEach(()=>{
 Object.defineProperty(globalThis,'indexedDB',{configurable:true,value:new IDBFactory()});
 const data=new Map<string,string>();
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
  getItem:(key:string)=>data.get(key)??null,setItem:(k:string,v:string)=>data.set(k,v),removeItem:(k:string)=>data.delete(k)
 }});
});
test('randomized, authenticated exports and exact Unicode passphrases',async()=>{
 const password=pass();
 const data=sample();
 const first=await createTransfer(data,courses,all(),password);
 const second=await createTransfer(data,courses,all(),password);
 const a=new Uint8Array(await first.arrayBuffer()),b=new Uint8Array(await second.arrayBuffer());
 assert.ok(a.length===b.length&&!Buffer.from(a).includes(password)&&!Buffer.from(a).includes('synthetic-'));
 for(const [start,end] of [[18,34],[34,46],[46,a.length]])assert.ok(a.slice(start,end).some((v,i)=>b[start+i]!==v));
 await assert.rejects(openTransfer(first,pass()));
 for(const offset of [18,34,headerSize,a.length-1]){
  const damaged=a.slice();damaged[offset]^=1;
  await assert.rejects(openTransfer(new Blob([damaged]),password));
 }
 const decoded=await openTransfer(second,password);
 assert.deepEqual(decoded.records.notebook,book);
 assert.deepEqual(decoded.records.lessons,data.lessons);
 assert.deepEqual(decoded.records.cards,data.cards);
 assert.deepEqual(decoded.records.settings,data.settings);
 assert.deepEqual(replay(decoded.records.cards[0]!),replay(data.cards[0]!));
});
test('invalid versions, work factors, lengths and oversized files stop before key derivation',async t=>{
 const password=pass();
 const file=await sealTransfer(bytes('{}'),password);
 const raw=new Uint8Array(await file.arrayBuffer());
 const start=t.mock.method(crypto.subtle,'importKey',()=>{throw Error('unexpected crypto')});
 for(const offset of [0,8,9,10,13,14,17]){
  const bad=raw.slice();bad[offset]^=0xff;
  await assert.rejects(unsealTransfer(new Blob([bad]),password));
 }
 for(const invalid of [new Blob(),file.slice(0,-1),new Blob([file,bytes('x')]),new Blob([new Uint8Array(maxFileBytes+1)])]){
  await assert.rejects(unsealTransfer(invalid,password));
 }
 assert.equal(start.mock.callCount(),0);
 for(const input of ['short',' '.repeat(15),'x'.repeat(257),'x'.repeat(15)+'\ud800'])assert.equal(validPassphrase(input),false);
});
test('disallowed data, extra fields, duplicate JSON keys and unsupported authenticated records fail closed',async()=>{
 const password=pass();
 const file=await createTransfer(sample(),courses,all(),password);
 const raw=new TextDecoder().decode(await unsealTransfer(file,password));
 const parsed=JSON.parse(raw);
 for(const mutate of [
  (v:any)=>{v.selection.notes=false},
  (v:any)=>{v.selection.levels=['N1']},
  (v:any)=>{v.progress.data.review.cards[0].reviews[0].grade=77},
  (v:any)=>{v.progress.data.examHistory=[]},
  (v:any)=>{v.progress.data.review.cards[0].extra='unexpected'},
  (v:any)=>{v.progress.schema=99},
  (v:any)=>{v.progress.data.notebook.words[0].verified=true}
 ]){
  const copy=structuredClone(parsed);mutate(copy);copy.progress.sha256=await checksum(copy.progress.data);
  const broken=await sealTransfer(bytes(JSON.stringify(copy)),password);
  await assert.rejects(openTransfer(broken,password));
 }
 for(const text of ['{','[]',raw.replace('{"selection":','{"selection":{},"selection":')]){
  const file=await sealTransfer(bytes(text),password);
  await assert.rejects(openTransfer(file,password));
 }
});
test('selections include only requested courses and data categories, never exam or media state',async()=>{
 const password=pass();
 const extras={examActive:'excluded-marker',history:'excluded-marker',audio:'excluded-marker',search:'excluded-marker'};
 const local={...sample(),...extras};
 const choice={...defaultSelection(),levels:['N3'],review:false,preferences:false};
 const file=await createTransfer(local,courses,choice,password);
 const text=new TextDecoder().decode(await unsealTransfer(file,password));
 assert.ok(!text.includes('excluded-marker')&&!text.includes('synthetic-')&&!text.includes('掛ける'));
 const input=await openTransfer(file,password);
 assert.equal(input.records.lessons.length,1);assert.equal(input.records.courses[0]!.level,'N3');
 assert.equal(input.records.cards.length,0);assert.deepEqual(input.records.settings,{});
 assert.equal(input.records.notebook,undefined);
 await assert.rejects(createTransfer(local,courses,{...choice,notes:true},password));
 await assert.rejects(createTransfer(local,courses,{...choice,levels:[]},password));
});
test('withheld notes and omitted notebooks cannot delete destination content',async()=>{
 const local=sample(),password=pass();
 for(const selection of [defaultSelection(),{...defaultSelection(),notebook:true}]){
  const file=await createTransfer(local,courses,selection,password);
  const incoming=await openTransfer(file,password);
  const plain=new TextDecoder().decode(await unsealTransfer(file,password));
  assert.ok(!plain.includes('synthetic-')&&!plain.includes('<img'));
  if(selection.notebook){
   assert.equal(incoming.records.notebook!.words[0]!.note,'');
   assert.deepEqual(incoming.records.notebook!.words[0]!.senses,[]);
  }
  const result=await previewTransfer(local,incoming,courses);
  assert.equal(selected(result,new Set()).length,0);
 }
});
test('restore is idempotent, detects stale previews and rolls back the combined transaction',async t=>{
 const password=pass(),initial=await readLocal(true);
 const transfer=await openTransfer(await createTransfer(sample(),courses,all(),password),password);
 const plan=await previewTransfer(initial,transfer,courses);
 assert.deepEqual(await readLocal(true),initial);
 const put=IDBObjectStore.prototype.put;
 let interrupted=false;
 const mock=t.mock.method(IDBObjectStore.prototype,'put',function(this:IDBObjectStore,...args:Parameters<typeof put>){
  if(this.name==='cards'){interrupted=true;this.transaction.abort();throw Error('interrupted')}
  return put.apply(this,args);
 });
 await assert.rejects(applyProgress(plan,new Set()));mock.mock.restore();
 assert.ok(interrupted);assert.deepEqual(await readLocal(true),initial);
 await saveBook(await readBook(),book);
 await assert.rejects(applyProgress(plan,new Set()),/预览/);
 const fresh=await previewTransfer(await readLocal(true),transfer,courses);
 await applyProgress(fresh,new Set());
 const restored=await readLocal(true);
 assert.equal(restored.lessons.length,5);assert.deepEqual(restored.notebook,book);
 assert.deepEqual(restored.cards,sample().cards);
 const repeated=await previewTransfer(restored,transfer,courses);
 assert.equal(selected(repeated,new Set()).length,0);
 await applyProgress(repeated,new Set());assert.deepEqual(await readLocal(true),restored);
});
test('divergent ratings are a conflict, never a concatenated or silently advanced schedule',async()=>{
 const password=pass();
 const local=sample(),other=sample();other.cards[0]!.reviews[1]!.grade=1;
 const file=await createTransfer(other,courses,defaultSelection(),password);
 const preview=await previewTransfer(local,await openTransfer(file,password),courses);
 const index=preview.items.findIndex(i=>i.kind==='card');
 assert.equal(preview.items[index]!.status,'conflict');
 assert.equal(selected(preview,new Set()).length,0);
 const replacement=selected(preview,new Set([index]));
 assert.deepEqual(replacement[0]!.next,other.cards[0]);
 assert.equal(local.cards[0]!.reviews.length,2);
 for(const data of [legacy.lessons,legacy.review])assert.ok(await decodeProgress(JSON.stringify(data)));
});

import 'fake-indexeddb/auto';
import {IDBFactory} from 'fake-indexeddb';
import assert from 'node:assert/strict';
import test,{beforeEach} from 'node:test';
import old from './fixtures/progress-v201.json' with {type:'json'};
import type {Entry,Manifest} from '../src/catalog.ts';
import {availability,emptyBook,notebookCard,portable,searchable,sourceFor,suggestedBindings,validateBook,verifiedWord,withoutList} from '../src/notebook.ts';
import type {Book,Word} from '../src/notebook.ts';
import {readBook,saveBook} from '../src/notebook-store.ts';
import {loadCards,saveNew,parseBackup} from '../src/review.ts';
import {checksum,decodeProgress,encodeProgress} from '../src/progress-format.ts';
import {applyProgress,previewProgress,readLocal,selected} from '../src/progress-restore.ts';

const id=(n:number)=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const snapshot='a'.repeat(64),later='b'.repeat(64),pair={form:'掛ける',reading:'かける'};
const meta={snapshot,mode:'public'} as Manifest;
const entry:Entry={id:1207610,forms:[pair.form],readings:[pair.reading],pairs:[pair],levels:[{source:'test',level:'N5'}],
 senses:[3,4,5,11].map((number,i)=>({id:number,pos:i?[]:['verb'],notes:[],restrictions:[],
  glosses:[{text:['glasses','call','time','seat'][i],lang:'eng',kind:null}]}))};
async function sample(){
 const source=await sourceFor(entry,pair,snapshot);
 const word:Word={...verifiedWord(source,undefined,[]),id:id(1),note:'synthetic',lists:[id(2),id(3)],
  senses:source.targets.map((s,i)=>({id:id(4+i),number:s.number,fingerprint:s.fingerprint,note:'test '+s.number}))};
 return validateBook({lists:[{id:id(2),name:'A'},{id:id(3),name:'B'}],words:[word]},true);
}
const planFor=async(book:Book)=>previewProgress(await readLocal(true),{cards:[],lessons:[],courses:[],settings:{},notebook:book},[]);
beforeEach(()=>{
 Object.defineProperty(globalThis,'indexedDB',{configurable:true,value:new IDBFactory()});
 const memory=new Map<string,string>();
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>memory.get(key)??null,
  setItem:(k:string,v:string)=>memory.set(k,v),removeItem:(k:string)=>memory.delete(k)}});
});
test('four sense anchors survive reordered ordinals with unchanged effective POS',async()=>{
 const word=(await sample()).words[0]!;
 const next=await sourceFor({...entry,senses:entry.senses.map((s,i)=>({...s,id:[11,5,4,3][i]}))},pair,later);
 const choices=suggestedBindings(word,next);
 assert.deepEqual(choices,[11,5,4,3]);
 const migrated=verifiedWord(next,word,choices);
 assert.equal(migrated.id,word.id);
 assert.equal(migrated.snapshot,later);
 assert.deepEqual(migrated.senses.map(a=>[a.id,a.note,a.fingerprint]),word.senses.map(a=>[a.id,a.note,a.fingerprint]));
 assert.equal(availability(migrated,meta),'check');
});
test('changed, ambiguous and restricted meanings require explicit matching and never share an anchor',async()=>{
 const word=(await sample()).words[0]!;
 const source=await sourceFor({...entry,senses:[...entry.senses,{...entry.senses[0]!,id:19}]},pair,later);
 const choices=suggestedBindings(word,source);
 assert.deepEqual(choices,[0,4,5,11]);
 assert.throws(()=>verifiedWord(source,word,[19,4,5,11]));
 assert.throws(()=>verifiedWord(source,word,[4,4,5,11],true));
 assert.equal(verifiedWord(source,word,[19,4,5,11],true).senses[0]!.note,word.senses[0]!.note);
 const changed=await sourceFor({...entry,senses:entry.senses.map(s=>({...s,pos:['other']}))},pair,later);
 assert.deepEqual(suggestedBindings(word,changed),[0,0,0,0]);
 for(const type of ['stagk','stagr']){
  const restricted=await sourceFor({...entry,senses:entry.senses.map(s=>({...s,restrictions:[{type,value:'other'}]}))},pair,later);
  assert.equal(restricted.targets.length,0);
 }
 await assert.rejects(sourceFor(entry,{...pair,reading:'カケル'},snapshot));
});
test('bookmark actions preserve review state, check scope, and reject stale writes',async()=>{
 const book=await sample(),word=book.words[0]!;
 await saveBook(emptyBook(),book);
 assert.deepEqual(await loadCards(),[]);
 assert.equal(availability(word,{...meta,offlineLevel:'N4'}),'outside');
 assert.equal(availability(word,undefined),'unavailable');
 assert.throws(()=>notebookCard(portable(word),meta));
 assert.throws(()=>notebookCard(word,{...meta,offlineLevel:'N4'}));
 assert.ok(searchable(word).includes('test 11'));
 const card=notebookCard(word,meta,100);
 assert.equal(await saveNew(card),true);
 assert.equal(await saveNew(notebookCard(word,meta,101)),false);
 const remaining=withoutList(book,id(2));
 await saveBook(book,remaining);
 await assert.rejects(saveBook(book,emptyBook()),/stale/);
 assert.deepEqual((await readBook()).words[0],{...word,lists:[id(3)]});
 await saveBook(remaining,emptyBook());assert.deepEqual(await loadCards(),[card]);
});
test('private schema 2 is explicit, stable under reimport and cannot grant trust',async()=>{
 const notebook=await sample();
 const local={...await readLocal(),notebook};
 const ordinary=await encodeProgress(local,[]);
 assert.equal(JSON.parse(ordinary).schema,1);
 assert.ok(!ordinary.includes('notebook')&&!ordinary.includes('synthetic'));
 const backup=await encodeProgress(local,[],true),data=await decodeProgress(backup);
 assert.equal(data.notebook!.words[0]!.verified,undefined);
 const plan=await planFor(data.notebook!);
 assert.deepEqual(await readBook(),emptyBook());
 await applyProgress(plan,new Set());
 assert.equal(selected(await planFor(data.notebook!),new Set()).length,0);
 assert.equal(await encodeProgress(await readLocal(true),[],true),backup);
 for(const file of [old.review,old.lessons,JSON.parse(ordinary)]){
  const incoming=await decodeProgress(JSON.stringify(file));
  await applyProgress(await previewProgress(await readLocal(),incoming,[]),new Set());
  assert.deepEqual(await readBook(),data.notebook);
 }
});
test('normalization, ID, size, membership, checksum and local trust checks fail closed',async()=>{
 const book=await sample(),word=portable(book.words[0]!);
 for(const change of [{verified:true},{lists:[id(9)]},{lists:[id(2),id(2)]},{entryId:0},{form:''},{note:'x'.repeat(4001)},
   {senses:[{...word.senses[0],fingerprint:'?'}]},{id:id(2)},{snapshot:'x'},{note:[]},{signature:'bad'}]){
  const data={review:old.review,lessons:[],courses:[],settings:{},notebook:{...book,words:[{...word,...change}]}};
  await assert.rejects(decodeProgress(JSON.stringify({format:'jlpt-progress',schema:2,data,sha256:await checksum(data)})));
 }
 assert.throws(()=>validateBook({...book,words:[word,{...word,id:id(10),senses:[]}]}));
 assert.throws(()=>validateBook({...book,words:[word],lists:[book.lists[0],{id:id(3),name:'Ａ'}]}));
 await assert.rejects(decodeProgress((await encodeProgress({...await readLocal(),notebook:book},[],true)).replace('synthetic','changed')));
 assert.deepEqual(await readBook(),emptyBook());
});
test('restore previews conflicting note text, explicit replacement, same-name lists and stale confirmation',async()=>{
 const book=await sample();await saveBook(emptyBook(),book);
 const incoming={lists:[{id:id(99),name:'A'}],words:[{...portable(book.words[0]!),note:'different',lists:[id(99)]}]};
 const plan=await planFor(incoming);
 assert.equal(plan.items[1]?.status,'conflict');
 await applyProgress(plan,new Set());
 assert.equal((await readBook()).words[0]!.note,'synthetic');
 assert.equal((await readBook()).lists[2]!.name,'A (2)');
 await assert.rejects(applyProgress(plan,new Set([1])),/预览/);
 await applyProgress(await planFor(incoming),new Set([1]));
 assert.equal((await readBook()).words[0]!.note,'different');
 assert.equal(selected(await planFor(incoming),new Set()).length,0);
});
test('aborting a combined card and notebook restore rolls back every store',async t=>{
 const notebook=await sample(),local=await readLocal(true);
 const plan=await previewProgress(local,{cards:parseBackup(old.review),courses:[],lessons:[],settings:{},notebook},[]);
 const put=IDBObjectStore.prototype.put;let aborted=false;
 const method=t.mock.method(IDBObjectStore.prototype,'put',function(this:IDBObjectStore,...args:Parameters<typeof put>){
  if(this.name==='cards'){aborted=true;this.transaction.abort();throw Error('interrupted')}
  return put.apply(this,args);
 });
 await assert.rejects(applyProgress(plan,new Set()));method.mock.restore();
 assert.ok(aborted);assert.deepEqual(await readLocal(true),local);
});

test('a new meaning cannot silently relink a word note even if all four annotated senses survive',async()=>{
 const word=(await sample()).words[0]!;
 const source=await sourceFor({...entry,senses:[...entry.senses,{...entry.senses[0]!,id:99,notes:['new']}]},pair,later);
 const choices=suggestedBindings(word,source);
 assert.deepEqual(choices,[3,4,5,11]);
 assert.throws(()=>verifiedWord(source,word,choices));
 assert.equal(verifiedWord(source,word,choices,true).note,word.note);
});

test('offline header alone cannot authorize a word after its final pack is removed',async t=>{
 const {notebookScope}=await import('../src/notebook-source.ts');
 const mock=(name:string,value:unknown)=>{
  const d=Object.getOwnPropertyDescriptor(globalThis,name);
  Object.defineProperty(globalThis,name,{configurable:true,value});
  t.after(()=>{if(d)Object.defineProperty(globalThis,name,d);else Reflect.deleteProperty(globalThis,name)});
 };
 mock('navigator',{onLine:false});mock('document',{baseURI:'https://example.invalid/app/'});
 mock('caches',{keys:async()=>[],match:async()=>undefined});
 const stale={...meta,integrityHash:'c'.repeat(64)};
 const scope=await notebookScope(stale);
 assert.equal(scope,undefined);
 const word=(await sample()).words[0]!;
 assert.equal(availability(word,scope),'unavailable');
 assert.throws(()=>notebookCard(word,scope));
});

test('field lists reject unexpected properties at every depth and isolate local verification',async()=>{
 const local=await sample();
 const book={...local,words:local.words.map(portable)};
 for(const extra of [
  {...book,metadata:{}},
  {...book,lists:[{...book.lists[0],source:'untrusted'},book.lists[1]]},
  {...book,words:[{...book.words[0],constructor:'untrusted'}]},
  {...book,words:[{...book.words[0],senses:[{...book.words[0].senses[0],verified:true}]}]}
 ]){
  assert.throws(()=>validateBook(extra));
  assert.throws(()=>validateBook(extra,true));
 }
 assert.deepEqual(validateBook(local,true),local);
 assert.throws(()=>validateBook(local));
 assert.deepEqual(validateBook(book),book);
});

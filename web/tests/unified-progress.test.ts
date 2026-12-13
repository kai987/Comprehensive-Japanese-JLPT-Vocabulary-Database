import 'fake-indexeddb/auto';
import {IDBFactory} from 'fake-indexeddb';
import test,{beforeEach} from 'node:test';
import assert from 'node:assert/strict';
import old from './fixtures/progress-v201.json' with {type:'json'};
import profiles from '../src/progress-courses.json' with {type:'json'};
import {currentCourses} from '../src/progress-catalog.ts';
import type {Manifest} from '../src/catalog.ts';
import {advance,courseFor,courseProof,initialCheckpoint} from '../src/learning-path.ts';
import type {Course} from '../src/learning-path.ts';
import {loadLessons,recordStep} from '../src/lesson-store.ts';
import {appendReview,parseBackup,loadCards,saveNew,updateCard,scheduleCards} from '../src/review.ts';
import {checkedExport,checksum,decodeProgress,encodeProgress,readProgressFile,maxProgressBytes} from '../src/progress-format.ts';
import type {LocalData} from '../src/progress-format.ts';
import {applyProgress,indexPreview,previewProgress,readLocal,selected} from '../src/progress-restore.ts';
import {preferences,recoverPreferences,readSettings} from '../src/progress-settings.ts';
import {request} from '../src/progress-db.ts';

const now=Date.UTC(2026,0,5);
const [card]=parseBackup(old.review);
const meta={mode:'public',snapshot:profiles[0].snapshot} as Manifest;
const active=await currentCourses(meta);
const level=active[0];
const empty=():LocalData=>({cards:[],lessons:[],held:[],courses:[],settings:{}});
const encode=(data:Partial<LocalData>,courses:Course[]=active)=>encodeProgress({...empty(),...data},courses);
const input=async(data:Partial<LocalData>,courses:Course[]=active)=>decodeProgress(await encode(data,courses));
const planFor=async(data:Partial<LocalData>)=>previewProgress(await readLocal(),await input(data),active);
const step=(course:Course,n=1)=>advance(course,initialCheckpoint(course,n),'next',now);
const storage=new Map<string,string>();
beforeEach(()=>{
 Object.defineProperty(globalThis,'indexedDB',{configurable:true,value:new IDBFactory()});
 storage.clear();
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
  getItem:(k:string)=>storage.get(k)??null,setItem:(k:string,v:string)=>storage.set(k,v),removeItem:(k:string)=>storage.delete(k)
 }});
});

test('all five courses round-trip partial, complete, zero and short lessons, FSRS history and only known settings',async()=>{
 const rows=active.flatMap((course,i)=>{
  const end=course.lessons.length,n=course.lessons[end-1].words.length;
  let last=initialCheckpoint(course,end);
  for(let j=0;j<2*n;j++)last=advance(course,last,j<n?'next':i!==0,now+j);
  return [step(course),last];
 });
 const settings={level:'N1',goal:'23',definitions:'en',theme:'dark',language:'ja',hints:'off'};
 const data=await input({lessons:rows,cards:[card],settings});
 const plan=await previewProgress(await readLocal(),data,active);
 assert.deepEqual(await readLocal(),empty());
 await applyProgress(plan,new Set());
 const saved=await readLocal();
 assert.deepEqual(scheduleCards(saved.cards),scheduleCards([card]));
 assert.deepEqual(saved.settings,settings);
 for(const course of active){
  const summary=await loadLessons(course);
  assert.equal(summary.completed,1);
  for(const r of rows.filter(r=>r.key===course.key))assert.deepEqual(summary.checkpoints.get(r.lesson),r);
 }
 storage.set('unrelated-data','private');
 const exported=await encodeProgress(saved,active);
 assert.ok(!exported.includes('private'));
 const repeat=await previewProgress(saved,await decodeProgress(exported),active);
 assert.equal(selected(repeat,new Set()).length,0);
 assert.equal((await applyProgress(repeat,new Set())).count,0);
 assert.deepEqual(await readLocal(),saved);
});

test('both V2.0.1 formats keep exact saved history, revisions and scores',async()=>{
 for(const backup of [old.lessons,old.review]){
  const plan=await previewProgress(await readLocal(),await decodeProgress(JSON.stringify(backup)),active);
  assert.equal(plan.items[0].status,backup===old.lessons&&level.key!==old.lessons.key?'hold':'new');
  await applyProgress(plan,new Set());
 }
 const state=await readLocal();
 if(level.key===old.lessons.key)assert.deepEqual(state.lessons,old.lessons.lessons);
 else assert.deepEqual(state.held,old.lessons.lessons.map(r=>({...r,level:old.lessons.level})));
 assert.deepEqual(await loadCards(),old.review.cards);
});

const rows=Array.from({length:20},(_,i):[number,string,string]=>[i+1,'字'+i,'かな'+String(i).padStart(2,'0')]);
const prior=await courseFor('a'.repeat(64),'N5',rows);
const newer=await courseFor('b'.repeat(64),'N5',rows);
test('only ordered id, spelling, reading and level matches migrate, including moved lessons',async()=>{
 const shifted=await courseFor('b'.repeat(64),'N5',[
  ...Array.from({length:10},(_,i):[number,string,string]=>[100+i,'別'+i,'あ'+i]),
  ...rows.slice(0,19),[20,'変更','かな19']
 ]);
 const data=await input({lessons:[step(prior),step(prior,2)]},[prior]);
 const plan=await previewProgress(await readLocal(),data,[shifted]);
 assert.deepEqual(plan.items.map(i=>i.status),['migrate','hold']);
 await applyProgress(plan,new Set());
 assert.deepEqual([...(await loadLessons(shifted)).checkpoints.values()],[{...step(prior),lesson:2,key:shifted.key}]);
 const local=await readLocal();
 assert.equal(local.held[0].key,prior.key);
 const exported=await decodeProgress(await encodeProgress(local,[shifted]));
 assert.equal(exported.lessons.length,2);
 const again=await previewProgress(local,data,[shifted]);
 assert.equal(selected(again,new Set()).length,0);
 const other=await courseFor('b'.repeat(64),'N4',rows);
 assert.ok((await previewProgress(empty(),data,[other])).items.every(i=>i.kind==='held'));
 for(const changed of [[999,'字0','かな00'],[1,'別字','かな00'],[1,'字0','かな01a']] as [number,string,string][]){
  const altered=await courseFor('c'.repeat(64),'N5',[changed,...rows.slice(1)]);
  assert.equal((await previewProgress(empty(),data,[altered])).items[0].kind,'held');
 }
});

test('unknown legacy keys and competing snapshots are retained separately and can be exported',async()=>{
 const legacy=await decodeProgress(JSON.stringify({...old.lessons,key:prior.key,lessons:[step(prior)]}));
 const plan=await previewProgress(await readLocal(),legacy,[newer]);
 assert.equal(plan.items[0].kind,'held');
 await applyProgress(plan,new Set());
 assert.equal((await loadLessons(newer)).checkpoints.size,0);
 const exported=await decodeProgress(await encodeProgress(await readLocal(),[newer]));
 assert.equal(exported.lessons[0].key,prior.key);
 const second=await courseFor('d'.repeat(64),'N5',rows);
 const data=await input({lessons:[step(prior),step(second)]},[prior,second]);
 const amb=await previewProgress(empty(),data,[newer]);
 assert.ok(amb.items.every(i=>i.kind==='held'&&i.reason==='ambiguous'));
});

test('conflicts default to keep, explicit per-record replacement is idempotent, stale previews cannot win',async()=>{
 await saveNew(card);
 const existing=await recordStep(level,initialCheckpoint(level,1),'next');
 storage.set(preferences.goal.key,'17');
 const updated=appendReview(card,3,Date.UTC(2026,10,1));
 const next=advance(level,existing,'next',now+1);
 const plan=await planFor({lessons:[next],cards:[updated],settings:{goal:'40'}});
 assert.deepEqual(plan.items.map(i=>i.status),['conflict','conflict','conflict']);
 await applyProgress(plan,new Set());
 assert.deepEqual(await readLocal(),plan.before);
 await applyProgress(plan,new Set([0,2]));
 assert.deepEqual(await loadCards(),[card]);
 assert.equal(readSettings().goal,'40');
 assert.deepEqual((await readLocal()).lessons,[next]);
 const stale=await planFor({cards:[card],lessons:[step(level,3)]});
 await updateCard(card,updated);
 await assert.rejects(applyProgress(stale,new Set()),/重新预览/);
 assert.deepEqual((await readLocal()).lessons,[next]);
 const replace=await planFor({cards:[card]});
 await applyProgress(replace,new Set([0]));
 assert.deepEqual(await loadCards(),[card]);
 assert.equal((await planFor({cards:[card]})).items[0].status,'same');
});

test('malformed data, tampered identities, duplicate keys and oversized files fail before writes',async()=>{
 await saveNew(card);
 const before=await readLocal();
 const raw=await encode({lessons:[step(level)],cards:[card]});
 const file=JSON.parse(raw);
 await assert.rejects(decodeProgress(raw.slice(0,-3)));
 await assert.rejects(decodeProgress(JSON.stringify({...file,sha256:'a'.repeat(64)})));
 for(const edit of [
  (d:any)=>d.lessons.push(d.lessons[0]),
  (d:any)=>d.review.cards.push(d.review.cards[0]),
  (d:any)=>d.review.cards[0].reviews[0].grade=5,
  (d:any)=>d.courses[0].rows.reverse(),
  (d:any)=>d.courses[0].rows[0][1]='改',
  (d:any)=>d.lessons[0].best=11,
  (d:any)=>d.settings={unknown:'1'},
  (d:any)=>d.settings={goal:'0'},
  (d:any)=>d.review.engine='incompatible'
 ]){
  const data=structuredClone(file.data);edit(data);
  await assert.rejects(decodeProgress(JSON.stringify({...file,data,sha256:await checksum(data)})));
 }
 let read=false;
 await assert.rejects(readProgressFile({size:maxProgressBytes+1,text:async()=>{read=true;return raw}}));
 assert.equal(read,false);
 assert.deepEqual(await readLocal(),before);
});

test('an interrupted write rolls back lessons, cards, courses and preferences together',async t=>{
 const existing=await recordStep(level,initialCheckpoint(level,1),'next');
 const plan=await planFor({lessons:[step(level,2)],cards:[card],settings:{goal:'23'}});
 const put=IDBObjectStore.prototype.put;
 let interrupted=false;
 t.mock.method(IDBObjectStore.prototype,'put',function(this:IDBObjectStore,value:unknown,key?:IDBValidKey){
  if(this.name==='cards'){interrupted=true;this.transaction.abort();throw Error('injected interruption')}
  return put.call(this,value,key);
 });
 await assert.rejects(applyProgress(plan,new Set()));
 assert.ok(interrupted);
 assert.deepEqual((await readLocal()).lessons,[existing]);
 assert.deepEqual(await readLocal(),plan.before);
});

test('an interrupted settings projection can finish after restart without replaying card writes',async t=>{
 const plan=await planFor({cards:[card],settings:{goal:'23',level:'N2'}});
 const setter=localStorage.setItem;
 const stub=t.mock.method(localStorage,'setItem',(key:string,value:string)=>{
  if(key===preferences.level.key)throw Error('QuotaExceededError');
  setter(key,value);
 });
 assert.equal((await applyProgress(plan,new Set())).pending,true);
 assert.deepEqual(await loadCards(),[card]);
 stub.mock.restore();
 await recoverPreferences();
 assert.deepEqual((await readLocal()).settings,{goal:'23',level:'N2'});
 assert.deepEqual(await loadCards(),[card]);
});

test('upgrade copies old stores exactly once and leaves the original checkpoint intact',async()=>{
 for(const [name,store,keyPath,value] of [
  ['jlpt-learning-path-v1','lessons',['key','lesson'],old.lessons.lessons[0]],
  ['comprehensive-japanese-jlpt-study-v1','cards','key',card]
 ] as const){
  const r=indexedDB.open(name,1);
  r.onupgradeneeded=()=>r.result.createObjectStore(store,{keyPath:typeof keyPath==='string'?keyPath:[...keyPath]}).add(value);
  (await request(r)).close();
 }
 const [a,b]=await Promise.all([readLocal(),readLocal()]);
 assert.deepEqual(a,b);
 assert.deepEqual(a.lessons,old.lessons.lessons);
 assert.deepEqual(a.cards,[card]);
 if(level.key===old.lessons.key)assert.deepEqual(a.courses,[courseProof(level)]);
 const db=await request(indexedDB.open('jlpt-learning-path-v1'));
 assert.deepEqual(await request(db.transaction('lessons').objectStore('lessons').getAll()),a.lessons);
 db.close();
});

test('the field order used by the legacy restore path does not trigger a false conflict',async()=>{
 const {revision,...fields}=step(level);
 const row={...fields,revision};
 const plan=await previewProgress({...empty(),lessons:[row]},await input({lessons:[row]}),active);
 assert.equal(plan.items[0].status,'same');
});

test('recheck uses the exact validated export with all levels and original FSRS history',async()=>{
 const local={...empty(),cards:[card],lessons:active.flatMap(c=>c.lessons.map(l=>step(c,l.number))),courses:profiles};
 const {text,records}=await checkedExport(local,active);
 assert.deepEqual(records,await decodeProgress(text));
 assert.deepEqual(records.courses.map(c=>c.key),profiles.map(p=>p.key));
 assert.equal(records.lessons.length,780);
 assert.deepEqual(records.cards,[card]);
 assert.ok(!Object.hasOwn(records,'notebook'));
 await assert.rejects(checkedExport({...local,cards:[card,card]},active));
});

test('filtered preview positions and counts agree with the commit selection across pages',async()=>{
 const rows=level.lessons.slice(0,40).map(l=>step(level,l.number));
 const local={...empty(),lessons:rows.filter((_,i)=>i%3!==0),cards:[card]};
 const lessons=rows.map((row,i)=>i%3===1?advance(level,row,'next',now+1):row);
 const held={...step(level),key:'e'.repeat(64)};
 const data=await input({lessons,held:[held],cards:[card],settings:{goal:'10'}});
 const plan=await previewProgress(local,data,active);
 const {counts,positions,defaultCount}=indexPreview(plan.items);
 assert.deepEqual(counts,{lesson:40,held:1,card:1,setting:1,list:0,word:0});
 assert.deepEqual(positions.conflict,Array.from({length:13},(_,i)=>1+3*i));
 assert.equal(positions.hold.length,1);
 const choices=new Set([positions.conflict[0],positions.conflict[10]]);
 assert.equal(defaultCount,selected(plan,new Set()).length);
 assert.equal(defaultCount+choices.size,selected(plan,choices).length);
 assert.equal(indexPreview([]).defaultCount,0);
});

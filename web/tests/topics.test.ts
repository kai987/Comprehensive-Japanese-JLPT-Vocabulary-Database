import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {indexWords,verifiedJson} from '../src/wlsp/index.ts';
import {advance,areaFor,begin,catalogTopics,idOf,searchTopics} from '../src/wlsp/topics.ts';
import type {Library,Meanings} from '../src/wlsp/topics.ts';
import checks from '../src/wlsp/checks.json' with {type:'json'};
import type {Manifest} from '../src/catalog.ts';

async function load<T>(key:'dictionary'|'wlsp'|'reference'|'meanings'){
 const data=await readFile(new URL('../src/wlsp/'+key+'.json',import.meta.url));
 return verifiedJson<T>(new Uint8Array(data).buffer,checks[key]);
}
const index=indexWords(await load<Parameters<typeof indexWords>[0]>('dictionary'),
 await load<Parameters<typeof indexWords>[1]>('wlsp'));
const {topics}=await load<{topics:Library}>('reference');
const {terms}=await load<{terms:Meanings}>('meanings');
const meta={mode:'public',snapshot:checks.snapshot,integrityHash:checks.inventory} as Manifest;
const course=catalogTopics(index,meta,'');
const all=catalogTopics(index,meta,'',topics);

test('complete reference and course groups stay separate and respect the hierarchy',()=>{
 assert.equal(course.length,590);
 assert.equal(course.flatMap(t=>t.members).length,2087);
 assert.equal(all.length,895);
 assert.equal(all.flatMap(t=>t.members).length,0);
 assert.equal(new Set(all.map(t=>t.area[1])).size,50);
 const rows=new Set<number>();
 let contrasts=0;
 for(const [code,topic] of Object.entries(topics)){
  assert.equal(areaFor(code)[1],topic.area);
  for(const [id] of topic.words){assert.ok(!rows.has(id));rows.add(id)}
  contrasts+=topic.contrasts.length;
 }
 assert.equal(rows.size,98757);
 assert.equal(contrasts,5538);
 for(const topic of course){
  assert.equal(topic.label,topics[topic.code].label);
  for(const word of topic.members){
   assert.ok(rows.has(word.record));
   assert.ok(terms[idOf(word)].length>0);
  }
 }
});

test('local concepts, labels, kana, exact meaning, reading and page offsets',()=>{
 const find=(value:string)=>searchTopics(course,terms,[value],'');
 for(const [value,code] of [['友達','1.2210'],['トモダチ','1.2210'],['悲伤','1.3014'],
    ['学习','1.3050'],['travel','1.3371'],['1.1331','1.1331']]){
  assert.ok(find(value).some(t=>t.code===code&&t.matched),value);
 }
 assert.equal(find('友達')[0].members[find('友達')[0].focus].id,1540170);
 assert.ok(find('companion').some(t=>t.code==='1.2210'));
 assert.equal(searchTopics(course,terms,['友達'],'植物').length,0);
 assert.equal(find('PRIVATE_WLSP_TEST').length,0);
 assert.equal(find('立即使用').length,0);
 const coffee=searchTopics(all,{},['コーヒー'],'').find(t=>t.code==='1.4350')!;
 assert.equal(coffee.source!.words[coffee.focus][0],51777);
 assert.ok(coffee.focus>=12);
});

test('single levels cannot widen the search or expose the standalone reference',()=>{
 for(const [n,count] of [979,504,408,99,97].entries()){
  const level='N'+(n+1);
  const scoped={...meta,offlineLevel:level,sourceInventory:checks.inventory};
  const topicsInPack=catalogTopics(index,scoped,'N5');
  assert.deepEqual(topicsInPack,catalogTopics(index,meta,level));
  assert.equal(topicsInPack.flatMap(t=>t.members).length,count);
  assert.ok(topicsInPack.every(t=>t.members.every(w=>w.level===level)));
  assert.deepEqual(catalogTopics(index,scoped,'',topics),[]);
 }
 assert.deepEqual(catalogTopics(index,{...meta,snapshot:'old'},''),[]);
});

test('round self-assessment only repeats marked words and does not mutate the source',()=>{
 const words=course.find(g=>g.code==='1.2210')!.members;
 const before=JSON.stringify(words);
 let round=begin(words);
 for(let i=0;i<words.length;i++)round=advance(round,i===1||i===3);
 assert.equal(advance(round,true),round);
 assert.deepEqual(round.retry,[words[1],words[3]]);
 const retry=begin(round.retry);
 assert.equal(retry.seen,0);assert.equal(retry.retry.length,0);
 assert.equal(JSON.stringify(words),before);
});

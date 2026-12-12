/** Check every course slot, against the sealed public catalog and its offline level. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {gunzipSync} from 'node:zlib';
import {courseFor,lessonSize} from '../web/src/learning-path.ts';
import {verifyWord,lessonQuestion} from '../web/src/lesson-content.ts';
import {levels} from '../web/src/practice.ts';

const [directory,downloads,output]=process.argv.slice(2);
if(!output)throw Error('Usage: learning-catalog.mjs CATALOG LEVEL_DOWNLOADS OUTPUT_JSON');
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const raw=readFileSync(resolve(directory,'catalog-integrity.json'));
const inventory=JSON.parse(raw);
function verify(bytes,proof){
 assert.equal(bytes.length,proof.bytes);
 assert.equal(hash(bytes),proof.sha256);
 return JSON.parse(bytes);
}
const read=path=>verify(readFileSync(resolve(directory,path)),inventory.files[path]);
const manifest=read('manifest.json');
assert.match(manifest.version,/^[a-f0-9]{20}$/);
const catalog=path=>read(manifest.version+'/'+path);
const levelRows=new Map(levels.map(l=>[l,catalog('levels/'+l+'.json')]));
const ids=new Set([...levelRows.values()].flat().map(row=>row[0]));
assert.equal(ids.size,manifest.levelCount);
const entries=new Map();
for(let i=0;i<1024;i++){
 for(const entry of catalog('entries/'+i+'.json')){
  if(!ids.has(entry.id))continue;
  assert.equal(entry.id%1024,i);
  assert.ok(!entries.has(entry.id));entries.set(entry.id,entry);
 }
}

const results=[];
for(const [level,rows] of levelRows){
 const course=await courseFor(manifest.snapshot,level,rows);
 const file=path=>readFileSync(resolve(downloads,hash(raw),level,path));
 const inv=JSON.parse(file('catalog-integrity.json'));
 const meta=verify(file('manifest.json'),inv.files['manifest.json']);
 assert.equal(meta.offlineLevel,level);
 assert.equal(meta.sourceInventory,hash(raw));
 assert.equal(meta.snapshot,manifest.snapshot);
 assert.match(meta.version,/^[a-f0-9]{20}$/);
 const name='levels/'+level+'.json';
 const index=inv.groups[name];
 assert.ok(Number.isSafeInteger(index)&&index>=0);
 const block=meta.version+'/blocks/'+index+'.json';
 const body=verify(gunzipSync(file(block+'.bin'),{maxOutputLength:8*1024*1024}),inv.files[block]);
 assert.deepEqual(await courseFor(meta.snapshot,level,body[name]),course);
 const checks={reading:0,sentence:0,selfCheck:0};
 let normalizedPairs=0;
 for(const lesson of course.lessons){
  const words=lesson.words.map(hit=>{
   const word=verifyWord(entries.get(hit.id),hit,level);
   if(word.pair.reading!==hit.reading)normalizedPairs++;
   return word;
  });
  for(const [i,word] of words.entries()){
   const q=lessonQuestion(word,words,i);
   assert.equal(q.entry.id,word.entry.id);
   assert.deepEqual(q.pair,word.pair);
   if(q.kind==='weak'){
    assert.equal(q.choices.length,0);
    checks.selfCheck++;
   }else{
    assert.equal(new Set(q.choices).size,4);
    assert.ok(q.choices.includes(q.answer));
    if(q.kind==='sentence')assert.equal(q.example.ja.split(q.answer).length,2);
    checks[q.kind]++;
   }
  }
 }
 assert.equal(Object.values(checks).reduce((a,b)=>a+b),rows.length);
 results.push({level,entries:rows.length,lessons:course.lessons.length,normalizedPairs,checks});
}
const evidence={version:manifest.version,snapshot:manifest.snapshot,inventorySha256:hash(raw),lessonSize,
 entries:entries.size,lessons:results.reduce((sum,r)=>sum+r.lessons,0),levels:results};
writeFileSync(output,JSON.stringify(evidence,null,2)+'\n');
console.log(evidence.entries+' entries, '+evidence.lessons+' lessons. Online and offline course lists match.');

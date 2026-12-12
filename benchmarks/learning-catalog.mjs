/** Check every course slot, against the sealed public catalog and its offline level. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {gunzipSync} from 'node:zlib';
import {courseFor,lessonSize} from '../web/src/learning-path.ts';
import {verifyWord,lessonQuestion} from '../web/src/lesson-content.ts';
import {levels,question} from '../web/src/practice.ts';
import {norm} from '../web/src/catalog.ts';
import adaptive from '../web/src/adaptive-evidence.json' with {type:'json'};
import {signature} from '../web/src/entry-signature.ts';
import variants from '../web/src/reading-variants.json' with {type:'json'};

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
// Independently rebuild the search-derived exclusions from every permitted
// dictionary pair. Do this before applying any JLPT or offline-level filter.
const entries=new Map(),allReadings=new Map(),graded=new Set();
let scanned=0;
for(let i=0;i<1024;i++){
 for(const entry of catalog('entries/'+i+'.json')){
  scanned++;
  for(const {form,reading} of entry.pairs){
   const key=norm(form);
   if(!/\p{Script=Han}/u.test(key))continue;
   if(!allReadings.has(key))allReadings.set(key,new Set());
   allReadings.get(key).add(norm(reading));
   if(ids.has(entry.id))graded.add(key);
  }
  if(!ids.has(entry.id))continue;
  assert.equal(entry.id%1024,i);
  assert.ok(!entries.has(entry.id));entries.set(entry.id,entry);
 }
}
assert.equal(scanned,manifest.entries);
const expected=[...graded].sort().filter(form=>allReadings.get(form).size>1)
 .map(form=>[form,...[...allReadings.get(form)].sort()]);
assert.deepEqual(variants,expected,'Stale reading exclusions. Regenerate with benchmarks/reading-variants.mjs');
function checkReading(q){
 const allowed=allReadings.get(norm(q.pair.form));
 assert.equal(new Set(q.choices.map(norm)).size,4);
 assert.deepEqual(q.choices.filter(option=>allowed.has(norm(option))),[q.answer],q.pair.form);
}

const results=[];
for(const [level,rows] of levelRows){
 const course=await courseFor(manifest.snapshot,level,rows);
 const proof=adaptive.find(p=>p.level===level);
 assert.equal(proof.key,course.key);
 assert.equal(proof.proofs.length,course.lessons.length);
 assert.equal(proof.questions.length,4);
 for(const q of proof.questions){
  const word=rows.find(([,form,reading])=>form===q.form&&norm(reading)===norm(q.answer));
  assert.ok(word);
  checkReading({...q,pair:{form:q.form}});
  assert.equal(allReadings.get(norm(q.form)).size,1);
 }
 const file=path=>readFileSync(resolve(downloads,hash(raw),level,path));
 const inv=JSON.parse(file('catalog-integrity.json'));
 const meta=verify(file('manifest.json'),inv.files['manifest.json']);
 assert.equal(meta.offlineLevel,level);
 assert.equal(meta.sourceInventory,hash(raw));
 assert.equal(meta.snapshot,manifest.snapshot);
 assert.match(meta.version,/^[a-f0-9]{20}$/);
 const name='levels/'+level+'.json';
 const blocks=new Map();
 function unpack(path){
  const index=inv.groups[path];
  assert.ok(Number.isSafeInteger(index)&&index>=0);
  const block=meta.version+'/blocks/'+index+'.json';
  if(!blocks.has(index))blocks.set(index,verify(gunzipSync(file(block+'.bin'),{maxOutputLength:8*1024*1024}),inv.files[block]));
  return blocks.get(index)[path];
 }
 assert.deepEqual(await courseFor(meta.snapshot,level,unpack(name)),course);
 // Exercise the separate standalone practice pool's display pairs too.
 const pool=unpack('pos/all.json').map(([id,form,reading])=>({id,form,reading}));
 assert.equal(pool.length,rows.length);
 let practiceReadings=0;
 for(const hit of pool){
  const e=unpack('entries/'+hit.id%1024+'.json').find(entry=>entry.id===hit.id);
  assert.deepEqual(e,entries.get(hit.id));
  const {pair}=verifyWord(e,hit,level);
  const q=question('reading',e,pair,pool.slice(0,60));
  if(q){checkReading(q);practiceReadings++}
 }
 const checks={reading:0,sentence:0,selfCheck:0};
 let normalizedPairs=0;
 for(const lesson of course.lessons){
  const words=lesson.words.map(hit=>{
   const word=verifyWord(entries.get(hit.id),hit,level);
   if(word.pair.reading!==hit.reading)normalizedPairs++;
   return word;
  });
  for(const [i,word] of words.entries()){
   assert.equal(proof.aliases[word.entry.id]??lesson.words[i].reading,word.pair.reading);
   assert.equal(proof.proofs[lesson.number-1][i],Buffer.from(await signature(word.entry),'hex').toString('base64'));
   const q=lessonQuestion(word,words,i);
   assert.equal(q.entry.id,word.entry.id);
   assert.deepEqual(q.pair,word.pair);
   if(q.kind==='weak'){
    assert.equal(q.choices.length,0);
    checks.selfCheck++;
   }else{
    assert.equal(new Set(q.choices).size,4);
    assert.ok(q.choices.includes(q.answer));
    if(q.kind==='reading')checkReading(q);
    if(q.kind==='sentence')assert.equal(q.example.ja.split(q.answer).length,2);
    checks[q.kind]++;
   }
  }
 }
 assert.equal(Object.values(checks).reduce((a,b)=>a+b),rows.length);
 results.push({level,courseKey:course.key,entries:rows.length,lessons:course.lessons.length,normalizedPairs,checks,practiceReadings});
}
const evidence={version:manifest.version,snapshot:manifest.snapshot,inventorySha256:hash(raw),lessonSize,
 dictionaryEntries:scanned,multipleReadings:variants.length,
 entries:entries.size,lessons:results.reduce((sum,r)=>sum+r.lessons,0),levels:results};
writeFileSync(output,JSON.stringify(evidence,null,2)+'\n');
console.log(evidence.entries+' entries, '+evidence.lessons+' lessons. Online and offline course lists match.');

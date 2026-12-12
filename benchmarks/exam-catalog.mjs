/** Audit only released public dictionary data. No historical examination input. */
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {norm} from '../web/src/catalog.ts';
import {bindReading,bindPaper,papers,credit,license,licenseUrl,sourceUrl} from '../web/src/exam-content.ts';
import {signature} from '../web/src/entry-signature.ts';

const [directory,out]=process.argv.slice(2);
if(!out)throw Error('Usage: exam-catalog.mjs PUBLIC_CATALOG OUTPUT_JSON');
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const inventory=readFileSync(resolve(directory,'catalog-integrity.json'));
const {files}=JSON.parse(inventory);
function read(path){
 const bytes=readFileSync(resolve(directory,path));
 assert.deepEqual(files[path],{sha256:hash(bytes),bytes:bytes.length});
 return JSON.parse(bytes);
}
const meta=read('manifest.json');
assert.equal(meta.mode,'public');
const rows=path=>read(meta.version+'/'+path);
const keys=['N5','N4','N3','N2','N1'];
const levels=new Map(keys.map(key=>[key,rows('levels/'+key+'.json')]));
const targets=new Map(),forms=new Set(['朝','一','子','乙']);
for(const [key,list] of levels){
 for(const [id,form,reading] of list){
  if(forms.has(form))targets.set(id,{key,form,reading});
 }
}
const all=papers.flatMap(p=>p.questions);
assert.equal(papers.length,10);assert.equal(all.length,100);
assert.equal(new Set(all.map(q=>q.id)).size,100);
assert.equal(new Set(all.map(q=>q.entryId)).size,100);
assert.equal(new Set(all.map(q=>norm(q.form))).size,100);
for(const q of all)forms.add(norm(q.form));
const readings=new Map([...forms].map(f=>[f,new Set()]));
const needed=new Set([...targets.keys(),...all.map(q=>q.entryId)]);
const entries=new Map();
let scanned=0;
for(let n=0;n<1024;n++){
 for(const entry of rows('entries/'+n+'.json')){
  scanned++;
  if(needed.has(entry.id)){
   assert.ok(!entries.has(entry.id));
   entries.set(entry.id,entry);
  }
  for(const p of entry.pairs)readings.get(norm(p.form))?.add(norm(p.reading));
 }
}
assert.equal(scanned,meta.entries);
const rejected=[];
for(const [entryId,{key,form,reading}] of targets){
 const entry=entries.get(entryId);
 const others=[...readings.get(form)].filter(r=>r!==norm(reading));
 assert.ok(others.length);
 const item={id:'regression',entryId,form,reading,sense:1,choices:[reading,others[0],'ほか','もうひとつ'],sourceHash:await signature(entry)};
 await assert.rejects(()=>bindReading(item,entry,key));
 rejected.push({entryId,form,level:key,otherReadings:others.length});
}
assert.deepEqual(new Set(rejected.map(r=>r.form)),new Set(['朝','一','子','乙']));
const counts={},sets=[];
for(const level of keys){
 const selected=papers.filter(s=>s.level===level);
 assert.equal(selected.length,2);
 assert.deepEqual(selected.map(s=>s.id),[level+'-A-v1',level+'-B-v1']);
 counts[level]={reading:0,context:0};
 for(const paper of selected){
  const bound=await bindPaper({...meta,integrityHash:hash(inventory)},paper,async id=>entries.get(id));
  const evidence=[];
  for(const {item:q,entry} of bound){
   const {form,reading,sense,choices,entryId}=q;
   assert.ok(levels.get(level).some(([i,f,r])=>i===entryId&&f===form&&r===reading));
   assert.equal(entry.senses.filter(s=>s.glosses.length).length,1);
   assert.equal(entry.senses.find(s=>s.id===sense).restrictions.length,0);
   const allowed=readings.get(norm(form));
   assert.deepEqual([...allowed],[norm(reading)]);
   assert.equal(new Set(choices.map(norm)).size,4);
   assert.deepEqual(choices.filter(s=>allowed.has(norm(s))),[reading]);
   const path=meta.version+'/entries/'+entryId%1024+'.json';
   evidence.push({question:q.id,entryId,form,reading,sense,sourceHash:q.sourceHash,
    optionsHash:hash(JSON.stringify(choices)),shard:path,shardHash:files[path].sha256,
    acceptedOptions:1});
  }
  counts[level].reading+=bound.length;
  sets.push({id:paper.id,category:paper.category,digest:paper.digest,review:paper.review,evidence});
 }
}
const audit={catalog:meta.version,snapshot:meta.snapshot,inventorySha256:hash(inventory),scanned,
 bankSha256:hash(readFileSync(new URL('../web/src/exam-bank.json',import.meta.url))),
 credits:{sourceUrl,credit,license,licenseUrl,dictionary:meta.credits.dictionary,levels:meta.credits.levels},
 scope:'Original reading items. Automated public dictionary checks, no human approvals. Context choices excluded.',
 counts,rejected,sets};
writeFileSync(out,JSON.stringify(audit,null,2)+'\n');
console.log(scanned,'entries checked',counts);

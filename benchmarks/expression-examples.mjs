/** Recheck the dated expression collection in the main dictionary. Output is aggregate only. */
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {attachExpressions,expressionForSense} from '../web/src/expression-examples.ts';
import {readableSenses} from '../web/src/readable-senses.ts';

const [directory,out]=process.argv.slice(2);
if(!out)throw Error('Usage: expression-examples.mjs CATALOG OUTPUT_JSON');
const hash=value=>createHash('sha256').update(value).digest('hex');
const inventory=readFileSync(resolve(directory,'catalog-integrity.json'));
const {files}=JSON.parse(inventory);
function read(path){
 const raw=readFileSync(resolve(directory,path));
 assert.deepEqual(files[path],{bytes:raw.length,sha256:hash(raw)});
 return JSON.parse(raw);
}
const meta=read('manifest.json');
const shard=key=>read(meta.version+'/'+key);
const source=name=>readFileSync(new URL('../scripts/expression-examples/'+name,import.meta.url),'utf8');
const key=row=>row.id+'/'+row.sense;
const warnings=new Map(JSON.parse(source('cautions.json')).map(r=>[key(r),r.reason]));
const expected=new Map(source('drafts.jsonl').trim().split('\n').map(line=>{
 const row=JSON.parse(line);
 if(warnings.has(key(row)))row.caution=warnings.get(key(row));
 return [key(row),row];
}));
assert.equal(expected.size,12019);
assert.equal(warnings.size,57);
assert.equal(meta.expressionExamples,1);
assert.equal(meta.expressionExampleCount,expected.size);
const listed=new Set(shard('pos/expression.json').map(row=>row[0]));
assert.equal(listed.size,13535);
const seen=new Set();
let entries=0,pairs=0,cautions=0,visible=0,other=0,core=0,project=0;
const learning=new Set(shard('japanese-learning.json').filter(n=>n.exampleTranslations.length).map(key));
for(let bucket=0;bucket<32;bucket++){
 const file='expression-examples/'+bucket+'.json';
 const rows=shard(file);
 for(const r of rows){
  assert.deepEqual(r,expected.get(key(r)));
  assert.ok(!seen.has(key(r)));
  seen.add(key(r));
 }
 for(let n=bucket;n<1024;n+=32){
  for(const entry of shard('entries/'+n+'.json')){
   if(!listed.has(entry.id))continue;
   listed.delete(entry.id);
   const detail=await attachExpressions(meta,entry,'audit',async path=>{
    assert.equal(path,file);
    return rows;
   });
   assert.ok(!detail.expressionError);
   if(detail.expressionExamples?.length)entries++;
   const ids=readableSenses(detail,'ja').readable.map(s=>s.id);
   for(const lang of ['zh','en'])assert.deepEqual(readableSenses(detail,lang).readable.map(s=>s.id),ids);
   let pos=[];
   for(const sense of entry.senses){
    if(sense.pos.length)pos=sense.pos;
    const k=entry.id+'/'+sense.id;
    const display=expressionForSense(detail,sense);
    if(!ids.includes(sense.id)){assert.equal(display,undefined);continue}
    visible++;
    if(display){
     assert.deepEqual(display,expected.get(k));
     assert.equal(display.reviewStatus,'unreviewed');
     assert.ok(!entry.examples?.some(x=>x.sense===sense.id));
     assert.ok(!learning.has(k));
     pairs++;
     if(display.caution)cautions++;
     if(!pos.includes('exp'))other++;
    }else if(entry.examples?.some(x=>x.sense===sense.id&&x.ja.trim()))core++;
    else if(learning.has(k))project++;
    else throw Error('Missing expression example for '+k);
   }
  }
 }
}
assert.equal(listed.size,0);
assert.equal(seen.size,expected.size);
assert.deepEqual({pairs,cautions,visible,other,core,project},{pairs:12019,cautions:57,visible:15137,other:130,core:3007,project:111});
const report={version:meta.version,snapshot:meta.snapshot,inventorySha256:hash(inventory),entriesWithAddedPairs:entries,
 visibleSenses:visible,coreSenses:core,existingProjectSenses:project,addedPairs:pairs,otherPosPairs:other,cautions};
writeFileSync(out,JSON.stringify(report,null,2)+'\n');
console.log(report);

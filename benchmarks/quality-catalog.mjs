/** Reproduce the evidence partition using the actual display selector.
 * Only aggregate counts and fingerprints leave this process. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {attachJapanese} from '../web/src/japanese-definitions.ts';
import {attachJapaneseLearning} from '../web/src/japanese-learning.ts';
import {displayExamples} from '../web/src/context-examples.ts';
import {validateJapaneseSources} from '../web/public/sdk/v1/client.mjs';

const [root,out]=process.argv.slice(2);
if(!out)throw Error('Usage: quality-catalog.mjs CATALOG OUTPUT_JSON');
const hash=b=>createHash('sha256').update(b).digest('hex');
const bytes=readFileSync(resolve(root,'catalog-integrity.json'));
const {files}=JSON.parse(bytes);
function read(path){
 const buffer=readFileSync(resolve(root,path));
 assert.deepEqual(files[path],{bytes:buffer.length,sha256:hash(buffer)});
 return JSON.parse(buffer);
}
const manifest=read('manifest.json'),get=path=>read(manifest.version+'/'+path);
const sources=get('japanese/sources.json');validateJapaneseSources(sources);
const notes=new Map();
for(const n of get('japanese-learning.json')){
 if(!notes.has(n.id))notes.set(n.id,[]);
 notes.get(n.id).push(n);
}
const empty=()=>({entries:0,readable:0,coreOnly:0,both:0,projectOnly:0,missing:0,
 projectExamples:0,exactPairs:0,excludedBroaderPairs:0});
const counts={all:empty()},levels=new Map();
for(const l of ['N5','N4','N3','N2','N1']){
 counts[l]=empty();
 for(const [id] of get('levels/'+l+'.json')){assert.ok(!levels.has(id));levels.set(id,l)}
}
for(let bucket=0;bucket<256;bucket++){
 const ja=new Map(get('japanese/entries/'+bucket+'.json').map(x=>[x.id,x.definitions]));
 for(let i=bucket;i<1024;i+=256)for(const core of get('entries/'+i+'.json')){
  const level=levels.get(core.id);
  if(!level)continue;
  const add=(key,n=1)=>{counts[level][key]+=n;counts.all[key]+=n};
  add('entries');
  const parent=await attachJapanese(core,{definitions:ja.get(core.id)??[],sources});
  const entry=await attachJapaneseLearning(parent,notes.get(core.id)??[]);
  assert.notEqual(entry.japaneseStatus,'error');assert.notEqual(entry.japaneseLearningStatus,'error');
  const original=new Set((core.examples??[]).map(e=>e.sense));
  const bound=new Map((notes.get(core.id)??[]).filter(n=>n.exampleTranslations.length).map(n=>[n.sense,n]));
  for(const sense of entry.senses){
   const note=bound.get(sense.id);
   if(!sense.glosses.some(g=>g.text.trim())&&!original.has(sense.id)&&!note)continue;
   add('readable');
   let found=false;
   for(const pair of entry.pairs){
    const groups=displayExamples(entry,sense,pair);
    const expected=note?.pairs.some(p=>p.form===pair.form&&p.reading===pair.reading);
    assert.equal(groups.length,expected?1:0,'Unexpected scope for '+entry.id+'/'+sense.id);
    if(!expected){
     if(note&&entry.japaneseDefinitions.some(d=>d.key===note.definitionKey&&
       d.pairs.some(p=>p.form===pair.form&&p.reading===pair.reading)))add('excludedBroaderPairs');
     continue;
    }
    assert.deepEqual(groups[0].examples,note.exampleTranslations);
    assert.equal(groups[0].noteHash,note.contentHash);assert.equal(groups[0].reviewed,false);
    add('exactPairs');found=true;
   }
   assert.equal(found,!!note);
   if(found)add('projectExamples',note.exampleTranslations.length);
   add(original.has(sense.id)?found?'both':'coreOnly':found?'projectOnly':'missing');
  }
  levels.delete(core.id);
 }
}
assert.equal(levels.size,0);assert.equal(counts.all.entries,manifest.levelCount);
const report={catalog:manifest.version,snapshot:manifest.snapshot,inventorySha256:hash(bytes),counts};
writeFileSync(out,JSON.stringify(report,null,2)+'\n');
console.log(counts.all);

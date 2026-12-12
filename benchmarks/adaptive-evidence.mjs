/** Build course-bound review proofs and a small fixed placement exercise.
 * Inputs are public, never derived from browser history. JMdict and community
 * level data retain the source attribution of the sealed catalog. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {norm} from '../web/src/catalog.ts';
import {signature} from '../web/src/entry-signature.ts';
import {courseFor,lessonPair} from '../web/src/learning-path.ts';
import {applies} from '../web/src/study-meaning.ts';
import {levels,question} from '../web/src/practice.ts';

const [root,output]=process.argv.slice(2);
if(!output)throw Error('Usage: adaptive-evidence.mjs CATALOG OUTPUT_JSON');
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const {files}=JSON.parse(readFileSync(resolve(root,'catalog-integrity.json')));
function read(path){
 const raw=readFileSync(resolve(root,path));
 assert.deepEqual(files[path],{bytes:raw.length,sha256:hash(raw)});
 return JSON.parse(raw);
}
const {version,snapshot,mode,levelCount}=read('manifest.json');
assert.equal(mode,'public');assert.match(version,/^[a-f0-9]{20}$/);
const catalog=name=>read(version+'/'+name+'.json');
const courses=await Promise.all(levels.map(l=>courseFor(snapshot,l,catalog('levels/'+l))));
const words=courses.flatMap(c=>c.lessons.flatMap(l=>l.words));
const ids=new Set(words.map(w=>w.id)),entries=new Map();
const readings=new Map(words.map(w=>[norm(w.form),new Set()]));
for(let i=0;i<1024;i++)for(const entry of catalog('entries/'+i)){
 if(ids.has(entry.id)){
  assert.equal(entry.id%1024,i);assert.ok(!entries.has(entry.id));entries.set(entry.id,entry);
 }
 for(const p of entry.pairs)readings.get(norm(p.form))?.add(norm(p.reading));
}
assert.equal(entries.size,levelCount);
const pages=[];
for(const {level,key,lessons} of courses){
 const aliases={},proofs=[],pool=[];
 for(const lesson of lessons){
  const hashes=[];
  for(const hit of lesson.words){
   const entry=entries.get(hit.id),pair=lessonPair(entry,hit);
   assert.ok(pair&&entry.levels.some(l=>l.level===level)&&entry.senses.some(s=>applies(s,pair)));
   if(pair.reading!==hit.reading)aliases[hit.id]=pair.reading;
   // SHA-256 in lesson order, with no visible track of the user's study choices.
   hashes.push(Buffer.from(await signature(entry),'hex').toString('base64'));
   pool.push({id:hit.id,...pair});
  }
  proofs.push(hashes);
 }
 const eligible=pool.filter(p=>p.form.length>1&&/\p{Script=Han}/u.test(p.form)&&
  /^[ぁ-ゖー]{2,7}$/u.test(p.reading)&&readings.get(norm(p.form)).size===1&&
  entries.get(p.id).senses.some(s=>applies(s,p)&&!s.notes.includes('&uk;')));
 // Use exactly three distinct candidates before calling the normal reading
 // guard. Sorting its output gives identical options regardless of shuffle.
 const questions=[];
 const slots=[0,1,2,3].sort((a,b)=>hash(level+a)<hash(level+b)?-1:1);
 for(let i=0;i<4;i++){
  const p=eligible[Math.floor((i+.5)*eligible.length/4)],entry=entries.get(p.id);
  const excluded=new Set(entry.readings.map(norm));
  const tail=p.form.match(/[ぁ-ゖ]+$/u)?.[0];
  const rank=x=>Math.abs(p.reading.length-x.reading.length)*3+
   (tail&&!x.reading.endsWith(tail)?4:0)+Number(x.reading[0]!==p.reading[0]);
  const others=eligible.filter(x=>x.form!==p.form&&!excluded.has(norm(x.reading)))
   .map(x=>({x,score:rank(x),tie:hash(p.id+'/'+x.id)}))
   .sort((a,b)=>a.score-b.score||(a.tie<b.tie?-1:1))
   .map(r=>r.x).filter(x=>!excluded.has(norm(x.reading))&&excluded.add(norm(x.reading))).slice(0,3);
  const q=question('reading',entry,p,others);
  assert.ok(q&&q.choices.length===4);
  const choices=q.choices.filter(v=>v!==q.answer).sort();
  choices.splice(slots[i],0,q.answer);
  questions.push({form:p.form,answer:q.answer,choices});
 }
 assert.equal(new Set(questions.map(q=>q.form)).size,4);
 pages.push(JSON.stringify({level,key,aliases,questions}).slice(0,-1)+',"proofs":[\n'+proofs.map(a=>JSON.stringify(a)).join(',\n')+']}');
 console.log(level,proofs.flat().length,questions.map(q=>q.form+' '+q.answer).join(', '));
}
writeFileSync(output,'[\n'+pages.join(',\n')+'\n]\n');

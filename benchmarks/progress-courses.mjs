/** Include the five public word lists in the offline learning UI. Restore
 * never needs to request a shard by a key or level from an imported file.
 * JMdict / community levels retain the public catalog's attribution. */
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {courseFor,courseProof,lessonSize} from '../web/src/learning-path.ts';

const [directory,output]=process.argv.slice(2);
if(!output)throw Error('Usage: progress-courses.mjs CATALOG OUTPUT_JSON');
const {files}=JSON.parse(readFileSync(resolve(directory,'catalog-integrity.json')));
function read(path){
 const raw=readFileSync(resolve(directory,path));
 assert.equal(raw.length,files[path].bytes);
 assert.equal(createHash('sha256').update(raw).digest('hex'),files[path].sha256);
 return JSON.parse(raw);
}
const {version,mode,snapshot}=read('manifest.json');
assert.equal(mode,'public');
assert.match(version,/^[a-f0-9]{20}$/);
const profiles=[];
for(const level of ['N5','N4','N3','N2','N1']){
 const course=await courseFor(snapshot,level,read(version+'/levels/'+level+'.json'));
 const {rows,...info}=courseProof(course);
 profiles.push(JSON.stringify(info).slice(0,-1)+',"rows":[\n'+
  course.lessons.map(l=>rows.slice((l.number-1)*lessonSize,l.number*lessonSize).map(r=>JSON.stringify(r)).join(',')).join(',\n')+']}');
 console.log(level,course.key,course.total);
}
writeFileSync(output,'[\n'+profiles.join(',\n')+'\n]\n');

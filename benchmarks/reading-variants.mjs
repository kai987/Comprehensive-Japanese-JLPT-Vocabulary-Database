/** Build the app's offline reading exclusions from the sealed public search pairs.
 * Regenerate with Node 24 from the repository root when the source changes.
 * JMdict-derived data, same attribution and license as the public catalog.
 */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {norm} from '../web/src/catalog.ts';

const [directory,output]=process.argv.slice(2);
if(!output)throw Error('Usage: reading-variants.mjs CATALOG OUTPUT_JSON');
const {files}=JSON.parse(readFileSync(resolve(directory,'catalog-integrity.json')));
function read(path){
 const bytes=readFileSync(resolve(directory,path));
 assert.equal(bytes.length,files[path].bytes);
 assert.equal(createHash('sha256').update(bytes).digest('hex'),files[path].sha256);
 return JSON.parse(bytes);
}
const {version,mode}=read('manifest.json');
assert.equal(mode,'public');
assert.match(version,/^[a-f0-9]{20}$/);
const rows=[];
for(let i=0;i<256;i++){
 // Equal normalized spellings share a bucket. Include every entry before
 // filtering to spellings used at a level, even when the other entry has no level.
 const bucket=new Map(),graded=new Set();
 for(const [key,,form,reading,,level] of read(version+'/search/'+i+'.json')){
  if(key!==norm(form)||!/\p{Script=Han}/u.test(key))continue;
  assert.equal(key.codePointAt(0)%256,i);
  if(!bucket.has(key))bucket.set(key,new Set());
  bucket.get(key).add(norm(reading));
  if(level)graded.add(key);
 }
 for(const key of graded){
  const readings=bucket.get(key);
  if(readings.size>1)rows.push([key,...[...readings].sort()]);
 }
}
rows.sort(([a],[b])=>a<b?-1:a>b?1:0);
writeFileSync(output,'[\n'+rows.map(row=>JSON.stringify(row)).join(',\n')+'\n]\n');
console.log(rows.length+' spellings with multiple readings');

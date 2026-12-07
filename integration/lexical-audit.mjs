import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {normalize} from '../web/public/sdk/v1/client.mjs';
import {resolveLexical,LEXICAL_VERSION} from '../web/public/sdk/v1/lexical.mjs';
import {localClient} from './registry.mjs';

const [dir,catalog]=process.argv.slice(2);
if(!dir||!catalog)throw Error('Usage: node integration/lexical-audit.mjs registry-directory public-catalog');
const r=JSON.parse(await readFile(join(dir,'registry.json'),'utf8'));
const snapshot=await localClient(catalog).openSnapshot();
assert.equal(r.summary.catalog.snapshot,snapshot.metadata.snapshot);
assert.equal(r.summary.catalog.version,snapshot.metadata.version);
const original=JSON.stringify(r.occurrences);
assert.equal(r.occurrences.length,4125);
const baseline={matched:2743,ambiguous:25,missing:1357};
for(const [k,v] of Object.entries(baseline))assert.equal(r.occurrences.filter(x=>x.status===k).length,v);
const groups=new Map();
for(const x of r.occurrences.filter(x=>x.status==='missing')){
 const key=JSON.stringify([normalize(x.word),normalize(x.reading)]);
 if(!groups.has(key))groups.set(key,[]);
 groups.get(key).push(x);
}
assert.equal(groups.size,269);
const details=[],byProject={'it-daily':{},n1:{}},counts={};
const add=(o,k,n=1)=>o[k]=(o[k]??0)+n;
for(const [key,rows] of groups){
 const [word,reading]=JSON.parse(key);
 const result=await resolveLexical(snapshot,{word,reading});
 assert.equal(result.exact.status,'missing','Exact baseline changed: '+key);
 const record={word,reading,status:result.status,candidates:result.candidates,occurrences:rows.map(x=>x.occurrenceKey)};
 details.push(record);
 add(counts,result.status,rows.length);
 for(const row of rows)add(byProject[row.project],result.status);
}
assert.equal(JSON.stringify(r.occurrences),original);
const distinct={};for(const d of details)add(distinct,d.status);
assert.equal(counts.morphology,1261);assert.equal(distinct.morphology,204);
assert.equal(counts.missing,96);assert.equal(distinct.missing,65);
const summary={version:LEXICAL_VERSION,baseline,missingRecords:1357,missingPairs:269,counts,distinct,byProject,unchangedOriginalOccurrences:4125,limitation:'Candidate lexical relation only; does not change exact-match baseline, contextual sense, original ID or reading.'};
await writeFile(join(dir,'lexical-audit.json'),JSON.stringify({summary,details},null,2)+'\n');
console.log(JSON.stringify(summary,null,2));

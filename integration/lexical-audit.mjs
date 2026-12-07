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
 // Reading adaptation requires per-occurrence provenance. The frozen group is
 // eligible only when all occurrence contexts agree; no inferred audio rewrite.
 let context={};
 if(rows.every(x=>x.scope==='reading')){
  const parsed=rows.map(x=>JSON.parse(x.id));
  assert.ok(parsed.every(p=>p.length===3&&normalize(p[1])===word&&normalize(p[2])===reading));
  const surfaces=new Set(parsed.map(p=>p[0]));
  if(surfaces.size===1)context={readingRole:'surface',surfaceForm:parsed[0][0]};
 }else if(rows.every(x=>x.scope!=='reading'))context={readingRole:'lemma'};
 const result=await resolveLexical(snapshot,{word,reading},context);
 assert.equal(result.exact.status,'missing','Exact baseline changed: '+key);
 const record={word,reading,context,status:result.status,candidates:result.candidates,...(result.extension?{extension:result.extension}:{}),occurrences:rows.map(x=>x.occurrenceKey)};
 details.push(record);
 add(counts,result.status,rows.length);
 for(const row of rows)add(byProject[row.project],result.status);
}
assert.equal(JSON.stringify(r.occurrences),original);
const distinct={};for(const d of details)add(distinct,d.status);
assert.equal(counts.morphology,1261);assert.equal(distinct.morphology,204);
assert.equal(counts['reading-adapted'],33);assert.equal(distinct['reading-adapted'],26);
assert.equal(counts.extension,63);assert.equal(distinct.extension,39);
assert.equal(counts.missing??0,0);assert.equal(counts['extension-review']??0,0);
assert.equal(new Set(details.filter(x=>x.extension).map(x=>x.extension.id)).size,39);
assert.ok(details.filter(x=>x.extension).every(x=>x.candidates.length===0&&x.extension.verified));
const summary={version:LEXICAL_VERSION,baseline,missingRecords:1357,missingPairs:269,counts,distinct,byProject,unchangedOriginalOccurrences:4125,limitation:'Candidate lexical relation only; does not change exact-match baseline, contextual sense, original ID or reading.'};
const contexts=new Map(JSON.parse(await readFile(join(dir,'ambiguous-context.json'),'utf8')).map(x=>[x.occurrenceKey,x.context]));
assert.equal(contexts.size,25);
const ambiguityDetails=[],ambiguityByProject={'it-daily':{},n1:{}};
for(const row of r.occurrences.filter(x=>x.status==='ambiguous')){
 const source=contexts.get(row.occurrenceKey);
 assert.ok(source?.example&&source?.meaning&&source?.pos,'Missing original public context '+row.occurrenceKey);
 const occurrence={project:row.project,date:row.date,scope:row.scope,id:row.id,example:source.example};
 const result=await resolveLexical(snapshot,{word:row.word,reading:row.reading},{occurrence});
 assert.equal(result.exact.status,'ambiguous');assert.deepEqual(result.exact.candidates.map(x=>x.id).sort((a,b)=>a-b),row.candidateIds.slice().sort((a,b)=>a-b));
 assert.equal(result.status,'context-candidate','Context review mismatch '+JSON.stringify({occurrence,source}));
 assert.ok(result.reviewed?.supportedPairs.length&&result.reviewed.expectedIds.includes(result.reviewed.selectedId));
 const withoutContext=await resolveLexical(snapshot,{word:row.word,reading:row.reading});
 assert.equal(withoutContext.status,'ambiguous');
 ambiguityDetails.push({occurrenceKey:row.occurrenceKey,word:row.word,reading:row.reading,source,reviewed:result.reviewed,alternatives:row.candidateIds});
 add(ambiguityByProject[row.project],result.status);
}
assert.equal(ambiguityDetails.length,25);
assert.equal(new Set(ambiguityDetails.map(x=>JSON.stringify([x.word,x.reading]))).size,16);
assert.equal(JSON.stringify(r.occurrences),original);
summary.contextReview={records:25,distinct:16,byProject:ambiguityByProject};
summary.dictionaryCandidates=baseline.matched+counts.morphology+counts['reading-adapted']+ambiguityDetails.length;
summary.independentExpressions=counts.extension;
summary.handledRecords=summary.dictionaryCandidates+summary.independentExpressions;
assert.equal(summary.dictionaryCandidates,4062);assert.equal(summary.handledRecords,4125);
await writeFile(join(dir,'lexical-audit.json'),JSON.stringify({summary,details,ambiguityDetails},null,2)+'\n');
console.log(JSON.stringify(summary,null,2));

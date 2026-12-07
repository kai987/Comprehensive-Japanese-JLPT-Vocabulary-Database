import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {performance} from 'node:perf_hooks';
import * as optimized from '../web/public/sdk/v1/client.mjs';
import {resolveLexical} from '../web/public/sdk/v1/lexical.mjs';
const [catalog,artifact,baselinePath,out]=process.argv.slice(2);
if(!out)throw Error('Usage: node benchmarks/sdk-performance.mjs catalog audit-artifact old-sdk-directory output.json');
const baseline=await import(pathToFileURL(resolve(baselinePath,'client.mjs')));
const oldLexical=await import(pathToFileURL(resolve(baselinePath,'lexical.mjs')));
const r=JSON.parse(await readFile(join(artifact,'registry.json'),'utf8'));
const audit=JSON.parse(await readFile(join(artifact,'lexical-audit.json'),'utf8'));
const uniq=new Map();
for(const row of r.occurrences){const q={word:row.word,reading:row.reading};const key=JSON.stringify([baseline.normalize(q.word),baseline.normalize(q.reading)]);if(!uniq.has(key))uniq.set(key,q)}
const queries=[...uniq.values()];
assert.equal(r.occurrences.length,4125);assert.equal(queries.length,1515);
const references=Object.values(r.references).sort((a,b)=>a.ent_seq%1024-b.ent_seq%1024||a.ent_seq-b.ent_seq);
const contexts=audit.ambiguityDetails.map(x=>({q:{word:x.word,reading:x.reading},context:{occurrence:x.reviewed.occurrence}}));
const cases=[...audit.details.map(x=>({q:{word:x.word,reading:x.reading},context:x.context})),...contexts];assert.equal(cases.length,294);
const grouped=new Map();for(const q of queries){const bucket=baseline.normalize(q.word).codePointAt(0)%256;if(!grouped.has(bucket))grouped.set(bucket,[]);grouped.get(bucket).push(q)}
const warm=[...grouped.values()].sort((a,b)=>b.length-a.length)[0].slice(0,20);
const timings={baseline:[],optimized:[]};
async function open(mod){
 const metrics={requests:0,bytes:0};
 const client=mod.createVocabularyClient({baseUrl:'https://local-catalog.invalid/',cacheEntries:12,fetchImpl:async input=>{
  const path=new URL(String(input)).pathname.slice('/data/'.length);metrics.requests++;
  try{const b=await readFile(join(catalog,path));metrics.bytes+=b.length;return new Response(b)}catch(e){if(e.code==='ENOENT')return new Response('',{status:404});throw e}
 }});
 const s=await client.openSnapshot();assert.equal(s.metadata.snapshot,r.summary.catalog.snapshot);assert.equal(s.metadata.version,r.summary.catalog.version);
 return {s,metrics}
}
async function workload(mod,lexical,check){
 const {s,metrics}=await open(mod),values=[],times={};
 async function measure(name,fn){const a=performance.now(),req=metrics.requests,bytes=metrics.bytes;const v=await fn();times[name]={ms:Math.round((performance.now()-a)*100)/100,requests:metrics.requests-req,bytes:metrics.bytes-bytes};return v}
 const batch=await measure('batch',async()=>{const res=[];for(let i=0;i<queries.length;i+=200)res.push(...await s.lookupMany(queries.slice(i,i+200)));return res});
 // Use the same first read and warm repeat workload for both versions.
 for(const q of warm)await s.lookup(q);
 const warmResult=await measure('warm',async()=>{const res=[];for(let i=0;i<10;i++)for(const q of warm)res.push(await s.lookup(q));return res});
 const refs=await measure('references',async()=>{const res=[];for(const ref of references)res.push(await s.makeReference(ref.ent_seq,ref.form,ref.reading));return res});
 const lex=await measure('lexical',async()=>{const res=[];for(const c of cases)res.push(await lexical(s,c.q,c.context));return res});
 assert.deepEqual(refs,references,'reference identity/fingerprint drift from frozen registry');
 assert.equal(times.warm.requests,0);
 if(check)values.push(batch,warmResult,refs,lex);
 return {times,values}
}
let expected;
for(let i=0;i<3;i++){
 for(const name of i%2?['optimized','baseline']:['baseline','optimized']){
  const res=await workload(name==='baseline'?baseline:optimized,name==='baseline'?oldLexical.resolveLexical:resolveLexical,i===0);
  timings[name].push(res.times);
  if(i===0){if(name==='baseline')expected=res.values;else assert.deepEqual(res.values,expected,'Exact, warm, identity or lexical results differ')}
 }
}
const median=xs=>xs.slice().sort((a,b)=>a-b)[Math.floor(xs.length/2)];
const summary={schema:1,source:{snapshot:r.summary.catalog.snapshot,version:r.summary.catalog.version},occurrences:4125,distinctQueries:queries.length,referenceChecks:references.length,lexicalCases:cases.length,repetitions:3,matchedOutputs:true,environment:{node:process.version,platform:process.platform,arch:process.arch},metrics:{}};
for(const name of ['batch','warm','references','lexical']){
 summary.metrics[name]={};
 for(const variant of ['baseline','optimized']){
  const runs=timings[variant].map(x=>x[name]);summary.metrics[name][variant]={medianMs:median(runs.map(x=>x.ms)),requests:runs[0].requests,bytes:runs[0].bytes,allMs:runs.map(x=>x.ms)}
 }
}
assert.ok(summary.metrics.batch.optimized.requests<=summary.metrics.batch.baseline.requests);
await writeFile(out,JSON.stringify(summary,null,2)+'\n');console.log(JSON.stringify(summary,null,2));

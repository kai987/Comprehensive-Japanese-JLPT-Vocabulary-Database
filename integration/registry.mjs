/** Cross-project lexical association. Never rewrites lesson IDs or infers a contextual sense. */
import {normalize,referenceKey,createVocabularyClient} from '../web/public/sdk/v1/client.mjs';
import {readFile} from 'node:fs/promises';
import {resolve,relative} from 'node:path';
export const PROJECTS=['it-daily','n1'];
const validDate=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&!Number.isNaN(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const identity=x=>JSON.stringify([x.project,x.scope,x.date,x.id]);
export function sourceLink(x){
 if(!PROJECTS.includes(x.project)||!validDate(x.date))throw Error('Invalid source');
 return x.project==='it-daily'
  ?'https://kai987.github.io/japan-it-ai-daily/ja/'+(x.scope==='reading'?'daily/':'japanese/')+x.date+'/'
  :'https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/?'+new URLSearchParams({date:x.date,section:'vocabulary'});
}
export function itOccurrences(archive,includeContext=false){
 const out=[];
 for(const [date,day] of Object.entries(archive.lessons)){
  for(const [scope,rows] of [['new',day.zh.vocabulary],['review',day.zh.reviewVocabulary],['reading',day.zh.readingVocabulary]]){
   for(const c of rows??[]){
    const id=scope==='reading'?JSON.stringify([c.form,c.term,c.reading]):c.identity;
    out.push({project:'it-daily',scope,date,id,word:c.term,reading:c.reading??'',level:c.level??null,...(includeContext?{context:{example:c.exampleJa??'',meaning:c.meaningZh??c.meaning??'',pos:c.partOfSpeech??''}}:{})});
   }
  }
 }
 return out;
}
export function n1Occurrences(lessons,includeContext=false){
 return lessons.flatMap(lesson=>lesson.vocabulary.map(c=>({project:'n1',scope:c.studyKind??'lesson',date:lesson.date,id:c.id,word:c.word,reading:c.reading??'',level:c.jlpt??null,...(includeContext?{context:{example:c.example??'',meaning:c.meaning??'',pos:c.partOfSpeech??''}}:{})})));
}
function validate(x){
 if(!PROJECTS.includes(x.project)||!validDate(x.date)||typeof x.scope!=='string'||!x.scope||typeof x.id!=='string'||!x.id||typeof x.word!=='string'||typeof x.reading!=='string')throw Error('Invalid occurrence');
}
export function localClient(directory){
 const root=resolve(directory);
 return createVocabularyClient({baseUrl:'https://local-catalog.invalid/',cacheEntries:32,fetchImpl:async input=>{
  const url=new URL(String(input));if(url.origin!=='https://local-catalog.invalid'||!url.pathname.startsWith('/data/'))throw Error('Unexpected local request');
  const path=resolve(root,url.pathname.slice(6)),rel=relative(root,path);
  if(!rel||rel.startsWith('..')||!path.endsWith('.json'))throw Error('Invalid local catalog path');
  try{return new Response(await readFile(path))}catch(e){if(e.code==='ENOENT')return new Response('',{status:404});throw e}
 }});
}
const increment=(o,k)=>{o[k]=(o[k]??0)+1};
export async function buildRegistry(input,snapshot,sources={}){
 if(!Array.isArray(input)||!input.length||input.length>20000)throw Error('Invalid occurrence set');
 const queries=new Map(),occurrences=[],seen=new Set();
 for(const x of input){
  validate(x);const id=identity(x);
  if(seen.has(id))throw Error('Duplicate source occurrence '+id);seen.add(id);
  const word=normalize(x.word),reading=normalize(x.reading),key=JSON.stringify([word,reading]);
  const item={...x,occurrenceKey:id,url:sourceLink(x),queryKey:key};
  if(!word||word.length>100||reading.length>100)item.status='invalid-query';
  else if(!reading)item.status='missing-reading';
  else if(!queries.has(key))queries.set(key,{word,reading});
  occurrences.push(item);
 }
 const sorted=[...queries].sort((a,b)=>(a[1].word.codePointAt(0)%256)-(b[1].word.codePointAt(0)%256)||a[0].localeCompare(b[0]));
 const matches=new Map(),toBind=[];
 for(let i=0;i<sorted.length;i+=200){
  const chunk=sorted.slice(i,i+200),answers=await snapshot.lookupMany(chunk.map(x=>x[1]));
  if(answers.length!==chunk.length)throw Error('Incomplete lookup batch');
  for(let j=0;j<answers.length;j++){
   const [key,q]=chunk[j],a=answers[j];
   if(a.snapshot!==snapshot.metadata.snapshot||a.version!==snapshot.metadata.version)throw Error('Mixed dictionary snapshots');
   const result={status:a.status,candidateIds:a.candidates.map(c=>c.id)};
   if(a.status==='matched'){
    const c=a.candidates[0],pairs=c.pairs.filter(p=>normalize(p.form)===q.word&&normalize(p.reading)===q.reading);
    if(!pairs.length)throw Error('Exact lookup did not provide a compatible pair');
    const pair=pairs.find(p=>p.form===q.word&&p.reading===q.reading)??pairs[0];
    toBind.push({key,id:c.id,pair});
   }
   matches.set(key,result);
  }
 }
 // The entry bucket ordering avoids repeated loading of the same verified JSON.
 toBind.sort((a,b)=>a.id%1024-b.id%1024||a.id-b.id);
 const refs=new Map();
 for(const {key,id,pair} of toBind){
  const rk=referenceKey(id,pair.form,pair.reading);
  if(!refs.has(rk))refs.set(rk,await snapshot.makeReference(id,pair.form,pair.reading));
  matches.get(key).referenceKey=rk;
 }
 const groups=new Map(),entryGroups=new Map();
 const byProject=Object.fromEntries(PROJECTS.map(p=>[p,{total:0,matched:0,ambiguous:0,missing:0,'invalid-query':0,'missing-reading':0}]));
 for(const item of occurrences){
  if(!item.status)Object.assign(item,matches.get(item.queryKey));
  delete item.queryKey;
  const stats=byProject[item.project];stats.total++;increment(stats,item.status);
  if(item.referenceKey){
   const k=item.referenceKey,ref=refs.get(k);
   if(!groups.has(k))groups.set(k,[]);
   groups.get(k).push(item.occurrenceKey);
   if(!entryGroups.has(ref.ent_seq))entryGroups.set(ref.ent_seq,new Set());
   entryGroups.get(ref.ent_seq).add(k);
  }
 }
 const sourceMap=new Map(occurrences.map(x=>[x.occurrenceKey,x]));
 const linked=[...groups].filter(([,ids])=>new Set(ids.map(k=>sourceMap.get(k).project)).size>1).length;
 const relatedEntries=[...entryGroups].filter(([,keys])=>new Set([...keys].flatMap(k=>groups.get(k).map(id=>sourceMap.get(id).project))).size>1).length;
 const catalog={snapshot:snapshot.metadata.snapshot,version:snapshot.metadata.version,created:snapshot.metadata.created,credits:snapshot.metadata.credits,license:snapshot.metadata.license};
 const summary={schema:1,catalog,sources,counts:byProject,totalOccurrences:occurrences.length,uniqueExactQueries:queries.size,uniqueReferences:refs.size,uniqueEntryIds:entryGroups.size,sharedExactReferences:linked,sharedEntryIds:relatedEntries,
  limitation:'Candidate identity, not contextual sense; same ent_seq with different form/reading is related but not merged. Includes public structured daily vocab only; excludes private progress, personal notebook, raw exam and restricted corpus data.'};
 return {schema:1,summary,occurrences,references:Object.fromEntries(refs),groups:Object.fromEntries(groups),entryGroups:Object.fromEntries([...entryGroups].map(([id,keys])=>[id,[...keys]]))};
}
export function relatedOccurrences(registry,ref){
 if(ref.snapshot!==registry.summary.catalog.snapshot||ref.version!==registry.summary.catalog.version)return {status:'needs-refresh',items:[]};
 const key=referenceKey(ref.ent_seq,ref.form,ref.reading),stored=registry.references[key];
 if(!stored||stored.fingerprint!==ref.fingerprint)return {status:'unresolved',items:[]};
 const ids=new Set(registry.groups[key]??[]);
 return {status:'matched',items:registry.occurrences.filter(x=>ids.has(x.occurrenceKey))};
}

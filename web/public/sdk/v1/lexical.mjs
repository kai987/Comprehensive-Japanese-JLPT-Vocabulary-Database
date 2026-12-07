/** Additive lexical association: exact lookup stays authoritative. */
import {normalize,referenceKey} from './client.mjs';
import {EXTENSIONS,EXTENSION_SOURCE} from './extension-data.mjs';
import {CONTEXT_REVIEWS,CONTEXT_SOURCE} from './context-data.mjs';
export const LEXICAL_VERSION='1.8.9';
const valid=(s)=>typeof s==='string'&&s.length>0&&s.length<=100;
const rules=[
 {id:'suru',suffix:'する',replace:'',pos:['vs'],relation:'suru-stem'},
 {id:'adj-na',suffix:'な',replace:'',pos:['adj-na'],relation:'na-adnominal'},
 {id:'adj-ni',suffix:'に',replace:'',pos:['adj-na'],relation:'na-adverbial'},
 {id:'adv-to',suffix:'と',replace:'',pos:['adv-to'],relation:'to-adverb'},
 {id:'adj-i-ku',suffix:'く',replace:'い',pos:['adj-i','adj-ix'],relation:'i-adjective-continuative'}
];
export function applicableSenses(entry,pair,required=[]){
 return entry.senses.filter(s=>['stagk','stagr'].every(type=>{
  const allowed=s.restrictions.filter(r=>r.type===type);
  return !allowed.length||allowed.some(r=>r.value===(type==='stagk'?pair.form:pair.reading));
 })&&(!required.length||required.some(p=>s.pos.includes(p))));
}
export async function candidatesFor(snapshot,form,reading,required,relation){
 const hit=await snapshot.lookup({word:form,reading});
 const found=new Map();
 for(const c of hit.candidates){
  const e=await snapshot.getEntry(c.id);
  if(!e)throw Error('Indexed entry missing: '+c.id);
  for(const pair of c.pairs){
   if(normalize(pair.form)!==normalize(form)||normalize(pair.reading)!==normalize(reading))continue;
   if(!e.pairs.some(p=>p.form===pair.form&&p.reading===pair.reading))throw Error('Indexed pair missing: '+c.id);
   const senses=applicableSenses(e,pair,required);
   if(!senses.length)continue;
   const key=referenceKey(c.id,pair.form,pair.reading);
   const prior=found.get(key);
   if(prior){
    prior.supportSenseIds=[...new Set([...prior.supportSenseIds,...senses.map(s=>s.id)])].sort((a,b)=>a-b);
   }else{
    found.set(key,{id:c.id,form:pair.form,reading:pair.reading,relation,requiredPos:[...required],supportSenseIds:senses.map(s=>s.id),pos:[...new Set(senses.flatMap(s=>s.pos))].sort()});
   }
  }
 }
 return [...found.values()];
}
export async function strictMorphology(snapshot,query){
 if(!valid(query.word)||!valid(query.reading))return [];
 const w=normalize(query.word),r=normalize(query.reading),out=new Map();
 for(const rule of rules){
  const n=rule.suffix.length;
  if(w.length<=n||r.length<=n||!w.endsWith(rule.suffix)||!r.endsWith(rule.suffix))continue;
  const candidates=await candidatesFor(snapshot,w.slice(0,-n)+rule.replace,r.slice(0,-n)+rule.replace,rule.pos,rule.relation);
  for(const c of candidates){
   const key=referenceKey(c.id,c.form,c.reading);
   if(!out.has(key))out.set(key,c);
  }
 }
 return [...out.values()];
}

// Only structured authored evidence enables reading adaptation. A user's arbitrary
// search does not imply that their reading is wrong.
const suruForms=['する','し','して','した','される','しない',''];
const verbForms=[
 {end:'す',pos:['v5s'],forms:['された','します']},
 {end:'く',pos:['v5k'],forms:['かれる','いた']},
 {end:'む',pos:['v5m'],forms:['み','みます','みました']},
 {end:'る',pos:['v1'],forms:['','ず']}
];
function removeSuffix(s,suffix){return suffix?s.slice(0,-suffix.length):s}
export async function readingCandidates(snapshot,query,context={}){
 const w=normalize(query.word),r=normalize(query.reading??'');
 if(!w||!r)return [];
 const out=new Map();
 async function add(form,reading,required,relation,lemmaReading,surfaceForm=null){
  if(!form||!reading)return;
  for(const c of await candidatesFor(snapshot,form,reading,required,relation)){
   const key=referenceKey(c.id,c.form,c.reading);
   out.set(key,{...c,readingEvidence:{originalReading:query.reading,lemmaReading,surfaceReading:context.readingRole==='surface'?query.reading:null,surfaceForm,readingRole:context.readingRole,dictionaryReading:c.reading}});
  }
 }
 if(context.readingRole==='lemma'&&w.endsWith('する')&&!r.endsWith('する')){
  await add(w.slice(0,-2),r,['vs'],'suru-stem-reading',r+'する');
 }
 if(context.readingRole==='surface'&&valid(context.surfaceForm)){
  const obs=normalize(context.surfaceForm);
  if(obs===w)return [];
  if(w.endsWith('する')){
   const stem=w.slice(0,-2);
   for(const suffix of suruForms)if(obs===stem+suffix&&r.endsWith(suffix)){
    const base=removeSuffix(r,suffix);
    await add(stem,base,['vs'],'suru-observed-form',base+'する',context.surfaceForm);
   }
  }
  // Narrow, explicit historical postposition: the source declares the lemma
  // as 上書き and the observed surface as 上書き後. Do not merge the compound.
  if(w==='上書き'&&obs==='上書き後'&&r==='うわがきご')
   await add(w,'うわがき',['n','vs'],'context-base-after','うわがき',context.surfaceForm);
  for(const rule of verbForms){
   if(!w.endsWith(rule.end))continue;
   for(const suffix of rule.forms){
    if(obs!==w.slice(0,-1)+suffix||!r.endsWith(suffix))continue;
    const base=removeSuffix(r,suffix)+rule.end;
    await add(w,base,rule.pos,'observed-verb-form',base,context.surfaceForm);
   }
  }
 }
 return [...out.values()];
}


const extensionKey=(w,r)=>JSON.stringify([normalize(w),normalize(r)]);
const extensionIndex=new Map();
for(const x of EXTENSIONS){
 for(const reading of new Set([x.reading,x.lemmaReading??x.reading])){
  const key=extensionKey(x.word,reading);
  if(extensionIndex.has(key))throw Error('Duplicate independent extension: '+key);
  extensionIndex.set(key,x);
 }
}
export async function lookupExtension(snapshot,query){
 const row=extensionIndex.get(extensionKey(query.word,query.reading??''));
 if(!row)return null;
 const components=[];
 for(const c of row.components){
  const actual=await candidatesFor(snapshot,c.form,c.reading,[],'component');
  const ids=[...new Set(actual.map(x=>x.id))].sort((a,b)=>a-b);
  const expected=[...c.ids].sort((a,b)=>a-b);
  components.push({form:c.form,reading:c.reading,expectedIds:expected,candidates:actual,verified:JSON.stringify(ids)===JSON.stringify(expected)});
 }
 const verified=components.every(c=>c.verified)&&!components.some(c=>c.candidates.some(x=>(row.excludedIds??[]).includes(x.id)));
 return {id:row.id,auditId:row.auditId,word:row.word,reading:row.reading,lemmaReading:row.lemmaReading??row.reading,kind:row.kind,note:row.note,excludedIds:row.excludedIds??[],source:EXTENSION_SOURCE,components,verified};
}


const occurrenceKey=x=>JSON.stringify([x.project,x.scope,x.date,x.id]);
const contextIndex=new Map(CONTEXT_REVIEWS.map(x=>[occurrenceKey(x),x]));
if(contextIndex.size!==CONTEXT_REVIEWS.length)throw Error('Duplicate contextual review');
export async function reviewAmbiguity(snapshot,query,exact,occurrence){
 if(!occurrence||snapshot.metadata?.snapshot!==CONTEXT_SOURCE.snapshot||exact.status!=='ambiguous')return null;
 const review=contextIndex.get(occurrenceKey(occurrence));
 if(!review||review.example!==occurrence.example||normalize(review.word)!==normalize(query.word)||normalize(review.reading)!==normalize(query.reading??''))return null;
 const actual=[...new Set(exact.candidates.map(x=>x.id))].sort((a,b)=>a-b);
 if(JSON.stringify(actual)!==JSON.stringify([...review.expectedIds].sort((a,b)=>a-b)))return null;
 const selected=exact.candidates.find(x=>x.id===review.selectedId);
 if(!selected)return null;
 const e=await snapshot.getEntry(selected.id);
 if(!e)throw Error('Missing reviewed entry');
 const supported=[];
 for(const pair of selected.pairs){
  if(normalize(pair.form)!==normalize(query.word)||normalize(pair.reading)!==normalize(query.reading??''))continue;
  if(!e.pairs.some(p=>p.form===pair.form&&p.reading===pair.reading))throw Error('Reviewed pair not in entry');
  const senses=applicableSenses(e,pair,review.requiredPos).filter(s=>s.glosses.some(g=>g.lang==='eng'&&review.glosses.some(x=>g.text.toLowerCase().includes(x.toLowerCase()))));
  if(senses.length)supported.push({form:pair.form,reading:pair.reading,supportSenseIds:senses.map(s=>s.id)});
 }
 if(!supported.length)return null;
 return {selectedId:review.selectedId,expectedIds:actual,reason:review.reason,source:CONTEXT_SOURCE,occurrence:{project:review.project,scope:review.scope,date:review.date,id:review.id,example:review.example},supportedPairs:supported,disposition:'reviewed-context-candidate-not-global-sense'};
}

export async function resolveLexical(snapshot,query,context={}){
 const original={word:query.word,reading:query.reading??''};
 const exact=await snapshot.lookup(original);
 if(exact.status==='ambiguous'){
  const reviewed=await reviewAmbiguity(snapshot,original,exact,context.occurrence);
  return {original,exact,status:reviewed?'context-candidate':'ambiguous',candidates:[],...(reviewed?{reviewed}:{})};
 }
 if(exact.status==='matched')return {original,exact,status:'exact',candidates:[]};
 const candidates=await strictMorphology(snapshot,original);
 if(candidates.length)return {original,exact,status:candidates.length===1?'morphology':'morphology-ambiguous',candidates};
 const adapted=await readingCandidates(snapshot,original,context);
 if(adapted.length)return {original,exact,status:adapted.length===1?'reading-adapted':'reading-ambiguous',candidates:adapted};
 const extension=await lookupExtension(snapshot,original);
 return extension?{original,exact,status:extension.verified?'extension':'extension-review',candidates:[],extension}:{original,exact,status:'missing',candidates:[]};
}

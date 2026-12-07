/** Additive lexical association: exact lookup stays authoritative. */
import {normalize,referenceKey} from './client.mjs';
export const LEXICAL_VERSION='1.8.6';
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
export async function resolveLexical(snapshot,query){
 const original={word:query.word,reading:query.reading??''};
 const exact=await snapshot.lookup(original);
 if(exact.status!=='missing')return {original,exact,status:exact.status==='matched'?'exact':'ambiguous',candidates:[]};
 const candidates=await strictMorphology(snapshot,original);
 return {original,exact,status:candidates.length===1?'morphology':candidates.length?'morphology-ambiguous':'missing',candidates};
}

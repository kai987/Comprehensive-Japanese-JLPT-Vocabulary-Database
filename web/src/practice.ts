import {norm} from './catalog.ts';
import type {Entry,Hit,Sense} from './catalog.ts';
import type {Pair} from './review.ts';
import variants from './reading-variants.json' with {type:'json'};

// Generated from the full catalog by benchmarks/reading-variants.mjs.
// A saved level alone cannot tell us that another entry also reads 朝 as あした.
const readingsByForm=new Map(variants.map(([form,...readings])=>[form,readings]));

export type QuizMode='reading'|'listening'|'sentence'|'exam'|'weak';
type Example=NonNullable<Entry['examples']>[number];
export type Question={
 kind:Exclude<QuizMode,'exam'>;
 entry:Entry;
 pair:Pair;
 answer:string;
 choices:string[];
 example?:Example;
};
export const levels=['N5','N4','N3','N2','N1'] as const;

export function shuffled<T>(items:readonly T[],random=Math.random){
 const copy=items.slice();
 for(let i=copy.length-1;i>0;i--){
  const j=Math.floor(random()*(i+1));
  [copy[i],copy[j]]=[copy[j],copy[i]];
 }
 return copy;
}

function applies(s:Sense,p:Pair){
 return (['stagk','stagr'] as const).every(type=>{
  const restrictions=s.restrictions.filter(r=>r.type===type);
  return !restrictions.length||restrictions.some(r=>r.value===(type==='stagk'?p.form:p.reading));
 })&&s.restrictions.every(r=>r.type==='stagk'||r.type==='stagr');
}
export function usableExamples(e:Entry,pair:Pair){
 return (e.examples??[]).filter(x=>x.target.trim().length>1&&x.ja.length<=140&&
  x.ja.split(x.target).length===2&&e.senses.some(s=>s.id===x.sense&&applies(s,pair)));
}
export function uniqueChoices(answer:string,alternatives:string[],exclude:string[]){
 const seen=new Set([answer,...exclude].map(norm));
 const others:string[]=[];
 // Prefer plausible alternatives from the same level. Shuffle before the
 // stable sort so equal-length choices are not picked in dictionary order.
 const script=(s:string)=>/\p{Script=Han}/u.test(s)?'kanji':/\p{Script=Katakana}/u.test(s)?'katakana':'other';
 const score=(s:string)=>Math.abs(s.length-answer.length)+Number(script(s)!==script(answer))*3;
 for(const value of shuffled(alternatives).sort((a,b)=>score(a)-score(b))){
  const key=norm(value);
  if(key&&!seen.has(key)){
   others.push(value);seen.add(key);
   if(others.length===3)return shuffled([answer,...others]);
  }
 }
 return [];
}

// Keep the exact, sense-eligible pair for grading. Never use another
// reading of the displayed spelling as a wrong choice.
export function question(kind:Question['kind'],e:Entry,pair:Pair,pool:Hit[]):Question|undefined{
 const exact=e.pairs?.some(p=>p.form===pair.form&&p.reading===pair.reading);
 const senses=e.senses.filter(s=>applies(s,pair));
 if(!exact||!senses.length)return;
 const other=pool.filter(h=>h.id!==e.id&&h.form!==pair.form);
 let answer=pair.reading,choices:string[]=[],example:Example|undefined;
 if(kind==='sentence'){
  example=shuffled(usableExamples(e,pair))[0];
  if(!example)return;
  answer=example.target;
  const wrong=other.map(h=>h.form).filter(form=>!example!.ja.includes(form));
  choices=uniqueChoices(answer,wrong,[...e.forms,...e.readings]);
 }else if(kind!=='weak'){
  const exclude=[...e.readings];
  if(kind==='reading'){
   const form=norm(pair.form);
   if(!/\p{Script=Han}/u.test(pair.form)||senses.every(s=>s.notes.includes('&uk;'))||
     e.pairs?.some(p=>norm(p.form)===form&&norm(p.reading)!==norm(pair.reading)))return;
   exclude.push(...(readingsByForm.get(form)??[]));
   // Also honor aliases in a local or newer pool, including readings
   // offered by a second, unrelated spelling in that pool.
   for(const h of pool)if(norm(h.form)===form)exclude.push(h.reading);
  }else if(!/^[ぁ-ゖァ-ヺー]+$/u.test(pair.reading))return;
  choices=uniqueChoices(answer,other.map(h=>h.reading),exclude);
 }
 if(kind!=='weak'&&choices.length!==4)return;
 return {kind,entry:e,pair:{form:pair.form,reading:pair.reading},answer,choices,example};
}

export function mistakeSet(questions:Question[],answers:string[]){
 return questions.filter((q,index)=>q.answer!==answers[index]);
}

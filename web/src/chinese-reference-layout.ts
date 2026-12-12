import type {ChineseReference,Entry,Sense} from './catalog.ts';
import {isChineseCandidate,normalizeChineseEvidence} from './catalog.ts';
import {visibleSupplements} from './chinese-supplement-view.ts';

const dialect=/^&(bra|hob|ksb|ktb|kyb|kyu|nab|osb|rkb|thb|tsb|tsug);$/;
function sameStrings(left:string[],right:string[]){return left.length===right.length&&left.every(value=>right.includes(value))}
function eligibleCandidate(entry:Entry,sense:Sense,reference:ChineseReference){
 const candidate=reference.candidate;
 if(!isChineseCandidate(candidate,reference.status))return false;
 const english=[...new Set(sense.glosses.filter(g=>g.lang==='eng').map(g=>normalizeChineseEvidence(g.text)).filter(Boolean))];
 if(!english.length||sense.notes.some(note=>dialect.test(note))||!candidate.sharedGlosses.every(text=>english.includes(text)))return false;
 if(candidate.method==='spelling_review'){
  if(sense.restrictions.length)return false;
  const actual=sense.glosses.filter(g=>g.lang==='eng').map(g=>JSON.stringify([g.kind??'',normalizeChineseEvidence(g.text)]));
  const target=new Set(actual);
  return actual.length===target.size&&candidate.glossPairs.length===actual.length&&candidate.glossPairs.every(pair=>target.has(JSON.stringify([pair.kind,pair.target])));
 }
 if(['normalized_equal','metadata_review','restricted_exact','notes_equal'].includes(candidate.method)&&!sameStrings(candidate.sharedGlosses,english))return false;
 if(candidate.method==='restricted_exact'){
  const expected=sense.restrictions.map(r=>JSON.stringify([r.type,r.value])),actual=candidate.restrictions.map(r=>JSON.stringify([r.type,r.value]));
  if(actual.length!==expected.length||actual.some((value,i)=>value!==expected[i]))return false;
  const forms=candidate.restrictions.filter(r=>r.type==='stagk').map(r=>r.value),readings=candidate.restrictions.filter(r=>r.type==='stagr').map(r=>r.value);
  if(!candidate.sourcePairs.every(pair=>(!forms.length||forms.includes(pair.form))&&(!readings.length||readings.includes(pair.reading))&&entry.pairs?.some(p=>p.form===pair.form&&p.reading===pair.reading)))return false;
  return forms.every(form=>candidate.sourcePairs.some(p=>p.form===form))&&readings.every(reading=>candidate.sourcePairs.some(p=>p.reading===reading));
 }
 if(sense.restrictions.length)return false;
 if(candidate.method==='notes_equal'){
  const notes=[...new Set(sense.notes.filter(note=>!(note.startsWith('&')&&note.endsWith(';'))).map(normalizeChineseEvidence).filter(Boolean))];
  return sameStrings(candidate.sharedNotes,notes);
 }
 return true;
}

export function chineseCandidateLabel(reference:ChineseReference,t:(label:string)=>string=label=>label){
 const method=reference.candidate?.method;
 const reason=method==='restricted_exact'?'限定用法待审校':method==='notes_equal'?'用法说明一致，待审校':method==='metadata_review'?'英文释义一致，词性／用法标记待审校':method==='spelling_review'?'英文拼写形式对应，待审校':'候选义项，待审校';
 return t('Tomoshi 参考译文')+' · '+(reference.reviewStatus==='ai_revised_unreviewed'?t('AI复核修订，'):'')+t(reason);
}

/** Placement only. Never invent a sense assignment for an unconfirmed reference. */
export function groupChineseReferences(entry:Entry|undefined){
 const bySense=new Map<number,ChineseReference[]>(),unassigned:ChineseReference[]=[];
 if(!entry)return {bySense,unassigned};
 const senses=new Map(entry.senses.map(s=>[s.id,s]));
 const reserved=new Set([...entry.senses.filter(s=>s.glosses.some(g=>g.lang==='zho'&&g.text.trim())).map(s=>s.id),...(entry.translations?.filter(t=>t.glosses.some(g=>g.text.trim())).map(t=>t.master_sense)??[]),...visibleSupplements(entry).keys()]);
 const refs=entry.chineseReferences??[];
 const uses=new Map<number,number>();
 for(const r of refs)if(r.candidate)uses.set(r.candidate.sense,(uses.get(r.candidate.sense)??0)+1);
 for(const r of refs){
  const target=r.candidate?.sense;
  const sense=target===undefined?undefined:senses.get(target);
  if(target===undefined||!sense||reserved.has(target)||uses.get(target)!==1||!eligibleCandidate(entry,sense,r)){unassigned.push(r);continue}
  bySense.set(target,[r]);
 }
 return {bySense,unassigned};
}

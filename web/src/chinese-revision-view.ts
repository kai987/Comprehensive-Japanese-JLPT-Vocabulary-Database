import type {Entry,ChineseRevision} from './catalog.ts';

export const revisionKey=(sense:number,sourceSense:number)=>sense+':'+sourceSense;
export function visibleRevisions(entry:Entry|undefined){
 const result=new Map<string,ChineseRevision>();
 if(!entry)return result;
 for(const r of entry.chineseRevisions??[]){
  if(r.id!==entry.id||r.sourceId!==String(entry.id))continue;
  const sense=entry.senses.find(s=>s.id===r.sense);
  if(!sense||sense.restrictions.some(r=>r.type==='stagk'||r.type==='stagr')||sense.glosses.some(g=>g.lang==='zho'&&g.text.trim()))continue;
  const originals=(entry.translations??[]).filter(t=>t.master_sense===r.sense&&t.source_id===r.sourceId&&t.source_sense===r.sourceSense);
  if(originals.length!==1||JSON.stringify(originals[0].glosses.map(g=>g.text))!==JSON.stringify(r.originalGlosses))continue;
  const key=revisionKey(r.sense,r.sourceSense);
  if(!result.has(key))result.set(key,r);
 }
 return result;
}
export function revisionLabel(r:ChineseRevision){
 return '修订译文 · '+(r.method==='ai_assisted'?'AI 辅助':'人工翻译')+' · '+(r.reviewStatus==='reviewed'?'已审校':'待审校');
}

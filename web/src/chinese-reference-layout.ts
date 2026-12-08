import type {ChineseReference,Entry} from './catalog.ts';
import {visibleSupplements} from './chinese-supplement-view.ts';

/** Placement only. Never invent a sense assignment for an unconfirmed reference. */
export function groupChineseReferences(entry:Entry|undefined){
 const bySense=new Map<number,ChineseReference[]>(),unassigned:ChineseReference[]=[];
 if(!entry)return {bySense,unassigned};
 const eligible=new Set(entry.senses.filter(s=>!s.restrictions.length&&s.glosses.some(g=>g.lang==='eng'&&g.text.trim())).map(s=>s.id));
 const reserved=new Set([...entry.senses.filter(s=>s.glosses.some(g=>g.lang==='zho'&&g.text.trim())).map(s=>s.id),...(entry.translations?.filter(t=>t.glosses.some(g=>g.text.trim())).map(t=>t.master_sense)??[]),...visibleSupplements(entry).keys()]);
 const refs=entry.chineseReferences??[];
 const uses=new Map<number,number>();
 for(const r of refs)if(r.candidate)uses.set(r.candidate.sense,(uses.get(r.candidate.sense)??0)+1);
 for(const r of refs){
  const target=r.candidate?.sense;
  if(target===undefined||r.status!=='unmatched'||!eligible.has(target)||reserved.has(target)||uses.get(target)!==1){unassigned.push(r);continue}
  bySense.set(target,[r]);
 }
 return {bySense,unassigned};
}

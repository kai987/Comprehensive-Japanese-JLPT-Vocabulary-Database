import {norm} from './catalog.ts';
import type {Entry,Sense} from './catalog.ts';
import type {Pair} from './review.ts';
import {visibleSupplements,supplementLabel} from './chinese-supplement-view.ts';
import {groupChineseReferences} from './chinese-reference-layout.ts';
import {japaneseReviewLabel} from './japanese-definitions.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';

export function applies(sense:Sense,pair:Pair){
 if(sense.restrictions.some(r=>r.type!=='stagk'&&r.type!=='stagr'))return false;
 const forms=sense.restrictions.filter(r=>r.type==='stagk').map(r=>r.value);
 const readings=sense.restrictions.filter(r=>r.type==='stagr').map(r=>r.value);
 return (!forms.length||forms.includes(pair.form))&&(!readings.length||readings.includes(pair.reading));
}

/** Answers belong to the card's verified spelling/reading, not every reading in an entry. */
export function studyMeaning(entry:Entry|undefined,pair:Pair|undefined,language:DefinitionLanguage='zh',t:(label:string)=>string=label=>label):string{
 if(!entry||!pair)return '';
 const exact=entry.pairs?.filter(p=>p.form===pair.form&&p.reading===pair.reading)??[];
 const possible=exact.length?exact:entry.pairs?.filter(p=>norm(p.form)===norm(pair.form)&&norm(p.reading)===norm(pair.reading))??[];
 if(!possible.length)return '';
 // Old cards may use a normalized spelling. If several actual pairs match,
 // use only senses applicable to every one; kana folding is not scope proof.
 const senses=entry.senses.filter(s=>possible.every(p=>applies(s,p))),ids=new Set(senses.map(s=>s.id));
 const english=senses.flatMap(s=>s.glosses.filter(g=>g.lang==='eng').map(g=>g.text)).filter(t=>t.trim());
 if(language==='en'&&english.length)return english.join('；');
 const native=senses.flatMap(s=>s.glosses.filter(g=>g.lang==='zho').map(g=>g.text)).filter(t=>t.trim());
 const aligned=(entry.translations??[]).filter(t=>ids.has(t.master_sense)).flatMap(t=>t.glosses.map(g=>g.text)).filter(t=>t.trim());
 const primary=[...new Set([...native,...aligned])].join('；');
 const supplements=[...visibleSupplements(entry).values()].filter(s=>ids.has(s.sense)).map(s=>t('义项')+' '+s.sense+'：'+s.glosses.join('；')+'（'+supplementLabel(s,t)+'）');
 const chinese=[primary,...supplements].filter(Boolean).join('\n');
 if(language==='ja'){
  const nativeJapanese=senses.flatMap(s=>s.glosses.filter(g=>g.lang==='jpn').map(g=>g.text)).filter(t=>t.trim());
  const japanese=(entry.japaneseDefinitions??[]).filter(d=>(d.status==='supplement'||d.status==='reviewed')&&d.sense!==undefined&&ids.has(d.sense)&&possible.every(p=>d.pairs.some(q=>q.form===p.form&&q.reading===p.reading)))
   .map(d=>t('义项')+' '+d.sense+'：'+d.text+'（'+japaneseReviewLabel(d,t)+'）');
  if(nativeJapanese.length||japanese.length)return [...nativeJapanese,...japanese,...(chinese?[t('中文：')+chinese]:[])].join('\n');
 }
 if(chinese)return chinese;
 const grouped=groupChineseReferences(entry);
 const candidates=[...grouped.bySense].filter(([id])=>ids.has(id)).flatMap(([,refs])=>refs.flatMap(r=>r.glosses)).filter(t=>t.trim());
 if(candidates.length)return t('参考释义（候选义项，待审校）：')+candidates.join('；');
 // Unassigned references cannot prove which reading they cover. Keep their
 // label only when no entry sense was excluded for this card's pair.
 const references=senses.length===entry.senses.length?grouped.unassigned.filter(r=>!r.candidate).flatMap(r=>r.glosses).filter(t=>t.trim()):[];
 if(references.length)return t('参考释义（未匹配义项）：')+references.join('；');
 return (english.length?english:senses.flatMap(s=>s.glosses.filter(g=>g.lang==='jpn').map(g=>g.text)).filter(t=>t.trim())).join('；');
}

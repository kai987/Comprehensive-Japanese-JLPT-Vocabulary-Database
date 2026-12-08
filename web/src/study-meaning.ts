import type {Entry} from './catalog.ts';
import {visibleSupplements,supplementLabel} from './chinese-supplement-view.ts';

/** Confirmed sense bindings and source-bound supplements precede unassigned references. */
export function studyMeaning(entry:Entry|undefined):string{
 if(!entry)return '';
 const native=entry.senses.flatMap(s=>s.glosses.filter(g=>g.lang==='zho').map(g=>g.text)).filter(t=>t.trim());
 const aligned=(entry.translations??[]).flatMap(t=>t.glosses.map(g=>g.text)).filter(t=>t.trim());
 const primary=[...new Set([...native,...aligned])].join('；');
 const supplements=[...visibleSupplements(entry).values()].map(s=>'义项 '+s.sense+'：'+s.glosses.join('；')+'（'+supplementLabel(s)+'）');
 const chinese=[primary,...supplements].filter(Boolean).join('\n');
 if(chinese)return chinese;
 const references=(entry.chineseReferences??[]).flatMap(r=>r.glosses).filter(t=>t.trim());
 if(references.length)return '参考释义（未匹配义项）：'+references.join('；');
 return entry.senses.flatMap(s=>s.glosses.map(g=>g.text)).filter(t=>t.trim()).join('；');
}

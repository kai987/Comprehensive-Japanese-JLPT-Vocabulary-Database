import type {Entry,ChineseSupplement} from './catalog.ts';
export function visibleSupplements(entry:Entry|undefined){
 const result=new Map<number,ChineseSupplement>();
 if(!entry)return result;
 const reserved=new Set(entry.translations?.filter(t=>t.glosses.some(g=>g.text.trim())).map(t=>t.master_sense)??[]);
 const eligible=new Set(entry.senses.filter(s=>!s.glosses.some(g=>g.lang==='zho'&&g.text.trim())&&s.glosses.some(g=>['eng','jpn'].includes(g.lang)&&g.text.trim())).map(s=>s.id));
 for(const s of entry.chineseSupplements??[])if(s.id===entry.id&&eligible.has(s.sense)&&!reserved.has(s.sense)&&!result.has(s.sense))result.set(s.sense,s);
 return result;
}
export function supplementLabel(s:ChineseSupplement,t:(label:string)=>string=label=>label){
 return t('JMdict 补充译文')+' · '+t(s.method==='ai_assisted'?'AI 辅助':'人工翻译')+' · '+t(s.reviewStatus==='reviewed'?'已审校':'待审校');
}

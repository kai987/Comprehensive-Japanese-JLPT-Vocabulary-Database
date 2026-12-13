import type {Entry} from './catalog.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';
import {japaneseForSense} from './japanese-definitions.ts';
import {japaneseLearningForSense} from './japanese-learning.ts';
import {groupChineseReferences} from './chinese-reference-layout.ts';
import {visibleSupplements} from './chinese-supplement-view.ts';

/** Presentation only: preserve the original sense objects and their IDs. */
export function readableSenses(entry:Entry,language:DefinitionLanguage){
 const {bySense}=groupChineseReferences(entry),supplements=visibleSupplements(entry);
 const readable=entry.senses.filter(sense=>
  sense.glosses.some(gloss=>gloss.text.trim())||
  entry.examples?.some(example=>example.sense===sense.id&&example.ja.trim())||
  (language==='ja'&&japaneseForSense(entry,sense.id).some(definition=>definition.text.trim()||definition.examples.some(text=>text.trim())))||
  (language!=='en'&&(entry.translations?.some(row=>row.master_sense===sense.id&&row.glosses.some(gloss=>gloss.text.trim()))||supplements.has(sense.id)||bySense.has(sense.id)||japaneseLearningForSense(entry,sense.id).length>0))
 );
 const ids=new Set(readable.map(sense=>sense.id));
 return {readable,emptyIds:entry.senses.filter(sense=>!ids.has(sense.id)).map(sense=>sense.id)};
}

/** Mirror example_coverage.sense_state for the senses visible in this mode. */
export function exampleCoverage(entry:Entry,language:DefinitionLanguage,visible:Entry['senses']){
 if(!visible.length||entry.expressionError||(!entry.expressionExamples?.length&&!entry.levels?.some(row=>/^N[1-5]$/.test(row.level)))||
    entry.japaneseStatus==='error'||entry.japaneseLearningStatus==='error')return null;
 const core=new Set(entry.examples?.filter(row=>row.ja.trim()).map(row=>row.sense));
 const missing:number[]=[],hidden:number[]=[];
 for(const {id} of visible){
  if(core.has(id)||entry.expressionExamples?.some(e=>e.sense===id))continue;
  const bound=japaneseForSense(entry,id).some(d=>d.examples.some(text=>text.trim()));
  if(language==='ja'&&bound)continue;
  if(language==='zh'&&japaneseLearningForSense(entry,id).some(note=>
   note.exampleTranslations.some(pair=>pair.ja.trim()&&pair.zh.trim())))continue;
  (bound?hidden:missing).push(id);
 }
 return {shown:visible.length-missing.length-hidden.length,total:visible.length,missing,hidden};
}

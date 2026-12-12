import type {Entry,Sense} from './catalog.ts';
import {applies} from './study-meaning.ts';
import {japaneseForSense} from './japanese-definitions.ts';
import {japaneseLearningForSense,learningExampleTranslation} from './japanese-learning.ts';

type Pair={form:string;reading:string};

// Display only. The catalog loader has already verified the inventory,
// source and target fingerprints and note contents through the SDK.
// Never add this material to Entry.examples or to the ranking input.
export function displayExamples(entry:Entry,sense:Sense,pair:Pair){
 const same=(p:Pair)=>p.form===pair.form&&p.reading===pair.reading;
 if(entry.japaneseStatus!=='available'||!entry.pairs?.some(same)||!applies(sense,pair))return [];
 const notes=entry.japaneseLearningStatus==='available'?japaneseLearningForSense(entry,sense.id):[];
 return japaneseForSense(entry,sense.id).flatMap(definition=>{
  const source=entry.japaneseSources?.find(s=>s.id===definition.source);
  if(!source||!definition.pairs.some(same)||!definition.targetHash||!definition.examples.length)return [];
  const reviewed=definition.reviewStatus==='reviewed';
  if(reviewed&&(!definition.reviewer||!definition.reviewDate))return [];
  if(definition.status==='reviewed'&&(!reviewed||definition.method!=='human'))return [];
  if(definition.status==='supplement'&&(definition.source!=='jmdict_ja_supplement'||
     definition.sourceEntry!==String(entry.id)||definition.sourceSense!==String(sense.id)))return [];
  const note=notes.find(n=>!reviewed&&n.method==='ai_assisted'&&n.reviewStatus==='unreviewed'&&
   n.definitionKey===definition.key&&n.definitionHash===definition.sourceHash&&
   n.targetHash===definition.targetHash&&n.pairs.some(same));
  // Some definitions cover several readings but their examples have a
  // narrower authored scope (e.g. 上手). Do not show even the Japanese
  // half of an unreviewed study pair outside the note's exact scope.
  if(!reviewed&&definition.method==='ai_assisted'&&!note)return [];
  const examples=definition.examples.map((ja,index)=>({
   ja,zh:learningExampleTranslation(note,definition,index)
  }));
  return [{source,definition,reviewed,examples,noteHash:note?.contentHash}];
 });
}

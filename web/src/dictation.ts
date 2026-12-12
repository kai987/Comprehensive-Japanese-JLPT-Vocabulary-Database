import prompts from './dictation.json' with {type:'json'};
import {norm} from './catalog.ts';
import type {Entry} from './catalog.ts';
import {applies} from './study-meaning.ts';
import {pitchForPair} from './pitch-accent.ts';

export type PromptText=typeof prompts[number];
export type Exercise={text:PromptText;entry:Entry};

// Text only. See docs/v2.5.0.md for credits and the derivation of the kana cues.
export function dictationSet(level:string,offlineLevel?:string){
 if(offlineLevel&&level!==offlineLevel)return [];
 return prompts.filter(row=>row.level===level);
}

// Fail closed on changed text, scope or binding, even if a source ID survives.
// Never substitute a project supplement for the linked core example.
export function bindExercise(text:PromptText,entry:Entry):Exercise|undefined{
 const {id,level,form,reading,sense,source,ja}=text;
 if(entry.id!==id||!entry.levels?.some(row=>row.level===level)||
    !entry.pairs?.some(p=>p.form===form&&p.reading===reading)||
    !entry.senses.some(s=>s.id===sense&&applies(s,text))||
    ja.split(form).length!==2||!text.kana.includes(reading))return;
 const matches=entry.examples?.filter(e=>e.source_type==='tat'&&e.source_id===source&&e.sense===sense);
 if(matches?.length!==1||matches[0].target!==form||matches[0].ja!==ja)return;
 const pitchAccents=pitchForPair(entry.pitchAccents??[],text).filter(p=>p.senseIds.includes(sense));
 return {text,entry:{...entry,pairs:[{form,reading}],pitchAccents}};
}

// Accept hiragana, katakana and Japanese half-width IME input. Do not
// collapse long vowels, small kana or voicing distinctions.
export function matchesReading(value:string,text:PromptText){
 const kana=norm(value);
 return /^[ぁ-ゖー]+$/u.test(kana)&&kana===norm(text.reading);
}

import type {Manifest,Entry,Hit} from './catalog.ts';
import {browse,detail} from './catalog-client.ts';
import {readVerifiedShard} from './public-integrity.ts';
import {courseFor,lessonPair,validLevel} from './learning-path.ts';
import type {Lesson} from './learning-path.ts';
import {applies} from './study-meaning.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';
import type {Pair} from './review.ts';
import {question} from './practice.ts';

export async function loadCourse(meta:Manifest,level:string,signal:AbortSignal){
 if(!validLevel(level)||meta.offlineLevel&&meta.offlineLevel!==level)throw Error('Level unavailable');
 const rows:[number,string,string][]=[];
 if(meta.mode==='public'){
  const list=await readVerifiedShard<[number,string,string][]>('./data/',meta,'levels/'+level+'.json');
  signal.throwIfAborted();
  return courseFor(meta.snapshot,level,list);
 }
 // The loopback API exposes local levels via paginated browsing.
 for(let i=1;rows.length<10000;i++){
  const page=await browse(meta,'all',level,i,'',signal);
  if(page.page!==i||!page.items.length||page.total>10000)throw Error('Invalid level page');
  for(const item of page.items)rows.push([item.id,item.form,item.reading]);
  if(rows.length===page.total)break;
 }
 return courseFor(meta.snapshot,level,rows);
}

export type LessonWord={entry:Entry;pair:Pair};
export function verifyWord(entry:Entry,word:Hit,level:string):LessonWord{
 const pair=lessonPair(entry,word);
 if(!pair||!entry.levels?.some(l=>l.level===level)||!entry.senses.some(s=>applies(s,pair)))throw Error('Word no longer matches level');
 return {entry,pair};
}

export async function loadWords(meta:Manifest,level:string,lesson:Lesson,signal:AbortSignal){
 return Promise.all(lesson.words.map(async word=>{
  const entry=await detail(meta,word.id,signal,'lesson');
  signal.throwIfAborted();
  return verifyWord(entry,word,level);
 }));
}

export function lessonQuestion(word:LessonWord,words:LessonWord[],index:number){
 const {entry,pair}=word;
 const pool=words.map(w=>({id:w.entry.id,...w.pair}));
 const first=index%2?'sentence':'reading';
 const second=index%2?'reading':'sentence';
 return question(first,entry,pair,pool)??question(second,entry,pair,pool)??question('weak',entry,pair,pool)!;
}

export function exampleFor({entry,pair}:LessonWord,language:DefinitionLanguage){
 for(const sense of entry.senses){
  if(!applies(sense,pair))continue;
  const note=entry.japaneseLearningNotes?.find(n=>n.sense===sense.id&&
    n.pairs.some(p=>p.form===pair.form&&p.reading===pair.reading));
  const authored=note?.exampleTranslations[0];
  const example=entry.examples?.find(e=>e.sense===sense.id&&e.ja.trim());
  if(authored&&(language!=='en'||!example))return {sense:sense.id,ja:authored.ja,zh:language==='en'?undefined:authored.zh};
  if(example)return {sense:sense.id,ja:example.ja,en:language==='zh'?undefined:example.en,source:example.source_type+' #'+example.source_id};
 }
}

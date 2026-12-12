import {norm} from './catalog.ts';
import type {Entry,Hit,Sense} from './catalog.ts';
import {applies} from './study-meaning.ts';
import {englishRank} from './english-search.ts';

type Pair={form:string;reading:string};
type Example=NonNullable<Entry['examples']>[number];
export type Span={start:number;end:number};
export type Finding={
 entry:Entry;pair:Pair;sense:Sense;example?:Example;
 reason?:'pattern'|'example';cue?:string;
};
export type Match={hit:Hit;senses:Finding[]};

const japanese=/[\p{Script=Han}ぁ-ゖァ-ヺー々]/u;
export function sentencePaste(text:string){
 return japanese.test(text)&&(/[。！？、\n!?]/u.test(text)||
  /[ぁ-ゖ]/u.test(text)&&(/.([はがをにでへと]|から|まで).{2}/u.test(text)||text.length>16));
}
export function selectable(text:string){
 return text.length<=64&&japanese.test(text)&&/^[\p{Script=Han}ぁ-ゖァ-ヺー々〇ヶヵ]+$/u.test(text);
}

// Offsets are UTF-16 indices, just like textarea.selectionStart. Token
// boundaries are shortcuts only. A native text selection always wins.
export function segments(text:string):Span[]{
 const spans:Span[]=[];
 if(text.length<=3&&selectable(text))return [{start:0,end:text.length}];
 if(typeof Intl.Segmenter!=='function')return spans;
 const parts=Array.from(new Intl.Segmenter('ja',{granularity:'word'}).segment(text));
 for(let i=0;i<parts.length;i++){
  const {index:start,segment}=parts[i];
  if(!selectable(segment))continue;
  let end=start+segment.length;
  // Some segmenters split 食べました into 食 / べ / ま / した.
  if(!/^[はがのをにへとで、。]$/u.test(segment)){
   for(let j=Math.min(i+6,parts.length-1);j>i;j--){
    const stop=parts[j].index+parts[j].segment.length;
    const tail=text.slice(end,stop);
    if(/^(?:[いきぎしじちにびみりべけれっん]{0,2})(?:ませんでした|なかった|ました|ません|ます|ている|ていた|てる|たい|させられました|た|だ|る)$/u.test(tail)){
     end=stop;i=j;break;
    }
   }
  }
  if(end-start<=64)spans.push({start,end});
 }
 return spans;
}

// These are usage cues, never definitions. Require the actual headword,
// reading and current English gloss, not a mutable sense number.
const patterns:[string,string,string,RegExp][]=[
 ['掛ける','かける','to put on (glasses, etc.)',/(?:眼鏡|めがね|さんぐらす|ねっくれす)を$/u],
 ['掛ける','かける','to make (a call)',/(?:電話|でんわ|国際電話)を$/u],
 ['掛ける','かける','to spend (time, money)',/(?:時間|じかん|日数|半年|お金|費用|手間)を$/u],
 ['掛ける','かける','to take a seat',/(?:腰を|椅子に|いすに|席に|べんちに)$/u],
 ['引く','ひく','to catch (a cold)',/(?:風邪|かぜ)を$/u],
 ['引く','ひく','to draw (a line, plan, etc.)',/(?:線|らいん)を$/u],
 ['引く','ひく','to look up (in a dictionary, phone book, etc.)',/(?:辞書|辞典|じしょ)[でを]$/u],
 ['食べる','たべる','to eat',/(?:寿司|すし|ご飯|ごはん|ぱん|果物|昼食|朝食|夕食|弁当|らーめん)を$/u]
];
function evidence(before:string,f:Finding,examples:Example[]):Finding{
 // Compare the immediately preceding phrase with the source immediately
 // before its annotated target. Never use another sentence or sense.
 for(const example of examples){
  const [left,...rest]=example.ja.split(example.target);
  if(!example.target||rest.length!==1)continue;
  const prior=norm(left);
  for(let n=Math.min(10,before.length,prior.length);n>=2;n--){
   const cue=before.slice(-n);
   // Reject accidental one-character overlaps inside unrelated compounds.
   if(n===2&&(/[\p{Script=Han}]/u.test(before.slice(-3,-2))||/[\p{Script=Han}]/u.test(prior.slice(-3,-2))))continue;
   if(prior.endsWith(cue)&&/^(?:[\p{Script=Han}々]+|[ぁ-ゖー]{3,})[をにでが]$/u.test(cue))
    return {...f,example,reason:'example',cue};
  }
 }
 for(const [form,kana,gloss,pattern] of patterns){
  if(f.pair.form!==form||f.pair.reading!==kana||!f.sense.glosses.some(g=>g.lang==='eng'&&g.text===gloss))continue;
  const cue=before.match(pattern)?.[0];
  if(cue)return {...f,reason:'pattern',cue};
 }
 return f;
}
export function finding(entry:Entry,sense:Sense,pair:Pair,before=''):Finding|undefined{
 if(!entry.pairs?.some(p=>p.form===pair.form&&p.reading===pair.reading)||!applies(sense,pair)||
    !sense.glosses.some(g=>g.text.trim()))return;
 const examples=(entry.examples??[]).filter(e=>e.sense===sense.id&&e.ja.trim());
 const f={entry,sense,pair,example:examples[0]};
 return before?evidence(before,f,examples):f;
}

// Prefer a dictionary headword only when the selected sense permits it.
// Keep alternative readings scoped to this particular spelling.
export function comparisonHeadword(entry:Entry,sense:Sense){
 const pairs=entry.pairs?.filter(p=>applies(sense,p))??[];
 const form=entry.forms.find(f=>pairs.some(p=>p.form===f));
 const reading=entry.readings.find(r=>pairs.some(p=>p.form===form&&p.reading===r));
 const pair=pairs.find(p=>p.form===form&&p.reading===reading)??pairs[0];
 return pair&&finding(entry,sense,pair);
}

export function relatedFinding(entry:Entry,hit:Hit,gloss:string){
 const sense=entry.senses.find(s=>s.id===hit.meaningSense);
 if(entry.id!==hit.id||!sense||!sense.glosses.some(g=>g.lang==='eng'&&g.text===hit.matchedMeaning&&englishRank(g.text,gloss)===0))return;
 return finding(entry,sense,{form:hit.form,reading:hit.reading});
}

export function contextualMatches(prefix:string,hits:Hit[],entries:ReadonlyMap<number,Entry>){
 const before=norm(prefix.slice(-40)).split(/[。！？、,.!?\s「」『』]/u).at(-1)??'';
 const matches:Match[]=[];
 for(const hit of hits){
  const entry=entries.get(hit.id);
  if(!entry||entry.id!==hit.id||!entry.pairs)continue;
  const exact=entry.pairs.find(p=>p.form===hit.form&&p.reading===hit.reading);
  if(!exact)continue;
  const kana=norm(exact.form)===norm(exact.reading);
  const spellings=kana?entry.forms.flatMap(form=>entry.pairs!.filter(p=>p.form===form&&p.reading===exact.reading)):[];
  const senses:Finding[]=[];
  for(const s of entry.senses){
   // Do not infer a restricted sense for a different spelling.
   if(!applies(s,exact))continue;
   if(hit.suggestion==='base'&&!s.pos.some(tag=>/^(v|adj-|aux)/.test(tag)&&tag!=='vt'&&tag!=='vi'))continue;
   const pair=spellings.find(p=>applies(s,p))??exact;
   const f=finding(entry,s,pair,hit.suggestion==='spelling'?'':before);
   if(f)senses.push(f);
  }
  if(!senses.length)continue;
  senses.sort((a,b)=>Number(!!b.reason)-Number(!!a.reason));
  matches.push({hit,senses});
 }
 matches.sort((a,b)=>Number(!!b.senses[0].reason)-Number(!!a.senses[0].reason));
 const supported=matches.flatMap(m=>m.senses.filter(s=>s.reason));
 return {matches,likely:supported.length===1?supported[0]:undefined};
}

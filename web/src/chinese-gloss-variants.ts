/** Closed spelling evidence; no case folding, stemming or general punctuation removal. */
export type ChineseGlossRule='exact'|'hyphen_phrase'|'ice_cream'|'approximate_date';
export type ChineseGlossPair={kind:string;source:string;target:string;rule:ChineseGlossRule};

const tokenCharacter=/[\p{L}\p{M}\p{N}\p{Pd}_'’]/u;
const priorCharacter=(text:string,offset:number)=>Array.from(text.slice(0,offset)).at(-1)??'';
const nextCharacter=(text:string,offset:number)=>offset<text.length?String.fromCodePoint(text.codePointAt(offset)!):'';
// Python and JS disagree on U+0085/U+001C..1F and U+FEFF. New spelling
// evidence accepts only text normalized under their combined whitespace set.
const normalizeEvidence=(text:string)=>text.normalize('NFC').replace(/[\s\u001C-\u001F\u0085]+/gu,' ').trim();

function hyphenPhrase(text:string){
 if(text==='computer human interface')return 'computer-human interface';
 if(text==='room-service')return 'room service';
 return text;
}

function iceCream(text:string){
 return text.replace(/icecream/g,(match:string,offset:number)=>{
  if(tokenCharacter.test(priorCharacter(text,offset))||tokenCharacter.test(nextCharacter(text,offset+match.length)))return match;
  return 'ice cream';
 });
}

function approximateDate(text:string){
 let depth=0;const inside:boolean[]=[];
 for(let i=0;i<text.length;i++){
  inside.push(depth>0);
  if(text[i]==='(')depth++;
  else if(text[i]===')'&&--depth<0)return text;
 }
 if(depth)return text;
 const dates=/(c\.|circa|approx\.)( (?:[0-9]+ (?:CE|BCE)|[0-9]+(?:st|nd|rd|th) century(?: (?:CE|BCE))?))/g;
 return text.replace(dates,(match:string,_prefix:string,date:string,offset:number)=>{
  const prior=priorCharacter(text,offset),next=nextCharacter(text,offset+match.length);
  if(!inside[offset]||tokenCharacter.test(prior)||prior==='.'||tokenCharacter.test(next))return match;
  return 'ca.'+date;
 });
}

const transforms:readonly [Exclude<ChineseGlossRule,'exact'>,(text:string)=>string][]=[
 ['hyphen_phrase',hyphenPhrase],['ice_cream',iceCream],['approximate_date',approximateDate]
];

/** Composition is used to detect collisions, never to justify a mixed-rule pair. */
export function glossVariantText(text:string){
 for(const [,transform] of transforms)text=transform(text);
 return text;
}

export function chineseGlossPairRule(source:string,target:string):ChineseGlossRule|undefined{
 if(source===target)return 'exact';
 const matching=transforms.filter(([,transform])=>transform(source)===transform(target));
 return matching.length===1?matching[0][0]:undefined;
}

function compareText(left:string,right:string){
 const a=Array.from(left,c=>c.codePointAt(0)!),b=Array.from(right,c=>c.codePointAt(0)!);
 for(let i=0;i<Math.min(a.length,b.length);i++)if(a[i]!==b[i])return a[i]-b[i];
 return a.length-b.length;
}

function comparePair(left:ChineseGlossPair,right:ChineseGlossPair){
 for(const key of ['kind','source','target','rule'] as const){const order=compareText(left[key],right[key]);if(order)return order;}
 return 0;
}

/** Recompute every rule and reject many-to-one normalization on either side. */
export function isChineseGlossPairs(value:unknown):value is ChineseGlossPair[]{
 if(!Array.isArray(value)||!value.length)return false;
 const sourceKeys=new Set<string>(),targetKeys=new Set<string>();
 let prior:ChineseGlossPair|undefined,changed=false;
 for(const item of value){
  if(!item||typeof item!=='object'||Array.isArray(item))return false;
  const row=item as Record<string,unknown>,fields=['kind','source','target','rule'];
  if(Object.keys(row).length!==fields.length||fields.some(key=>!Object.hasOwn(row,key)||typeof row[key]!=='string'))return false;
  const pair=row as ChineseGlossPair;
  if(!pair.source||!pair.target||pair.source!==normalizeEvidence(pair.source)||pair.target!==normalizeEvidence(pair.target))return false;
  if(chineseGlossPairRule(pair.source,pair.target)!==pair.rule)return false;
  if(prior&&comparePair(prior,pair)>=0)return false;
  const source=JSON.stringify([pair.kind,glossVariantText(pair.source)]),target=JSON.stringify([pair.kind,glossVariantText(pair.target)]);
  if(source!==target||sourceKeys.has(source)||targetKeys.has(target))return false;
  sourceKeys.add(source);targetKeys.add(target);prior=pair;
  if(pair.source!==pair.target)changed=true;
 }
 return changed;
}

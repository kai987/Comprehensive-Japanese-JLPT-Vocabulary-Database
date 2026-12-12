import type {Hit,IndexRow} from './catalog.ts';

// Generate possibilities only. A form must exist in the filtered dictionary
// before it can be suggested. No inferred sense, pairing or card binding.
export function possibleForms(word:string){
 const forms=new Set<string>();
 const add=(stem:string,...endings:string[])=>{
  for(const end of endings)if(stem+end!==word&&stem+end)forms.add(stem+end);
 };
 const polite=word.match(/^(.+?)(?:ませんでした|ました|ません|ます|ましょう|たい|たかった|たくない|たくなかった|ながら)$/u);
 if(polite){
  const stem=polite[1],last=stem.slice(-1);
  const suffix:Record<string,string>={い:'う',き:'く',ぎ:'ぐ',し:'す',ち:'つ',に:'ぬ',び:'ぶ',み:'む',り:'る'};
  if(last==='し')add(stem.slice(0,-1),'する','');
  if(stem==='来')add('','来る');
  if(stem==='き')add('','くる');
  if(suffix[last])add(stem.slice(0,-1),suffix[last]);
  add(stem,'る');
 }
 if(/^(?:きた|きて|きています|こない|こなかった|こよう|くれば)$/u.test(word))add('','くる');
 if(/^(?:している|していた|しています|しなかった|しない|しなければ|させた|された)$/u.test(word))add('','する');
 const negative=word.match(/^(.+?)(?:なかった|ない|ないで|なければ|なくても|なくて|ずに)$/u);
 if(negative){
  const stem=negative[1],last=stem.slice(-1);
  const suffix:Record<string,string>={わ:'う',か:'く',が:'ぐ',さ:'す',た:'つ',な:'ぬ',ば:'ぶ',ま:'む',ら:'る'};
  if(last==='し')add(stem.slice(0,-1),'する','');
  if(suffix[last])add(stem.slice(0,-1),suffix[last]);
  if(last==='く')add(stem.slice(0,-1),'い');
  add(stem,'る');
 }
 const conditional=word.match(/^(.+?)([えけげせてねべめれ])ば$/u);
 const volitional=word.match(/^(.+?)([おこごそとのぼもろ])う$/u);
 if(conditional||volitional){
  const [,root,vowel]=(conditional??volitional)!;
  const row=conditional?'えけげせてねべめれ':'おこごそとのぼもろ';
  add(root,'うくぐすつぬぶむる'[row.indexOf(vowel)]);
 }
 const adjective=word.match(/^(.+?)(?:くて|ければ|かったら|くありません(?:でした)?|かったです|くないです)$/u);
 if(adjective)add(adjective[1],'い');
 const desire=word.match(/^(.+?)よう$/u);
 if(desire)add(desire[1],'る');
 if(word.endsWith('しよう'))add(word.slice(0,-3),'する');
 if(word.endsWith('すれば'))add(word.slice(0,-3),'する');
 const plain=word.match(/^(.+?)(?:た|て|ている|ていた|ています|ていました|だ|で|でいる|でいた|でいます|でいました)$/u);
 if(plain){
  const stem=plain[1],last=stem.slice(-1),root=stem.slice(0,-1);
  if(last==='っ')add(root,'う','つ','る','く');
  if(last==='ん')add(root,'む','ぶ','ぬ');
  if(last==='し')add(root,'する','す','');
  if(last==='い')add(root,'く','ぐ');
  if(stem.endsWith('かっ'))add(stem.slice(0,-2),'い');
  add(stem,'る');
 }
 // Strip at most one outer ending and one voice/potential marker.
 // All generated forms still need an exact dictionary spelling and reading.
 const stem=word.replace(/(?:ませんでした|ました|ません|ます|なかった|ない|れば|ている|た|て|る)$/u,'');
 if(stem!==word){
  const ichidan=stem.match(/^(.+?)(?:させられ|させ|られ)$/u);
  if(ichidan)add(ichidan[1],'る');
  const godan=stem.match(/^(.+?)([わかがさたなばまら])(?:せられ|され|せ|れ)$/u);
  if(godan)add(godan[1],'うくぐすつぬぶむる'['わかがさたなばまら'.indexOf(godan[2])]);
  const potential=stem.match(/^(.+?)([えけげせてねべめれ])$/u);
  if(potential)add(potential[1],'うくぐすつぬぶむる'['えけげせてねべめれ'.indexOf(potential[2])]);
  const irregular=stem.match(/^(.*?)(?:させられ|させ|され|でき)$/u);
  if(irregular)add(irregular[1],'する','');
 }
 return forms;
}

// Compare Unicode code points. Accept exactly one insertion, deletion,
// replacement or adjacent transposition, retaining the first character.
export function closeSpelling(a:string,b:string){
 if(a===b||a.codePointAt(0)!==b.codePointAt(0))return false;
 const x=Array.from(a),y=Array.from(b);
 if(Math.min(x.length,y.length)<2||Math.abs(x.length-y.length)>1)return false;
 let i=1;
 while(i<x.length&&i<y.length&&x[i]===y[i])i++;
 if(x.length!==y.length){
  const [long,short]=x.length>y.length?[x,y]:[y,x];
  return long.slice(i+1).join('')===short.slice(i).join('');
 }
 if(x.slice(i+1).join('')===y.slice(i+1).join(''))return true;
 return x[i]===y[i+1]&&x[i+1]===y[i]&&x.slice(i+2).join('')===y.slice(i+2).join('');
}

export function suggest(rows:IndexRow[],word:string,reading:string,level:string,allowed?:ReadonlySet<number>):Hit[]{
 const bases=possibleForms(word),forms=new Map<number,Hit>(),similar=new Map<number,Hit>();
 for(const [key,id,form,kana,rk,tag] of rows){
  if((level&&tag!==level)||(reading&&rk!==reading)||(allowed&&!allowed.has(id)))continue;
  if(bases.has(key)){
   if(!forms.has(id))forms.set(id,{id,form,reading:kana,suggestion:'base'});
  }else if(similar.size<8&&word.length>=3&&!similar.has(id)&&closeSpelling(word,key)){
   similar.set(id,{id,form,reading:kana,suggestion:'spelling'});
  }
 }
 // Avoid distracting spelling guesses when a dictionary form was found.
 return [...(forms.size?forms:similar).values()].slice(0,8);
}

// A single initial dakuten difference can live in another index shard.
// Require three or more kana and an exact match for the entire suffix.
export function voicingVariant(word:string){
 if(!/^[ぁ-ゖー]{3,32}$/u.test(word))return;
 const plain='かきくけこさしすせそたちつてとはひふへほ';
 const voiced='がぎぐげござじずぜぞだぢづでどばびぶべぼ';
 const i=plain.indexOf(word[0]),j=voiced.indexOf(word[0]);
 const first=i>=0?voiced[i]:j>=0?plain[j]:undefined;
 return first&&first+word.slice(1);
}

// Only the explicit sentence tool may look past an exact prefix for a
// competing inflection. Keep distinct readings of a spelling separate.
export function spanMatches(rows:IndexRow[],word:string,level:string){
 const forms=[word,...possibleForms(word)];
 const bins=new Map(forms.map(form=>[form,[] as Hit[]]));
 const seen=new Set<string>();
 for(const [key,id,form,reading,,tag] of rows){
  const group=bins.get(key);
  if(!group||(level&&tag!==level)||group.length>=8)continue;
  const identity=key+'/'+id+'/'+reading;
  if(seen.has(identity))continue;
  seen.add(identity);
  group.push({id,form,reading,...(key===word?{}:{suggestion:'base' as const})});
 }
 // Give each possible ending a chance even if a shorter candidate has
 // dozens of homophones. Exact matches retain their original order.
 const result=bins.get(word)!;
 const keys=new Set(result.map(h=>h.id+'/'+h.reading));
 for(let i=0;i<8;i++)for(const form of forms.slice(1)){
  const hit=bins.get(form)![i];
  if(!hit||result.length>=12)continue;
  const key=hit.id+'/'+hit.reading;
  if(!keys.has(key)){keys.add(key);result.push(hit)}
 }
 return result;
}

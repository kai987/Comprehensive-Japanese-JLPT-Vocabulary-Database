/**
 * JLPT Vocabulary SDK 1.4; stable lexical contract 1.0.
 * MIT code; dictionary data retains its per-source attribution and license terms.
 * Do not load this file as a remote executable dependency: vendor a pinned revision.
 */
export const SDK_VERSION='1.4.0';
export const DEFAULT_BASE='https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/';
const HEX64=/^[a-f0-9]{64}$/;
const VERSION=/^[a-f0-9]{20}$/;
const MAX_FILE=32*1024*1024;
const ENTRY_FIELDS=new Set(['id','forms','readings','pairs','senses','examples','translations','notes','levels']);
const JAPANESE_SOURCES=new Set(['wordnet','wordnet_english','verb_handbook','jmdict_ja_supplement']);
const JAPANESE_DEFINITION_FIELDS=new Set(['key','source','sourceEntry','sourceSense','sourceHash','text','examples','pairs','status','method','reviewStatus','candidates','sense','targetHash','reviewer','reviewDate']);
const JAPANESE_BASE_FIELDS=['key','source','sourceEntry','sourceSense','sourceHash','text','examples','pairs','status','method','reviewStatus'];
const JAPANESE_SOURCE_FIELDS=['id','name','version','url','license','licenseUrl','licenseText','attribution','modifications'];
const MAX_LEARNING_RECORDS=10000;
const LEARNING_CAPABILITY=['japaneseLearning','japaneseLearningEntryCount','japaneseLearningNoteCount'];
const LEARNING_FIELDS=['id','sense','definitionKey','definitionHash','targetHash','pairs','explanationZh','usageZh','collocations','distinctionZh','exampleTranslations','method','reviewStatus','contentHash'];
// Unicode case-fold expansions/differences from lowercase (Python's matching
// contract). NFKC and whole strings are retained: no tokens or fuzzy overlap.
const CASE_FOLDS={"µ":"μ","ß":"ss","ŉ":"ʼn","ſ":"s","ǰ":"ǰ","ͅ":"ι","ΐ":"ΐ","ΰ":"ΰ","ς":"σ","ϐ":"β","ϑ":"θ","ϕ":"φ","ϖ":"π","ϰ":"κ","ϱ":"ρ","ϵ":"ε","և":"եւ","Ꭰ":"Ꭰ","Ꭱ":"Ꭱ","Ꭲ":"Ꭲ","Ꭳ":"Ꭳ","Ꭴ":"Ꭴ","Ꭵ":"Ꭵ","Ꭶ":"Ꭶ","Ꭷ":"Ꭷ","Ꭸ":"Ꭸ","Ꭹ":"Ꭹ","Ꭺ":"Ꭺ","Ꭻ":"Ꭻ","Ꭼ":"Ꭼ","Ꭽ":"Ꭽ","Ꭾ":"Ꭾ","Ꭿ":"Ꭿ","Ꮀ":"Ꮀ","Ꮁ":"Ꮁ","Ꮂ":"Ꮂ","Ꮃ":"Ꮃ","Ꮄ":"Ꮄ","Ꮅ":"Ꮅ","Ꮆ":"Ꮆ","Ꮇ":"Ꮇ","Ꮈ":"Ꮈ","Ꮉ":"Ꮉ","Ꮊ":"Ꮊ","Ꮋ":"Ꮋ","Ꮌ":"Ꮌ","Ꮍ":"Ꮍ","Ꮎ":"Ꮎ","Ꮏ":"Ꮏ","Ꮐ":"Ꮐ","Ꮑ":"Ꮑ","Ꮒ":"Ꮒ","Ꮓ":"Ꮓ","Ꮔ":"Ꮔ","Ꮕ":"Ꮕ","Ꮖ":"Ꮖ","Ꮗ":"Ꮗ","Ꮘ":"Ꮘ","Ꮙ":"Ꮙ","Ꮚ":"Ꮚ","Ꮛ":"Ꮛ","Ꮜ":"Ꮜ","Ꮝ":"Ꮝ","Ꮞ":"Ꮞ","Ꮟ":"Ꮟ","Ꮠ":"Ꮠ","Ꮡ":"Ꮡ","Ꮢ":"Ꮢ","Ꮣ":"Ꮣ","Ꮤ":"Ꮤ","Ꮥ":"Ꮥ","Ꮦ":"Ꮦ","Ꮧ":"Ꮧ","Ꮨ":"Ꮨ","Ꮩ":"Ꮩ","Ꮪ":"Ꮪ","Ꮫ":"Ꮫ","Ꮬ":"Ꮬ","Ꮭ":"Ꮭ","Ꮮ":"Ꮮ","Ꮯ":"Ꮯ","Ꮰ":"Ꮰ","Ꮱ":"Ꮱ","Ꮲ":"Ꮲ","Ꮳ":"Ꮳ","Ꮴ":"Ꮴ","Ꮵ":"Ꮵ","Ꮶ":"Ꮶ","Ꮷ":"Ꮷ","Ꮸ":"Ꮸ","Ꮹ":"Ꮹ","Ꮺ":"Ꮺ","Ꮻ":"Ꮻ","Ꮼ":"Ꮼ","Ꮽ":"Ꮽ","Ꮾ":"Ꮾ","Ꮿ":"Ꮿ","Ᏸ":"Ᏸ","Ᏹ":"Ᏹ","Ᏺ":"Ᏺ","Ᏻ":"Ᏻ","Ᏼ":"Ᏼ","Ᏽ":"Ᏽ","ᏸ":"Ᏸ","ᏹ":"Ᏹ","ᏺ":"Ᏺ","ᏻ":"Ᏻ","ᏼ":"Ᏼ","ᏽ":"Ᏽ","ᲀ":"в","ᲁ":"д","ᲂ":"о","ᲃ":"с","ᲄ":"т","ᲅ":"т","ᲆ":"ъ","ᲇ":"ѣ","ᲈ":"ꙋ","ẖ":"ẖ","ẗ":"ẗ","ẘ":"ẘ","ẙ":"ẙ","ẚ":"aʾ","ẛ":"ṡ","ẞ":"ss","ὐ":"ὐ","ὒ":"ὒ","ὔ":"ὔ","ὖ":"ὖ","ᾀ":"ἀι","ᾁ":"ἁι","ᾂ":"ἂι","ᾃ":"ἃι","ᾄ":"ἄι","ᾅ":"ἅι","ᾆ":"ἆι","ᾇ":"ἇι","ᾈ":"ἀι","ᾉ":"ἁι","ᾊ":"ἂι","ᾋ":"ἃι","ᾌ":"ἄι","ᾍ":"ἅι","ᾎ":"ἆι","ᾏ":"ἇι","ᾐ":"ἠι","ᾑ":"ἡι","ᾒ":"ἢι","ᾓ":"ἣι","ᾔ":"ἤι","ᾕ":"ἥι","ᾖ":"ἦι","ᾗ":"ἧι","ᾘ":"ἠι","ᾙ":"ἡι","ᾚ":"ἢι","ᾛ":"ἣι","ᾜ":"ἤι","ᾝ":"ἥι","ᾞ":"ἦι","ᾟ":"ἧι","ᾠ":"ὠι","ᾡ":"ὡι","ᾢ":"ὢι","ᾣ":"ὣι","ᾤ":"ὤι","ᾥ":"ὥι","ᾦ":"ὦι","ᾧ":"ὧι","ᾨ":"ὠι","ᾩ":"ὡι","ᾪ":"ὢι","ᾫ":"ὣι","ᾬ":"ὤι","ᾭ":"ὥι","ᾮ":"ὦι","ᾯ":"ὧι","ᾲ":"ὰι","ᾳ":"αι","ᾴ":"άι","ᾶ":"ᾶ","ᾷ":"ᾶι","ᾼ":"αι","ι":"ι","ῂ":"ὴι","ῃ":"ηι","ῄ":"ήι","ῆ":"ῆ","ῇ":"ῆι","ῌ":"ηι","ῒ":"ῒ","ΐ":"ΐ","ῖ":"ῖ","ῗ":"ῗ","ῢ":"ῢ","ΰ":"ΰ","ῤ":"ῤ","ῦ":"ῦ","ῧ":"ῧ","ῲ":"ὼι","ῳ":"ωι","ῴ":"ώι","ῶ":"ῶ","ῷ":"ῶι","ῼ":"ωι","ꭰ":"Ꭰ","ꭱ":"Ꭱ","ꭲ":"Ꭲ","ꭳ":"Ꭳ","ꭴ":"Ꭴ","ꭵ":"Ꭵ","ꭶ":"Ꭶ","ꭷ":"Ꭷ","ꭸ":"Ꭸ","ꭹ":"Ꭹ","ꭺ":"Ꭺ","ꭻ":"Ꭻ","ꭼ":"Ꭼ","ꭽ":"Ꭽ","ꭾ":"Ꭾ","ꭿ":"Ꭿ","ꮀ":"Ꮀ","ꮁ":"Ꮁ","ꮂ":"Ꮂ","ꮃ":"Ꮃ","ꮄ":"Ꮄ","ꮅ":"Ꮅ","ꮆ":"Ꮆ","ꮇ":"Ꮇ","ꮈ":"Ꮈ","ꮉ":"Ꮉ","ꮊ":"Ꮊ","ꮋ":"Ꮋ","ꮌ":"Ꮌ","ꮍ":"Ꮍ","ꮎ":"Ꮎ","ꮏ":"Ꮏ","ꮐ":"Ꮐ","ꮑ":"Ꮑ","ꮒ":"Ꮒ","ꮓ":"Ꮓ","ꮔ":"Ꮔ","ꮕ":"Ꮕ","ꮖ":"Ꮖ","ꮗ":"Ꮗ","ꮘ":"Ꮘ","ꮙ":"Ꮙ","ꮚ":"Ꮚ","ꮛ":"Ꮛ","ꮜ":"Ꮜ","ꮝ":"Ꮝ","ꮞ":"Ꮞ","ꮟ":"Ꮟ","ꮠ":"Ꮠ","ꮡ":"Ꮡ","ꮢ":"Ꮢ","ꮣ":"Ꮣ","ꮤ":"Ꮤ","ꮥ":"Ꮥ","ꮦ":"Ꮦ","ꮧ":"Ꮧ","ꮨ":"Ꮨ","ꮩ":"Ꮩ","ꮪ":"Ꮪ","ꮫ":"Ꮫ","ꮬ":"Ꮬ","ꮭ":"Ꮭ","ꮮ":"Ꮮ","ꮯ":"Ꮯ","ꮰ":"Ꮰ","ꮱ":"Ꮱ","ꮲ":"Ꮲ","ꮳ":"Ꮳ","ꮴ":"Ꮴ","ꮵ":"Ꮵ","ꮶ":"Ꮶ","ꮷ":"Ꮷ","ꮸ":"Ꮸ","ꮹ":"Ꮹ","ꮺ":"Ꮺ","ꮻ":"Ꮻ","ꮼ":"Ꮼ","ꮽ":"Ꮽ","ꮾ":"Ꮾ","ꮿ":"Ꮿ","ﬀ":"ff","ﬁ":"fi","ﬂ":"fl","ﬃ":"ffi","ﬄ":"ffl","ﬅ":"st","ﬆ":"st","ﬓ":"մն","ﬔ":"մե","ﬕ":"մի","ﬖ":"վն","ﬗ":"մխ"};
const normalizeGloss=value=>Array.from(value.normalize('NFKC'),c=>CASE_FOLDS[c]??c.toLowerCase()).join('').replace(/[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/gu,' ').replace(/^ | $/g,'');
export class VocabularyError extends Error {
 constructor(code,message){super(message);this.name='VocabularyError';this.code=code}
}
const fail=(code,message)=>{throw new VocabularyError(code,message)};
export function normalize(value){
 if(typeof value!=='string')fail('input','Expected string');
 return value.trim().normalize('NFKC').replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96))
}
const text=(v)=>typeof v==='string';
const idOk=(v)=>Number.isSafeInteger(v)&&v>0;
const obj=(v)=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const hex=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
async function sha(bytes){return hex(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)))}
function checkManifest(m){
 if(!obj(m)||m.mode!=='public'||!VERSION.test(m.version)||!HEX64.test(m.snapshot)||!idOk(m.entries)||!text(m.created)||!/^\d{4}-\d{2}-\d{2}$/.test(m.created)||!Array.isArray(m.sources)||!m.sources.includes('dictionary')||m.sources.some(s=>!['dictionary','examples','chinese','levels'].includes(s))||!obj(m.credits)||!text(m.license))fail('schema','Unsupported public catalog manifest');
 return m
}
function checkEntry(row,id){
 if(!obj(row)||row.id!==id||!Object.keys(row).every(k=>ENTRY_FIELDS.has(k))||!Array.isArray(row.forms)||!row.forms.every(text)||!Array.isArray(row.readings)||!row.readings.every(text)||!Array.isArray(row.pairs)||!row.pairs.every(p=>obj(p)&&text(p.form)&&text(p.reading))||!Array.isArray(row.senses)||!row.senses.every(s=>obj(s)&&idOk(s.id)&&Array.isArray(s.pos)&&s.pos.every(text)&&Array.isArray(s.glosses)&&s.glosses.every(g=>obj(g)&&text(g.lang)&&text(g.text))&&Array.isArray(s.restrictions)&&Array.isArray(s.notes)))fail('schema','Invalid entry '+id);
 for(const key of ['translations','examples','notes','levels'])if(row[key]!==undefined&&!Array.isArray(row[key]))fail('schema','Invalid entry field '+key);
 return row
}
const nonempty=v=>text(v)&&v.trim().length>0;
const count=v=>Number.isSafeInteger(v)&&v>=0;
const PITCH_CAPABILITY=['pitchAccent','pitchAccentEntryCount','pitchAccentPatternCount','pitchAccentTargetCount'];
const PITCH_FIELDS=['form','reading','senseIds','pronunciation','morae','accentTypes','pos','conjugationType','lemma','lemmaId','accentConnection','sourceRows'];
const PITCH_SOURCE_FIELDS=['schema','id','name','version','url','downloadUrl','license','licenseUrl','licenseText','attribution','readme','licenseSelection','modifications','scope','lexiconFile','lexiconSha256','lexiconBytes','lexiconRows','lexiconZipCrc32','excerptSha256','excerptRows'];
export function hasPitchAccent(metadata){
 if(!PITCH_CAPABILITY.some(k=>Object.hasOwn(metadata,k)))return false;
 if(metadata.pitchAccent!==1||!PITCH_CAPABILITY.every(k=>count(metadata[k]))||!count(metadata.entries)||metadata.pitchAccentTargetCount>Math.min(metadata.entries,10000)||metadata.pitchAccentEntryCount>metadata.pitchAccentTargetCount||metadata.pitchAccentPatternCount<metadata.pitchAccentEntryCount||metadata.pitchAccentPatternCount>2000000||(metadata.pitchAccentEntryCount===0)!==(metadata.pitchAccentPatternCount===0))fail('schema','Invalid pitch accent capability');
 return true;
}
const pitchKana=value=>Array.from(value.normalize('NFC'),c=>c>='ぁ'&&c<='ゖ'?String.fromCharCode(c.charCodeAt(0)+96):c).join('');
export function pitchMorae(value){
 if(!nonempty(value))fail('schema','Invalid pitch pronunciation');
 const result=[];
 for(const char of value){
  if(!/^[ァ-ヺー]$/u.test(char))fail('schema','Unsupported pitch pronunciation');
  if('ァィゥェォャュョヮ'.includes(char)){
   if(!result.length||['ッ','ン','ー'].includes(result.at(-1))||result.at(-1).length!==1)fail('schema','Invalid contracted mora');
   result[result.length-1]+=char;
  }else result.push(char);
 }
 if(result.length>40)fail('schema','Oversized pitch pronunciation');
 return result;
}
export function pitchLevels(length,accent){
 if(!idOk(length)||length>40||!count(accent)||accent>length)fail('input','Invalid pitch nucleus');
 // The final point is a schematic following mora, not conjugated/sentence speech.
 return Array.from({length:length+1},(_,i)=>accent===1?(i===0?'H':'L'):i===0?'L':accent===0||i<accent?'H':'L');
}
function pitchCompatible(tags,source){
 const has=values=>values.some(tag=>tags.includes(tag)),p=source.pos,c=source.conjugationType;
 if(p[0]==='名詞')return has(['n','n-adv','n-t','adj-no','num'])||(p[2]==='サ変可能'&&has(['vs','vs-i','vs-s']))||(p[2]==='形状詞可能'&&has(['adj-na']));
 if(p[0]==='動詞'){
  if(c.startsWith('上一段')||c.startsWith('下一段'))return has(['v1','v1-s']);
  if(c.startsWith('五段-'))return has(({'カ行':['v5k','v5k-s'],'ガ行':['v5g'],'サ行':['v5s'],'タ行':['v5t'],'ナ行':['v5n'],'バ行':['v5b'],'マ行':['v5m'],'ラ行':['v5r','v5r-i','v5aru'],'ワア行':['v5u','v5u-s']})[c.slice(3)]??[]);
  if(c.startsWith('カ行変格'))return has(['vk']);
  if(c.startsWith('サ行変格'))return has(['vs-i','vs-s','vs-c']);
  if(c.startsWith('ザ行変格'))return has(['vz']);
  return false;
 }
 return has(({'代名詞':['pn'],'形容詞':['adj-i','adj-ix'],'形状詞':['adj-na','adj-t','adj-nari'],'副詞':['adv','adv-to'],'連体詞':['adj-pn','adj-f'],'接続詞':['conj'],'感動詞':['int'],'接頭辞':['pref','n-pref'],'接尾辞':['suf','n-suf','ctr'],'助詞':['prt'],'助動詞':['aux','aux-v','aux-adj']})[p[0]]??[]);
}
const PITCH_LEVELS=['N1','N2','N3','N4','N5'];
export function pitchInScope(entry,scope=PITCH_LEVELS){return entry.levels?.some(r=>scope.includes(r.level))??false}
export async function pitchTargetHash(entry){
 let pos=[];
 const senses=[];
 for(const s of entry.senses){
  if(s.pos.length)pos=s.pos;
  if(s.glosses.some(g=>g.text.trim()))senses.push({id:s.id,pos,restrictions:s.restrictions});
 }
 const projection={id:entry.id,forms:entry.forms,readings:entry.readings,pairs:[...entry.pairs].sort(pairOrder),levels:[...new Set((entry.levels??[]).map(r=>r.level))].sort(),senses};
 return sha(new TextEncoder().encode(canonical(projection)));
}
export function validatePitchSources(rows){
 if(!Array.isArray(rows)||rows.length!==1)fail('schema','Invalid pitch accent sources');
 const source=rows[0];
 if(!obj(source)||Object.keys(source).length!==PITCH_SOURCE_FIELDS.length||!PITCH_SOURCE_FIELDS.every(k=>Object.hasOwn(source,k))||source.schema!==1||source.id!=='unidic-cwj-202512'||source.version!=='2025.12'||source.license!=='BSD-3-Clause'||source.lexiconFile!=='lex.csv'||!['["N1","N2"]','["N1","N2","N3","N4","N5"]'].includes(JSON.stringify(source.scope))||!['name','licenseText','attribution','readme','licenseSelection','modifications'].every(k=>nonempty(source[k]))||!['url','downloadUrl','licenseUrl'].every(k=>sourceUrl(source[k]))||!['lexiconSha256','excerptSha256'].every(k=>HEX64.test(source[k]))||!['lexiconBytes','lexiconRows','lexiconZipCrc32','excerptRows'].every(k=>idOk(source[k]))||source.excerptRows>source.lexiconRows)fail('schema','Invalid pitch accent source attribution');
 return rows;
}
function checkPitchPattern(p){
 if(!obj(p)||Object.keys(p).length!==PITCH_FIELDS.length||!PITCH_FIELDS.every(k=>Object.hasOwn(p,k))||!['form','reading','pronunciation','conjugationType','lemma','lemmaId','accentConnection'].every(k=>nonempty(p[k]))||!/^\d+$/.test(p.lemmaId)||!Array.isArray(p.pos)||p.pos.length!==4||!p.pos.every(nonempty)||!Array.isArray(p.senseIds)||!p.senseIds.length||!p.senseIds.every((n,i)=>idOk(n)&&(!i||n>p.senseIds[i-1])))fail('schema','Invalid pitch accent pattern');
 const morae=pitchMorae(p.pronunciation);
 if(JSON.stringify(p.morae)!==JSON.stringify(morae)||pitchMorae(pitchKana(p.reading)).length!==morae.length||!Array.isArray(p.accentTypes)||!p.accentTypes.length||p.accentTypes.length>40||!p.accentTypes.every(n=>count(n)&&n<=morae.length)||new Set(p.accentTypes).size!==p.accentTypes.length)fail('schema','Invalid pitch accent nuclei or morae');
 if(!Array.isArray(p.sourceRows)||!p.sourceRows.length||p.sourceRows.length>200||!p.sourceRows.every((r,i)=>obj(r)&&Object.keys(r).length===3&&idOk(r.line)&&r.line<=1027505&&/^\d+$/.test(r.lexiconId)&&HEX64.test(r.rowSha256)&&(!i||r.line>p.sourceRows[i-1].line)))fail('schema','Invalid pitch accent source references');
}
export function validatePitchCatalog(rows,metadata){
 if(!hasPitchAccent(metadata)||!Array.isArray(rows)||rows.length!==metadata.pitchAccentEntryCount||rows.length>10000)fail('schema','Invalid pitch accent catalog');
 const index=new Map();let patterns=0,previous=0;
 for(const row of rows){
  if(!obj(row)||Object.keys(row).length!==3||!idOk(row.id)||row.id<=previous||!HEX64.test(row.targetHash)||!Array.isArray(row.patterns)||!row.patterns.length||row.patterns.length>200)fail('schema','Invalid pitch accent entry');
  previous=row.id;const seen=new Set();
  for(const p of row.patterns){checkPitchPattern(p);const {sourceRows,...key}=p,k=canonical(key);if(seen.has(k))fail('schema','Duplicate pitch accent pattern');seen.add(k)}
  patterns+=row.patterns.length;index.set(row.id,row);
 }
 if(patterns!==metadata.pitchAccentPatternCount)fail('schema','Pitch accent pattern count differs');
 return index;
}
export async function validatePitchEntry(row,entry){
 if(!row)return [];
 if(row.id!==entry.id||!pitchInScope(entry)||row.targetHash!==await pitchTargetHash(entry))fail('snapshot','Pitch accent target changed');
 const actual=new Set(entry.forms.length?entry.forms:entry.readings);
 for(const p of row.patterns){
  checkPitchPattern(p);
  if(!actual.has(p.form)||!entry.pairs.some(q=>q.form===p.form&&q.reading===p.reading))fail('schema','Pitch accent spelling/reading mismatch');
  let pos=[];const senses=[];
  for(const s of entry.senses){if(s.pos.length)pos=s.pos;if(s.glosses.some(g=>g.text.trim())&&pairFitsSense(p,s)&&pitchCompatible(pos,p))senses.push(s.id)}
  if(JSON.stringify(senses)!==JSON.stringify(p.senseIds))fail('schema','Pitch accent sense restrictions/POS mismatch');
 }
 return row.patterns;
}
function sourceUrl(value){
 if(!nonempty(value))return false;
 try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password}catch{return false}
}
/** Validate attribution before exposing any source link to a consumer. */
export function validateJapaneseSources(rows){
 if(!Array.isArray(rows)||rows.length!==JAPANESE_SOURCES.size)fail('schema','Invalid Japanese source credits');
 const seen=new Set();
 for(const row of rows){
  if(!obj(row)||Object.keys(row).length!==JAPANESE_SOURCE_FIELDS.length||!JAPANESE_SOURCE_FIELDS.every(k=>nonempty(row[k]))||!JAPANESE_SOURCES.has(row.id)||seen.has(row.id)||!sourceUrl(row.url)||!sourceUrl(row.licenseUrl))fail('schema','Invalid Japanese source credit');
  seen.add(row.id);
 }
 return rows
}
export function validateJapaneseIndex(rows,metadata){
 const fields=['japaneseEntryCount','japaneseDefinitionCount','japaneseCandidateCount','japaneseSupplementCount','japaneseReviewedCount'];
 if(!obj(metadata)||metadata.japaneseIndex!==1||metadata.japaneseBucketCount!==256||!fields.every(k=>count(metadata[k]))||metadata.japaneseEntryCount>metadata.entries||metadata.japaneseEntryCount>metadata.japaneseDefinitionCount||metadata.japaneseCandidateCount+metadata.japaneseSupplementCount>metadata.japaneseDefinitionCount||metadata.japaneseReviewedCount>metadata.japaneseDefinitionCount)fail('schema','Invalid Japanese capability metadata');
 if(!Array.isArray(rows)||rows.length!==256||!rows.every((r,i)=>Array.isArray(r)&&r.length===3&&r[0]===i&&count(r[1])&&count(r[2])&&r[1]<=r[2]&&(r[1]>0||r[2]===0))||rows.reduce((n,r)=>n+r[1],0)!==metadata.japaneseEntryCount||rows.reduce((n,r)=>n+r[2],0)!==metadata.japaneseDefinitionCount)fail('schema','Invalid Japanese bucket index');
 return rows
}
function codePointOrder(a,b){
 const x=Array.from(a,c=>c.codePointAt(0)),y=Array.from(b,c=>c.codePointAt(0));
 for(let i=0;i<Math.min(x.length,y.length);i++)if(x[i]!==y[i])return x[i]-y[i];
 return x.length-y.length
}
const pairOrder=(a,b)=>codePointOrder(a.form,b.form)||codePointOrder(a.reading,b.reading);
function canonical(value){
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
 if(obj(value))return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
 return JSON.stringify(value)
}
/** Hash the exact public JMdict sense projection used by the offline matcher. */
export async function japaneseTargetHash(entry,senseId){
 let pos=[],sense;
 for(const item of entry.senses){if(item.pos?.length)pos=item.pos;if(item.id===senseId){sense=item;break}}
 if(!sense)fail('schema','Japanese definition targets an unknown sense');
 const pairs=entry.pairs.map(p=>({form:p.form,reading:p.reading})).sort(pairOrder);
 const projection={id:entry.id,forms:entry.forms,readings:entry.readings,pairs,sense:{id:sense.id,glosses:sense.glosses.map(g=>({lang:g.lang,text:g.text,kind:g.kind??null})),pos,restrictions:sense.restrictions.map(r=>({type:r.type,value:r.value})),notes:sense.notes??[]}};
 return sha(new TextEncoder().encode(canonical(projection)))
}
const pairFitsSense=(pair,sense)=>['stagk','stagr'].every(type=>{
 const restrictions=sense.restrictions.filter(r=>r.type===type);
 return !restrictions.length||restrictions.some(r=>r.value===(type==='stagk'?pair.form:pair.reading))
});
/** The source record hash is a provenance identifier, not a recomputable copy.
 * Target hashes and actual JMdict pairs are rechecked against this snapshot. */
export async function validateJapaneseDefinitions(definitions,entry,sources){
 validateJapaneseSources(sources);
 if(!Array.isArray(definitions)||definitions.length>1000)fail('schema','Invalid Japanese definitions');
 const credits=new Set(sources.map(s=>s.id)),keys=new Set(),hashes=new Map();
 const target=async(sense,hash,pairs)=>{
  const row=entry.senses.find(s=>s.id===sense);
  if(!row||!HEX64.test(hash)||!pairs.every(p=>pairFitsSense(p,row)))fail('schema','Japanese sense does not match its pair restrictions');
  if(!hashes.has(sense))hashes.set(sense,japaneseTargetHash(entry,sense));
  if(await hashes.get(sense)!==hash)fail('snapshot','Japanese definition targets changed sense evidence');
 };
 let previous='';
 for(const d of definitions){
  if(!obj(d)||!Object.keys(d).every(k=>JAPANESE_DEFINITION_FIELDS.has(k))||!nonempty(d.key)||keys.has(d.key)||!['wordnet','verb_handbook','jmdict_ja_supplement'].includes(d.source)||!credits.has(d.source)||!nonempty(d.sourceEntry)||!nonempty(d.sourceSense)||!HEX64.test(d.sourceHash)||!nonempty(d.text)||!Array.isArray(d.examples)||!d.examples.every(nonempty)||!Array.isArray(d.pairs)||!d.pairs.length||d.pairs.length>1000||!d.pairs.every(p=>obj(p)&&Object.keys(p).length===2&&nonempty(p.form)&&nonempty(p.reading)&&entry.pairs.some(q=>q.form===p.form&&q.reading===p.reading))||new Set(d.pairs.map(p=>JSON.stringify([p.form,p.reading]))).size!==d.pairs.length||!['reference','candidate','supplement','reviewed'].includes(d.status)||!['exact_pair_pos','english_gloss_overlap','ai_assisted','human'].includes(d.method)||!['unreviewed','reviewed'].includes(d.reviewStatus))fail('schema','Invalid Japanese definition');
  keys.add(d.key);
  const fields=new Set([...JAPANESE_BASE_FIELDS,...(d.status==='candidate'?['candidates']:d.status==='supplement'||d.status==='reviewed'?['sense','targetHash']:[]),...(d.reviewStatus==='reviewed'?['reviewer','reviewDate']:[])]);
  if(Object.keys(d).length!==fields.size||!Object.keys(d).every(k=>fields.has(k))||d.key!==d.source+':'+d.sourceEntry+':'+d.sourceSense||codePointOrder(previous,d.key)>=0||!d.pairs.every((p,i)=>!i||pairOrder(d.pairs[i-1],p)<0)||!d.pairs.every(p=>entry.senses.some(s=>pairFitsSense(p,s))))fail('schema','Invalid Japanese definition identity or scope');
  previous=d.key;
  if(d.reviewStatus==='reviewed'){
   if(!nonempty(d.reviewer)||!text(d.reviewDate)||!/^\d{4}-\d{2}-\d{2}$/.test(d.reviewDate)||Number.isNaN(Date.parse(d.reviewDate))||new Date(d.reviewDate).toISOString().slice(0,10)!==d.reviewDate)fail('schema','Japanese review attribution required');
  }else if(d.reviewer!==undefined||d.reviewDate!==undefined)fail('schema','Unreviewed Japanese definition has review attribution');
  if(d.status==='reference'||d.status==='candidate'){
   if(d.source==='jmdict_ja_supplement'||d.sense!==undefined||d.targetHash!==undefined||d.reviewStatus!=='unreviewed'||d.method!==(d.status==='candidate'?'english_gloss_overlap':'exact_pair_pos'))fail('schema','Unaligned Japanese source must remain a reference');
   if(d.status==='candidate'&&(!Array.isArray(d.candidates)||!d.candidates.length))fail('schema','Japanese candidate evidence required');
  }else{
   if(!idOk(d.sense)||!HEX64.test(d.targetHash)||(d.status==='supplement'&&!['ai_assisted','human'].includes(d.method))||(d.status==='reviewed'&&(d.method!=='human'||d.reviewStatus!=='reviewed')))fail('schema','Invalid aligned Japanese definition');
   await target(d.sense,d.targetHash,d.pairs);
   if(d.status==='supplement'){
    if(d.source!=='jmdict_ja_supplement'||d.sourceEntry!==String(entry.id)||d.sourceSense!==String(d.sense))fail('schema','Invalid Japanese supplement provenance');
    const source={source:d.source,sourceEntry:d.sourceEntry,sourceSense:d.sourceSense,targetHash:d.targetHash,text:d.text,examples:d.examples,method:d.method};
    if(await sha(new TextEncoder().encode(canonical(source)))!==d.sourceHash)fail('snapshot','Japanese supplement fingerprint changed');
   }else if(d.source==='jmdict_ja_supplement')fail('schema','Human source alignment must identify a dictionary source');
  }
  if(d.candidates!==undefined){
   if(d.status!=='candidate'||!Array.isArray(d.candidates)||!d.candidates.length||d.candidates.length>1000||new Set(d.candidates.map(c=>c?.sense)).size!==d.candidates.length)fail('schema','Invalid Japanese sense candidates');
   let lastSense=0;
   for(const c of d.candidates){
    if(!obj(c)||Object.keys(c).length!==3||!idOk(c.sense)||!Array.isArray(c.sharedGlosses)||!c.sharedGlosses.length||!c.sharedGlosses.every(nonempty)||!HEX64.test(c.targetHash))fail('schema','Invalid Japanese candidate evidence');
    await target(c.sense,c.targetHash,d.pairs);
    const glosses=new Set(entry.senses.find(s=>s.id===c.sense).glosses.filter(g=>g.lang==='eng').map(g=>normalizeGloss(g.text)));
    if(c.sense<=lastSense||!c.sharedGlosses.every((g,i)=>normalizeGloss(g)===g&&glosses.has(g)&&(!i||codePointOrder(c.sharedGlosses[i-1],g)<0)))fail('schema','Invalid Japanese whole-gloss evidence');
    lastSense=c.sense;
   }
  }
 }
 return definitions
}
/** Optional capability validation is isolated from the core/JA layers. */
export function hasJapaneseLearning(metadata){
 if(!obj(metadata))fail('schema','Invalid Japanese learning metadata');
 if(!LEARNING_CAPABILITY.some(k=>Object.hasOwn(metadata,k)))return false;
 if(!LEARNING_CAPABILITY.every(k=>Object.hasOwn(metadata,k))||metadata.japaneseLearning!==1||metadata.japaneseIndex!==1||metadata.japaneseBucketCount!==256||!['entries','japaneseEntryCount','japaneseSupplementCount','japaneseLearningEntryCount','japaneseLearningNoteCount'].every(k=>count(metadata[k]))||metadata.japaneseLearningNoteCount>MAX_LEARNING_RECORDS||metadata.japaneseLearningEntryCount>Math.min(metadata.entries,metadata.japaneseLearningNoteCount)||metadata.japaneseLearningEntryCount>metadata.japaneseEntryCount||metadata.japaneseLearningNoteCount>metadata.japaneseSupplementCount||(metadata.japaneseLearningEntryCount===0)!==(metadata.japaneseLearningNoteCount===0))fail('schema','Invalid Japanese learning capability');
 return true
}
function learningRow(row){
 const bilingual=(rows,minimum)=>Array.isArray(rows)&&rows.length>=minimum&&rows.length<=1000&&rows.every(r=>obj(r)&&Object.keys(r).length===2&&nonempty(r.ja)&&nonempty(r.zh));
 if(!obj(row)||Object.keys(row).length!==LEARNING_FIELDS.length||!LEARNING_FIELDS.every(k=>Object.hasOwn(row,k))||!idOk(row.id)||!idOk(row.sense)||row.definitionKey!==`jmdict_ja_supplement:${row.id}:${row.sense}`||!HEX64.test(row.definitionHash)||!HEX64.test(row.targetHash)||!HEX64.test(row.contentHash)||!['explanationZh','usageZh','distinctionZh'].every(k=>nonempty(row[k]))||row.method!=='ai_assisted'||row.reviewStatus!=='unreviewed'||!Array.isArray(row.pairs)||!row.pairs.length||row.pairs.length>1000||!row.pairs.every((p,i)=>obj(p)&&Object.keys(p).length===2&&nonempty(p.form)&&nonempty(p.reading)&&(!i||pairOrder(row.pairs[i-1],p)<0))||!bilingual(row.collocations,1)||!bilingual(row.exampleTranslations,0))fail('schema','Invalid Japanese learning note');
}
async function learningHash(row){
 const {contentHash,...payload}=row;
 if(await sha(new TextEncoder().encode(canonical(payload)))!==contentHash)fail('snapshot','Japanese learning content fingerprint changed');
}
/** The file is flat: duplicate entry IDs are valid for different ordered senses.
 * Context binding is checked separately by validateJapaneseLearning. */
export async function validateJapaneseLearningCatalog(rows,metadata){
 if(!hasJapaneseLearning(metadata)||!Array.isArray(rows)||rows.length>MAX_LEARNING_RECORDS||rows.length!==metadata.japaneseLearningNoteCount||new TextEncoder().encode(JSON.stringify(rows)).byteLength>MAX_FILE)fail('schema','Invalid Japanese learning catalog');
 const groups=new Map();let previous;
 for(const row of rows){
  learningRow(row);
  if(previous&&(row.id<previous.id||(row.id===previous.id&&row.sense<=previous.sense)))fail('schema','Japanese learning notes must be sorted and unique by entry and sense');
  previous=row;await learningHash(row);
  let notes=groups.get(row.id);if(!notes)groups.set(row.id,notes=[]);notes.push(row);
 }
 if(groups.size!==metadata.japaneseLearningEntryCount)fail('schema','Japanese learning entry count mismatch');
 return groups
}
/** Bind only to verified, original AI supplements. Translations match the exact
 * complete parent example column, in order; no normalized/fuzzy attachment. */
export async function validateJapaneseLearning(notes,entry){
 if(!Array.isArray(notes)||notes.length>MAX_LEARNING_RECORDS||new TextEncoder().encode(JSON.stringify(notes)).byteLength>MAX_FILE)fail('schema','Invalid Japanese learning notes');
 const parents=new Map();let last=0;
 for(const row of notes){
  learningRow(row);await learningHash(row);
  if(row.id!==entry.id||row.sense<=last)fail('schema','Japanese learning entry or sense order mismatch');
  last=row.sense;
  const parent=entry.japaneseDefinitions?.find(d=>d.key===row.definitionKey),sense=entry.senses.find(s=>s.id===row.sense);
  if(!parent||!sense||parent.source!=='jmdict_ja_supplement'||parent.status!=='supplement'||parent.method!=='ai_assisted'||parent.reviewStatus!=='unreviewed'||parent.sense!==row.sense||parent.sourceHash!==row.definitionHash||parent.targetHash!==row.targetHash)fail('snapshot','Japanese learning parent definition changed');
  if(!row.pairs.every(p=>entry.pairs.some(q=>q.form===p.form&&q.reading===p.reading)&&parent.pairs.some(q=>q.form===p.form&&q.reading===p.reading)&&pairFitsSense(p,sense)))fail('schema','Japanese learning pairs exceed parent or target scope');
  if(row.exampleTranslations.length!==parent.examples.length||!row.exampleTranslations.every((example,i)=>example.ja===parent.examples[i]))fail('snapshot','Japanese learning examples do not match their parent');
  parents.set(parent.key,parent);
 }
 if(parents.size)await validateJapaneseDefinitions([...parents.values()].sort((a,b)=>codePointOrder(a.key,b.key)),entry,entry.japaneseSources??[]);
 return notes
}
function validateQuery(query){
 if(!obj(query))fail('input','Expected lookup input');
 const word=normalize(query.word??''),reading=normalize(query.reading??'');
 if(!word||word.length>100||reading.length>100)fail('input','Word required (maximum 100 characters)');
 return {word,reading}
}
function validateRow(row){
 if(!Array.isArray(row)||row.length!==6||!text(row[0])||!idOk(row[1])||!row.slice(2).every(text)||normalize(row[2])!==row[0]||normalize(row[3])!==row[4])fail('schema','Invalid search row');
 return row
}
export function referenceKey(id,form,reading){
 if(!idOk(id)||!normalize(form)||!normalize(reading))fail('input','Entry ID, form and reading required');
 return JSON.stringify([id,normalize(form),normalize(reading)])
}
export function dictionaryLink({word='',reading='',entryId,review=false}={}){
 const u=new URL(DEFAULT_BASE);
 if(entryId!==undefined){if(!idOk(entryId))fail('input','Invalid entry ID');u.searchParams.set('entry',String(entryId))}
 if(word){validateQuery({word,reading});u.searchParams.set('q',word);if(reading)u.searchParams.set('reading',reading)}
 if(review)u.searchParams.set('mode','review');
 return u.href
}
export function createVocabularyClient({baseUrl=DEFAULT_BASE,fetchImpl=globalThis.fetch,timeoutMs=12000,cacheEntries=12}={}){
 const base=new URL(baseUrl);
 if((base.protocol!=='https:'&&!(base.protocol==='http:'&&['localhost','127.0.0.1'].includes(base.hostname)))||base.username||base.password||base.search||base.hash||!base.pathname.endsWith('/'))fail('input','Use a trusted HTTPS catalog root ending in /');
 if(typeof fetchImpl!=='function'||!Number.isInteger(timeoutMs)||timeoutMs<1||timeoutMs>120000||!Number.isInteger(cacheEntries)||cacheEntries<1||cacheEntries>64)fail('input','Invalid client configuration');
 async function bytes(path){
  let r;
  try{
   r=await fetchImpl(new URL('data/'+path,base).href,{credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',cache:path==='manifest.json'||path==='catalog-integrity.json'?'no-store':'default',signal:AbortSignal.timeout(timeoutMs)});
   if(!r.ok)fail('unavailable','Catalog request failed: HTTP '+r.status);
   const length=Number(r.headers.get('content-length')||0);if(length>MAX_FILE)fail('schema','Catalog shard too large');
   const data=new Uint8Array(await r.arrayBuffer());if(data.byteLength>MAX_FILE)fail('schema','Catalog shard too large');return data;
  }catch(e){if(e instanceof VocabularyError)throw e;fail('unavailable','Catalog request unavailable: '+String(e?.message??e))}
 }
 function parse(data){try{return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(data))}catch{fail('schema','Invalid UTF-8 JSON catalog data')}}
 async function openSnapshot(){
  const [raw,invRaw]=await Promise.all([bytes('manifest.json'),bytes('catalog-integrity.json')]);
  const m=checkManifest(parse(raw)),inv=parse(invRaw);
  if(!obj(inv)||inv.schema!==1||!HEX64.test(inv.producer)||!obj(inv.files))fail('schema','Missing catalog integrity inventory');
  const files=inv.files,root=m.version+'/';
  const proof=files['manifest.json'];
  if(!obj(proof)||proof.bytes!==raw.byteLength||proof.sha256!==await sha(raw))fail('snapshot','Manifest and inventory differ; reopen snapshot');
  if(!Object.keys(files).some(k=>k.startsWith(root+'entries/'))||!Object.keys(files).some(k=>k.startsWith(root+'search/')))fail('schema','Missing index inventory');
  // Completed shards have a bounded LRU; active loads are not evicted.
  // One verified parse and index per retained shard, independent of query count.
  const cache=new Map(),pending=new Map(),validatedEntries=new WeakSet(),fingerprints=new WeakMap(),validatedJapanese=new WeakMap(),validatedLearning=new WeakMap(),validatedPitch=new WeakMap();
  let japaneseMetadata,learningCatalog,pitchCatalog;
  const duplicate=Symbol('duplicate entry');
  function prepare(path,rows){
   if(path.startsWith('japanese/')||path==='japanese-learning.json'||path==='pitch-accent.json'||path==='pitch-accent-sources.json')return {rows};
   if(path.startsWith('search/')){
    const words=new Map();
    for(const raw of rows){const r=validateRow(raw);let list=words.get(r[0]);if(!list)words.set(r[0],list=[]);list.push(r)}
    return {rows,words};
   }
   const ids=new Map();
   for(const row of rows){if(!row||!idOk(row.id))continue;ids.set(row.id,ids.has(row.id)?duplicate:row)}
   return {ids};
  }
  function load(path){
   const key=root+path,proof=files[key];
   if(!Object.hasOwn(files,key))return Promise.resolve(prepare(path,[]));
   if(!obj(proof)||!HEX64.test(proof.sha256)||!Number.isSafeInteger(proof.bytes)||proof.bytes<0||proof.bytes>MAX_FILE)fail('schema','Invalid shard inventory');
   if(cache.has(key)){const v=cache.get(key);cache.delete(key);cache.set(key,v);return Promise.resolve(v)}
   if(pending.has(key))return pending.get(key);
   const p=(async()=>{
    const raw=await bytes(key);if(raw.byteLength!==proof.bytes||await sha(raw)!==proof.sha256)fail('snapshot','Catalog shard checksum mismatch');
    const rows=parse(raw);if(!Array.isArray(rows))fail('schema','Expected catalog array');
    const v=prepare(path,rows);cache.set(key,v);
    while(cache.size>cacheEntries)cache.delete(cache.keys().next().value);
    return v
   })().finally(()=>{if(pending.get(key)===p)pending.delete(key)});
   pending.set(key,p);return p
  }
  async function internalEntry(id){
   if(!idOk(id))fail('input','Invalid entry ID');
   const {ids}=await load('entries/'+id%1024+'.json');
   const row=ids.get(id);
   if(row===duplicate)fail('schema','Duplicate entry ID');
   if(!row)return null;
   if(!validatedEntries.has(row)){checkEntry(row,id);validatedEntries.add(row)}
   return row
  }
  async function requiredJapanese(path){
   if(!Object.hasOwn(files,root+path))fail('schema','Missing Japanese sidecar inventory');
   return load(path)
  }
  function japaneseCatalog(){
   if(!japaneseMetadata)japaneseMetadata=Promise.all([requiredJapanese('japanese/index.json'),requiredJapanese('japanese/sources.json')]).then(([index,sources])=>({index:validateJapaneseIndex(index.rows,m),sources:validateJapaneseSources(sources.rows)})).catch(e=>{japaneseMetadata=undefined;throw e});
   return japaneseMetadata
  }
  async function japaneseEntry(entry){
   const {index,sources}=await japaneseCatalog(),bucket=entry.id%256,counts=index[bucket];
   if(!counts[1])return {japaneseDefinitions:[],japaneseSources:sources,japaneseStatus:'missing'};
   const {rows}=await requiredJapanese('japanese/entries/'+bucket+'.json');
   if(rows.length!==counts[1]||!rows.every((r,i)=>obj(r)&&Object.keys(r).length===2&&idOk(r.id)&&r.id%256===bucket&&(!i||rows[i-1].id<r.id)&&Array.isArray(r.definitions)&&r.definitions.length>0)||rows.reduce((n,r)=>n+r.definitions.length,0)!==counts[2])fail('schema','Invalid Japanese entry bucket');
   const row=rows.find(r=>r.id===entry.id);
   if(!row)return {japaneseDefinitions:[],japaneseSources:sources,japaneseStatus:'missing'};
   if(!validatedJapanese.has(row))validatedJapanese.set(row,validateJapaneseDefinitions(row.definitions,entry,sources).catch(e=>{validatedJapanese.delete(row);throw e}));
   const definitions=await validatedJapanese.get(row);
   return {japaneseDefinitions:definitions,japaneseSources:sources,japaneseStatus:definitions.length?'available':'missing'}
  }
  async function learningEntry(entry){
   if(!learningCatalog)learningCatalog=requiredJapanese('japanese-learning.json').then(({rows})=>validateJapaneseLearningCatalog(rows,m)).catch(e=>{learningCatalog=undefined;throw e});
   const notes=(await learningCatalog).get(entry.id);
   if(!notes)return {japaneseLearningNotes:[],japaneseLearningStatus:'missing'};
   if(!validatedLearning.has(notes))validatedLearning.set(notes,validateJapaneseLearning(notes,entry).catch(e=>{validatedLearning.delete(notes);throw e}));
   return {japaneseLearningNotes:await validatedLearning.get(notes),japaneseLearningStatus:'available'}
  }
  async function pitchEntry(entry){
   if(!hasPitchAccent(m))return {pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'unsupported'};
   if(!pitchInScope(entry))return {pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'out_of_scope'};
   if(!pitchCatalog)pitchCatalog=Promise.all([requiredJapanese('pitch-accent.json'),requiredJapanese('pitch-accent-sources.json')]).then(([rows,sources])=>({index:validatePitchCatalog(rows.rows,m),sources:validatePitchSources(sources.rows)})).catch(e=>{pitchCatalog=undefined;throw e});
   const {index,sources}=await pitchCatalog,row=index.get(entry.id);
   if(!pitchInScope(entry,sources[0].scope))return {pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'out_of_scope'};
   if(!row)return {pitchAccents:[],pitchAccentSources:sources,pitchAccentStatus:'missing'};
   if(!validatedPitch.has(row))validatedPitch.set(row,validatePitchEntry(row,entry).catch(e=>{validatedPitch.delete(row);throw e}));
   return {pitchAccents:await validatedPitch.get(row),pitchAccentSources:sources,pitchAccentStatus:'available'};
  }
  // Keep cached evidence private; optional Japanese IO is never used by lexical
  // verification or makeReference. A sidecar failure cannot hide the core entry.
  async function getEntry(id,options={}){
   if(!obj(options)||(options.japanese!==undefined&&typeof options.japanese!=='boolean')||(options.learning!==undefined&&typeof options.learning!=='boolean')||(options.pitchAccent!==undefined&&typeof options.pitchAccent!=='boolean')||(options.learning===true&&options.japanese!==true))fail('input','Invalid optional layer request; learning requires Japanese opt-in');
   const row=await internalEntry(id);if(!row)return null;
   let enriched=row;
   if(options.japanese){
    if(m.japaneseIndex!==1)enriched={...row,japaneseDefinitions:[],japaneseStatus:'unsupported'};
    else try{enriched={...row,...await japaneseEntry(row)}}
    catch{enriched={...row,japaneseDefinitions:[],japaneseStatus:'error'}}
   }
   if(options.learning)try{
    if(!hasJapaneseLearning(m))enriched={...enriched,japaneseLearningNotes:[],japaneseLearningStatus:'unsupported'};
    else {
     if(enriched.japaneseStatus==='error'||enriched.japaneseStatus==='unsupported')fail('schema','Japanese learning requires valid parent definitions');
     enriched={...enriched,...await learningEntry(enriched)};
    }
   }catch{enriched={...enriched,japaneseLearningNotes:[],japaneseLearningStatus:'error'}}
   if(options.pitchAccent)try{enriched={...enriched,...await pitchEntry(row)}}
   catch{enriched={...enriched,pitchAccents:[],pitchAccentSources:[],pitchAccentStatus:'error'}}
   return structuredClone(enriched);
  }
  const bucket=q=>q.word.codePointAt(0)%256;
  function findIn(shard,q,prefix=false){
   const {word,reading}=q,matched=new Map();
   const rows=prefix?shard.rows:(shard.words.get(word)??[]);
   for(const r of rows){
    if((!prefix||r[0].startsWith(word))&&(!reading||r[4]===reading)){
     const pair={form:r[2],reading:r[3]},prior=matched.get(r[1]);
     if(!prior)matched.set(r[1],{id:r[1],form:r[2],reading:r[3],level:r[5]||null,pairs:[pair]});
     else if(!prior.pairs.some(x=>x.form===pair.form&&x.reading===pair.reading))prior.pairs.push(pair)
    }
   }
   return [...matched.values()].sort((a,b)=>a.id-b.id)
  }
  function lookupResult(query,candidates){
   return {status:candidates.length===0?'missing':candidates.length===1?'matched':'ambiguous',query:{word:query.word,reading:query.reading??''},snapshot:m.snapshot,version:m.version,candidates}
  }
  async function lookup(query){
   const q=validateQuery(query);
   return lookupResult(query,findIn(await load('search/'+bucket(q)+'.json'),q))
  }
  async function search(query,limit=20){
   if(!Number.isInteger(limit)||limit<1||limit>100)fail('input','Invalid search limit');
   const q=validateQuery(query);return findIn(await load('search/'+bucket(q)+'.json'),q,true).slice(0,limit)
  }
  async function lookupMany(queries){
   if(!Array.isArray(queries)||queries.length>200)fail('input','At most 200 lookups per batch');
   // Group all requests in a batch before starting IO. Four workers, each
   // holds only its current shard; preserve caller order and result ownership.
   const groups=new Map(),result=new Array(queries.length);
   queries.forEach((query,i)=>{
    const q=validateQuery(query),key=bucket(q);
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push({i,q,query});
   });
   const tasks=[...groups];let cursor=0;
   await Promise.all(Array.from({length:Math.min(4,tasks.length)},async()=>{
    for(;;){const i=cursor++;if(i>=tasks.length)return;
     const [key,items]=tasks[i],shard=await load('search/'+key+'.json');
     for(const item of items)result[item.i]=lookupResult(item.query,findIn(shard,item.q));
    }
   }));
   return result
  }
  async function makeReference(id,form,reading){
   const key=referenceKey(id,form,reading),row=await internalEntry(id);
   if(!row||!row.pairs.some(p=>referenceKey(id,p.form,p.reading)===key))fail('identity','Pair is not valid for this entry');
   // Stable semantic projection unchanged. Hash once per cached entry.
   let p=fingerprints.get(row);
   if(!p){p=sha(new TextEncoder().encode(JSON.stringify({id:row.id,forms:row.forms,readings:row.readings,pairs:row.pairs,senses:row.senses}))).catch(e=>{fingerprints.delete(row);throw e});fingerprints.set(row,p)}
   return {schema:1,key,ent_seq:id,form,reading,snapshot:m.snapshot,version:m.version,fingerprint:await p}
  }
  return Object.freeze({metadata:Object.freeze(m),getEntry,lookup,lookupMany,search,makeReference})
 }
 return Object.freeze({openSnapshot})
}

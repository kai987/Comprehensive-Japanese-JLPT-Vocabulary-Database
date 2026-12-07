/** Shared review handoff v1; public identity only, no user history or automatic writes. */
export const HANDOFF_VERSION='1.0.0';
const BASE='https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/';
const SOURCES=['it-daily','n1'];
const HASH=/^[0-9a-f]{64}$/,VERSION=/^[0-9a-f]{20}$/;
const normal=s=>s.trim().normalize('NFKC').replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96));
const word=s=>typeof s==='string'&&s.length<=100&&normal(s).length>0;
const integer=s=>typeof s==='number'&&Number.isSafeInteger(s)&&s>0;
const key=(id,form,reading)=>JSON.stringify([id,normal(form),normal(reading)]);
function valid(target){
 return target&&integer(target.ent_seq)&&word(target.form)&&word(target.reading)&&HASH.test(target.snapshot)&&VERSION.test(target.version)&&HASH.test(target.fingerprint)&&SOURCES.includes(target.source);
}
export function reviewAddLink(ref,source){
 const t={...ref,source};
 if(!valid(t)||ref.schema!==1||ref.key!==key(t.ent_seq,t.form,t.reading))throw Error('Invalid shared dictionary reference');
 const p=new URLSearchParams({entry:String(t.ent_seq),form:t.form,reading:t.reading,snapshot:t.snapshot,version:t.version,fingerprint:t.fingerprint,source});
 return BASE+'#review-add?'+p;
}
export function reviewHomeLink(){return BASE+'#review'}
export function readDictionaryRoute(input){
 const url=input instanceof URL?input:new URL(input);
 if(url.hash==='#review')return {kind:'review'};
 if(url.hash.startsWith('#review-add')){
  if(!url.hash.startsWith('#review-add?'))return {kind:'invalid'};
  const p=new URLSearchParams(url.hash.slice('#review-add?'.length)),fields=['entry','form','reading','snapshot','version','fingerprint','source'];
  if([...p.keys()].length!==fields.length||fields.some(k=>p.getAll(k).length!==1))return {kind:'invalid'};
  const id=p.get('entry')??'';
  const t={ent_seq:/^[1-9][0-9]{0,15}$/.test(id)?Number(id):NaN,form:p.get('form'),reading:p.get('reading'),snapshot:p.get('snapshot'),version:p.get('version'),fingerprint:p.get('fingerprint'),source:p.get('source')};
  return valid(t)?{kind:'add',target:t}:{kind:'invalid'};
 }
 const id=url.searchParams.get('entry'),q=url.searchParams.get('q')??'',reading=url.searchParams.get('reading')??'';
 if(id!==null)return /^[1-9][0-9]{0,15}$/.test(id)&&integer(Number(id))?{kind:'entry',id:Number(id)}:{kind:'invalid'};
 if(url.searchParams.get('mode')==='review')return {kind:'review'};
 if(q||reading)return word(q)&&(!reading||word(reading))?{kind:'search',word:q,reading}:{kind:'invalid'};
 return {kind:'default'};
}
export function verifyReviewTarget(target,entry,metadata,fingerprint){
 if(!valid(target)||!entry||target.ent_seq!==entry.id||!Array.isArray(entry.pairs))return {status:'unavailable'};
 const pair=entry.pairs.find(p=>normal(p.form)===normal(target.form)&&normal(p.reading)===normal(target.reading));
 if(!pair)return {status:'unavailable'};
 if(target.fingerprint!==fingerprint)return {status:'changed'};
 return {status:target.snapshot===metadata.snapshot&&target.version===metadata.version?'exact':'unchanged',pair};
}

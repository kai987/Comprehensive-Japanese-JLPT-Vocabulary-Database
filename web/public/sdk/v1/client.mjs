/**
 * JLPT Vocabulary public read-only client, contract 1.0.
 * MIT code; dictionary data retains its manifest attribution and CC BY-SA terms.
 * Do not load this file as a remote executable dependency: vendor a pinned revision.
 */
export const SDK_VERSION='1.0.1';
export const DEFAULT_BASE='https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/';
const HEX64=/^[a-f0-9]{64}$/;
const VERSION=/^[a-f0-9]{20}$/;
const MAX_FILE=32*1024*1024;
const ENTRY_FIELDS=new Set(['id','forms','readings','pairs','senses','examples','translations','notes','levels']);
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
  const cache=new Map(),pending=new Map(),validatedEntries=new WeakSet(),fingerprints=new WeakMap();
  const duplicate=Symbol('duplicate entry');
  function prepare(path,rows){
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
  // Keep cached evidence private; a consumer may edit its own returned copy.
  async function getEntry(id){const row=await internalEntry(id);return row?structuredClone(row):null}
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

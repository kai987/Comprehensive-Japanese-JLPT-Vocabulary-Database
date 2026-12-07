import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createVocabularyClient,normalize,referenceKey,dictionaryLink} from '../public/sdk/v1/client.mjs';
const version='a'.repeat(20),snapshot='b'.repeat(64),base='https://example.invalid/dictionary/';
function fixture(){
 const meta={mode:'public',version,snapshot,created:'2026-12-07',entries:3,sources:['dictionary'],credits:{dictionary:'test'},license:'CC BY-SA 4.0'};
 const data=new Map<string,string>();
 const set=(path:string,value:unknown)=>data.set(path,JSON.stringify(value));
 set('manifest.json',meta);
 const word='甲',bucket=word.codePointAt(0)!%256;
 set(version+'/search/'+bucket+'.json',[[word,1,word,'こう','こう','N1'],[word,2,word,'こう','こう','N2'],[word,2,word,'かぶと','かぶと','N2'],['甲乙',3,'甲乙','こうおつ','こうおつ','']]);
 for(const [id,read] of [[1,'こう'],[2,'こう'],[3,'こうおつ']] as const)set(version+'/entries/'+id+'.json',[{id,forms:[id===3?'甲乙':'甲'],readings:[read],pairs:[{form:id===3?'甲乙':'甲',reading:read}],senses:[{id:1,pos:['n'],glosses:[{lang:'eng',text:'test'}],restrictions:[],notes:[]}]}]);
 const files=Object.fromEntries([...data].map(([path,s])=>[path,{bytes:Buffer.byteLength(s),sha256:createHash('sha256').update(s).digest('hex')}]));
 set('catalog-integrity.json',{schema:1,producer:'c'.repeat(64),files});
 const calls:string[]=[];
 const fetchImpl:typeof fetch=async(input)=>{const path=String(input).split('/data/')[1]??'';calls.push(path);return data.has(path)?new Response(data.get(path)):new Response('',{status:404})};
 return {data,calls,client:createVocabularyClient({baseUrl:base,fetchImpl}),bucket};
}
test('exact lookup preserves ambiguity, does not include prefix matches or truncate; reading filters',async()=>{
 const f=fixture(),s=await f.client.openSnapshot();
 assert.equal(normalize(' ｶﾀｶﾅ '),'かたかな');
 const a=await s.lookup({word:'甲',reading:'コウ'});assert.equal(a.status,'ambiguous');assert.deepEqual(a.candidates.map(x=>x.id),[1,2]);
 assert.equal((await s.lookup({word:'甲',reading:'かぶと'})).status,'matched');
 assert.deepEqual((await s.search({word:'甲'})).map(x=>x.id),[1,2,3]);
 assert.equal((await s.lookup({word:'無'})).status,'missing');
});
test('batch shares in-flight shard and keeps input order',async()=>{
 const f=fixture(),s=await f.client.openSnapshot();const r=await s.lookupMany([{word:'甲'},{word:'甲',reading:'こう'},{word:'甲乙'}]);
 assert.deepEqual(r.map(x=>x.status),['ambiguous','ambiguous','matched']);
 assert.equal(f.calls.filter(x=>x.includes('/search/')).length,1);
});
test('inventory catches corruption, missing listed shard and mixed manifest',async()=>{
 const f=fixture(),s=await f.client.openSnapshot();f.data.set(version+'/search/'+f.bucket+'.json','[]');
 await assert.rejects(s.lookup({word:'甲'}),{code:'snapshot'});
 f.data.delete(version+'/search/'+f.bucket+'.json');
 await assert.rejects(s.lookup({word:'甲'}),{code:'unavailable'});
 f.data.set('manifest.json',JSON.stringify({mode:'public',version,snapshot:'d'.repeat(64),created:'2026-12-07',entries:3,sources:['dictionary'],credits:{},license:'test'}));
 await assert.rejects(f.client.openSnapshot(),{code:'snapshot'});
});
test('identity requires exact pair, stable key and semantic fingerprint',async()=>{
 const f=fixture(),s=await f.client.openSnapshot();
 const r=await s.makeReference(1,'甲','コウ');assert.equal(r.key,referenceKey(1,'甲','こう'));assert.match(r.fingerprint,/^[a-f0-9]{64}$/);assert.equal(r.snapshot,snapshot);
 await assert.rejects(s.makeReference(1,'甲','おつ'),{code:'identity'});
 assert.equal(await s.getEntry(99),null);
 assert.throws(()=>dictionaryLink({entryId:-1}));assert.equal(new URL(dictionaryLink({word:'甲',reading:'こう'})).searchParams.get('q'),'甲');
});

test('cached evidence is isolated from consumer mutation',async()=>{
 const f=fixture(),s=await f.client.openSnapshot();
 const first=await s.getEntry(1);assert.ok(first);
 const original=await s.makeReference(1,'甲','こう');
 first.forms[0]='改';first.pairs[0].reading='かい';first.senses[0].glosses[0].text='corrupt';
 assert.deepEqual(await s.makeReference(1,'甲','こう'),original);
 assert.equal((await s.getEntry(1))?.forms[0],'甲');
 const q=await s.lookup({word:'甲'});q.candidates[0].pairs[0].form='changed';
 assert.equal((await s.lookup({word:'甲'})).candidates[0].pairs[0].form,'甲');
});
test('batch groups by shard with cacheEntries=1; in-flight loads survive eviction and order is retained',async()=>{
 const m={mode:'public',version,snapshot,created:'2026-12-07',entries:8,sources:['dictionary'],credits:{dictionary:'test'},license:'CC BY-SA 4.0'};
 const data=new Map<string,string>([['manifest.json',JSON.stringify(m)]]);
 const words=['あ','か','さ','た','な','は','ま','や'];
 for(const [i,w] of words.entries()){
  data.set(version+'/search/'+w.codePointAt(0)!%256+'.json',JSON.stringify([[w,i+1,w,w,w,'N1']]));
  data.set(version+'/entries/'+(i+1)+'.json',JSON.stringify([{id:i+1,forms:[w],readings:[w],pairs:[{form:w,reading:w}],senses:[]}]));
 }
 const files=Object.fromEntries([...data].map(([path,s])=>[path,{bytes:Buffer.byteLength(s),sha256:createHash('sha256').update(s).digest('hex')}]));
 data.set('catalog-integrity.json',JSON.stringify({schema:1,producer:'c'.repeat(64),files}));
 const calls:string[]=[];let concurrent=0,max=0;
 const fetchImpl:typeof fetch=async input=>{const p=String(input).split('/data/')[1];calls.push(p);if(p.includes('/search/')){concurrent++;max=Math.max(max,concurrent);await new Promise(r=>setTimeout(r,5));concurrent--}return new Response(data.get(p))};
 const s=await createVocabularyClient({baseUrl:base,fetchImpl,cacheEntries:1}).openSnapshot();
 const q=Array.from({length:40},(_,i)=>({word:words[i%8]}));
 assert.deepEqual((await s.lookupMany(q)).map(x=>x.candidates[0].id),q.map((_,i)=>i%8+1));
 assert.equal(calls.filter(p=>p.includes('/search/')).length,8);assert.ok(max<=4);
 calls.length=0;await Promise.all([s.lookup({word:'あ'}),s.lookup({word:'か'}),s.lookup({word:'あ'}),s.lookup({word:'さ'}),s.lookup({word:'あ'})]);
 assert.equal(calls.filter(p=>p.endsWith('/search/'+('あ'.codePointAt(0)!%256)+'.json')).length,1);
});

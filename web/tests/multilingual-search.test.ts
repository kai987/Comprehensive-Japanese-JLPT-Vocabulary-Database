import test from 'node:test';
import assert from 'node:assert/strict';
import {englishBucket,englishRank,searchEnglish} from '../src/english-search.ts';
import {chineseQueries,convertQuery} from '../src/chinese-query.ts';
import {search} from '../src/catalog.ts';
import type {Manifest} from '../src/catalog.ts';
import {navigationUrl,readNavigation} from '../src/dictionary-route.ts';
import {possibleForms} from '../src/suggestions.ts';
import {rememberSearch,recentSearches,saveSearches} from '../src/search-history.ts';
import type {RecentSearch} from '../src/search-history.ts';

const manifest={mode:'public',version:'e'.repeat(20),englishSearch:1,englishTermBuckets:251,englishPairBuckets:193} as Manifest;
test('English matches use word boundaries, infinitives, annotations and phrase ranking',()=>{
 assert.equal(englishBucket('ＥＶＥＮ　if'),englishBucket('even'));
 assert.equal(englishBucket('a'),undefined);
 assert.equal(englishBucket('to eat'),englishBucket('eat'));
 assert.equal(englishRank('To Eat','EAT'),0);
 assert.equal(englishRank('cat (Felis catus)','cat'),0);
 assert.equal(englishRank('concatenate','cat'),-1);
 assert.equal(englishRank('to give up','give up'),0);
 assert.ok(englishRank('black cat','cat')<englishRank('catalog','cat'));
});
test('English lookup prefers the matching sense, keeps readings scoped and skips unrelated shards',async()=>{
 const files:Record<string,unknown>={
  ['en-search/terms/'+englishBucket('eat')+'.json']:[[1,7,0,'to eat'],[2,1,0,'to eat'],[2,4,1,'eat lunch'],[3,1,0,'to eat'],[4,1,0,'eating']],
  'en-search/rank.json':[[1,'N5',[[1,100]]],[2,'N5',[[1,3]]],[3,'N4',[[1,1]]]],
  'en-search/pairs/1.json':[[1,[[7,[['取る','とる']]]]]],
  'en-search/pairs/2.json':[[2,[[1,[['食べる','たべる']]],[4,[['食う','くう']]]]]],
  'en-search/pairs/3.json':[[3,[[1,[['食う','くう']]]]]],
  'en-search/pairs/4.json':[[4,[[1,[['食事','しょくじ']]]]]],
 };
 const paths:string[]=[];
 const lookup=(level='',reading='',relatedTo?:number)=>searchEnglish(manifest,'eat',reading,level,()=>true,
  async<T>(p:string)=>{paths.push(p);return files[p] as T},p=>p,5,relatedTo);
 assert.deepEqual((await lookup()).map(h=>h.id),[2,3,1,4]);
 assert.deepEqual((await lookup('N5','クウ')).map(h=>[h.id,h.meaningSense]),[[2,4]]);
 assert.deepEqual((await lookup('','',2)).map(h=>h.id),[3,1]);
 assert.equal(paths.filter(p=>p.includes('/terms/')).length,1);
 assert.ok(paths.every(p=>p.startsWith('en-search/')));
});
test('English mode is bookmarkable and missing capabilities never use private API data',async()=>{
 const route={kind:'search' as const,word:'even if',reading:'たとえ',level:'N1',pos:'',meaning:'en' as const};
 const url=navigationUrl('https://example.invalid/book',route);
 assert.equal(url.searchParams.get('meaning'),'en');
 assert.equal(readNavigation(url).kind,'search');
 assert.equal(navigationUrl(url,readNavigation(url)).href,url.href);
 assert.deepEqual(readNavigation(url.href+'&meaning=zh'),{kind:'invalid'});
 await assert.rejects(search({...manifest,mode:'local'},'eat','','','',undefined,{meaning:'en'}),/英文/);
 await assert.rejects(search({...manifest,englishSearch:undefined},'eat','','','',undefined,{meaning:'en'}),/英文/);
});
test('invalid sense scopes or misrouted English postings fail closed',async()=>{
 const fake=async<T>(path:string)=> (path.endsWith('rank.json')?[]:path.includes('/terms/')?[[1,1,0,'cat']]:[[1,[[2,[['猫','ねこ']]]]]]) as T;
 await assert.rejects(searchEnglish(manifest,'cat','','',()=>true,fake,p=>'invalid/'+p,5),/scope/);
 await assert.rejects(searchEnglish(manifest,'water','','',()=>true,fake,p=>'wrong/'+p,5),/postings/);
});
test('Chinese conversion preserves literal variants and supports conversion both ways',async()=>{
 assert.deepEqual(await chineseQueries('  學習  '),['學習','学习']);
 assert.deepEqual(await chineseQueries('即使'),['即使']);
 assert.equal(await convertQuery('學習'),'学习');
 assert.equal(await convertQuery('学习'),'學習');
});
test('recent searches are deduplicated with filters, bounded, tab-scoped and clearable',t=>{
 const prior=Object.getOwnPropertyDescriptor(globalThis,'sessionStorage');
 t.after(()=>{if(prior)Object.defineProperty(globalThis,'sessionStorage',prior);else Reflect.deleteProperty(globalThis,'sessionStorage')});
 let value='';
 Object.defineProperty(globalThis,'sessionStorage',{configurable:true,value:{
  getItem:()=>value,setItem:(_:string,v:string)=>{value=v},removeItem:()=>{value=''}
 }});
 const item:RecentSearch={query:'even if',reading:'',level:'',pos:'',mode:'en'};
 let rows:RecentSearch[]=[];
 for(let n=0;n<20;n++)rows=rememberSearch(rows,{...item,query:String(n)});
 rows=rememberSearch(rememberSearch(rows,item),item);
 rows=rememberSearch(rows,{...item,level:'N1'});
 assert.equal(rows.length,12);assert.deepEqual(rows[1],item);
 saveSearches(rows);assert.deepEqual(recentSearches(),rows);
 saveSearches([]);assert.equal(value,'');
 value='{';assert.deepEqual(recentSearches(),[]);
 value='[null,{},1]';assert.deepEqual(recentSearches(),[]);
});
test('voice, potential, desire, conditional and volitional suggestions',()=>{
 for(const [text,target] of [['書かせられました','書く'],['読めば','読む'],['食べたくなかった','食べる'],
  ['勉強させられました','勉強'],['泳ごう','泳ぐ'],['歩けます','歩く'],['話しながら','話す'],
  ['食べられませんでした','食べる'],['美しければ','美しい'],['来よう','来る'],['すれば','する']])
  assert.ok(possibleForms(text).has(target),text);
});

test('irregular kana suggestions can cross the initial shard without scanning the catalog',async()=>{
 const prior=globalThis.fetch,paths:string[]=[];
 const lookup=(s:string)=>'search/'+s.codePointAt(0)!%256+'.json';
 globalThis.fetch=async url=>{
  paths.push(String(url));
  return Response.json(String(url).endsWith(lookup('く'))?[['くる',4,'来る','くる','くる','N5']]:[]);
 };
 try{
  const m={mode:'public',version:'d'.repeat(20)} as Manifest;
  const hits=await search(m,'きました','','N5','',undefined,{hints:true});
  assert.equal(hits[0]?.form,'来る');
  assert.equal(paths.length,2);
  assert.ok(paths[0].endsWith(lookup('き'))&&paths[1].endsWith(lookup('く')));
 }finally{globalThis.fetch=prior}
});

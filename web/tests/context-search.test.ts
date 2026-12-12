import {test} from 'node:test';
import assert from 'node:assert/strict';
import {contextualMatches,comparisonHeadword,finding,relatedFinding,segments,selectable,sentencePaste} from '../src/context-search.ts';
import {spanMatches,voicingVariant} from '../src/suggestions.ts';
import {search} from '../src/catalog.ts';
import type {Entry,Hit,IndexRow,Manifest,Sense} from '../src/catalog.ts';
import fixtures from './fixtures/context-v230.json' with {type:'json'};

const publicData={mode:'public',version:'d'.repeat(20)} as Manifest;
const data:IndexRow[]=[
 ['たべもの',1,'たべもの','たべもの','たべもの','N5'],
 ['たべる',2,'食べる','たべる','たべる','N5'],
 ['だべる',3,'だべる','だべる','だべる',''],
 ['だべるな',4,'だべるな','だべるな','だべるな','']
];
test('initial voicing suggestions require a complete kana suffix, three or more characters and no direct match',async()=>{
 const prior=globalThis.fetch,calls:string[]=[];
 globalThis.fetch=async input=>{
  const url=String(input);calls.push(url);
  const rows=data.filter(r=>url.endsWith('/'+(r[0].codePointAt(0)!%256)+'.json'));
  return Response.json(rows);
 };
 try{
  const run=(q:string,level='',reading='',hints=true)=>search(publicData,q,reading,level,'',undefined,{hints});
  assert.equal(voicingVariant('だべもの'),'たべもの');
  assert.equal(voicingVariant('だべ'),undefined);
  assert.equal(voicingVariant('だべ物'),undefined);
  assert.deepEqual((await run('だべる')).map(h=>h.id),[3,4]);
  assert.equal(calls.length,1);
  assert.deepEqual(await run('だべもの','','',false),[]);
  assert.equal(calls.length,1);
  const match=(await run('ダベモノ'))[0];
  assert.equal(match.id,1);assert.equal(match.voicing,true);
  assert.ok(!(await run('だべる','N5')).some(r=>r.id===2));
  assert.equal(calls.length,2);
  assert.deepEqual(await run('だべもの','N1'),[]);
  assert.deepEqual(await run('だべもの','','よむ'),[]);
  assert.ok(!(await run('だべも')).some(r=>r.id===1));
  assert.equal((await run('だべる'))[0].suggestion,undefined);
 }finally{globalThis.fetch=prior}
});

test('a private span never falls through to the research API or reverse search',async()=>{
 const prior=globalThis.fetch,calls:string[]=[];
 globalThis.fetch=async url=>{calls.push(String(url));return Response.json([])};
 try{
  for(const mode of ['local','public'] as const){
   const hits=await search({mode,version:'b'.repeat(20)} as Manifest,'選択','','','',undefined,{span:true,hints:true});
   assert.deepEqual(hits,[]);
   assert.equal(calls.length,mode==='local'?0:1);
  }
  assert.ok(calls.every(s=>/\/search\/\d+\.json$/.test(s)));
 }finally{globalThis.fetch=prior}
});

test('selection uses text offsets and handles repeated tokens and non-BMP characters',()=>{
 assert.ok(sentencePaste('昨日、寿司を食べました。'));
 assert.ok(sentencePaste('電話をかけた'));
 for(const word of ['だべる','即使','學習','even if','書かせられました'])assert.equal(sentencePaste(word),false,word);
 assert.ok(selectable('食べました'));
 for(const invalid of ['食べた。','a@b.c','', '読'.repeat(65)])assert.equal(selectable(invalid),false);
 const sentence='🌱 電話をかけた。めがねをかけた。';
 const offsets=segments(sentence).filter(s=>sentence.slice(s.start,s.end)==='かけた');
 assert.deepEqual(offsets.map(s=>s.start),[sentence.indexOf('かけた'),sentence.lastIndexOf('かけた')]);
});

test('competing stems do not crowd out other candidates or pass level filters',()=>{
 const rows:IndexRow[]=Array.from({length:20},(_,i)=>['かく',i+1,'かく','かく','かく','N1']);
 rows.push(['かける',80,'かける','かける','かける','N5'],['かけた',81,'かけた','かけた','かけた','N3']);
 const hits=spanMatches(rows,'かけた','');
 assert.equal(hits[0].id,81);assert.equal(hits[0].suggestion,undefined);
 assert.equal(hits.find(h=>h.id===80)?.suggestion,'base');
 assert.ok(hits.length<=12);
 assert.deepEqual(spanMatches(rows,'かけた','N5').map(h=>h.id),[80]);
});

function sense(id:number,text:string):Sense{
 return {id,pos:['v1'],glosses:[{lang:'eng',text,kind:null}],notes:[],restrictions:[]};
}
const pair={form:'掛ける',reading:'かける'},hit={...pair,id:1};
const meanings=fixtures.contexts.slice(1,5).map((f,i)=>sense(i+40,f.gloss));
const entry:Entry={id:1,forms:[pair.form],readings:[pair.reading],pairs:[pair],senses:meanings};
const lookup=(before:string,source=entry,row:Hit=hit)=>contextualMatches(before,[row],new Map([[source.id,source]]));
test('a pattern is grounded in a permitted pair and current gloss, never an ordinal or a typo',()=>{
 for(const [i,f] of fixtures.contexts.slice(1,5).entries()){
  const prefix=f.sentence.slice(0,f.sentence.indexOf(f.span));
  const result=lookup(prefix);
  assert.equal(result.likely?.sense.id,40+i);
  assert.equal(result.likely?.reason,'pattern');
  assert.equal(result.matches[0].senses.length,4);
  assert.equal(lookup(prefix,{...entry,senses:[sense(i+40,'changed')]}).likely,undefined);
  assert.equal(lookup(prefix,entry,{...hit,suggestion:'spelling'}).likely,undefined);
 }
 assert.equal(lookup('眼鏡を買った。').likely,undefined);
 assert.equal(lookup('それを').likely,undefined);
 assert.deepEqual(entry.senses.map(s=>s.id),[40,41,42,43]);
});
test('a single source phrase provides evidence, shared or missing evidence stays inconclusive',()=>{
 const example={sense:41,ja:'電話をかける。',en:'Make a call.',source_id:'100',source_type:'tat',target:'かける'};
 const source={...entry,examples:[example]};
 assert.equal(lookup('電話を',source).likely?.reason,'example');
 assert.equal(lookup('電話を',{...entry,examples:[{...example,sense:99}]}).likely?.reason,'pattern');
 const ambiguous=lookup('電話を',{...source,examples:[example,{...example,sense:42}]});
 assert.equal(ambiguous.likely,undefined);
 assert.equal(ambiguous.matches[0].senses.length,4);
 assert.equal(lookup('それを',source).likely,undefined);
 assert.equal(lookup('会話を',source).likely,undefined);
});
test('comparisons reject wrong readings, alien senses and unsupported restrictions',()=>{
 const a={...meanings[1],restrictions:[{type:'stagr',value:'かける'}]};
 const other={form:'掛ける',reading:'あ'};
 const source={...entry,pairs:[other,pair],senses:[a]};
 const gloss=a.glosses[0].text;
 const ref={...hit,meaningSense:a.id,matchedMeaning:gloss};
 assert.equal(comparisonHeadword(source,a)?.pair.reading,'かける');
 assert.equal(relatedFinding(source,ref,gloss)?.sense.id,a.id);
 for(const bad of [{reading:'あ'},{meaningSense:7},{id:3},{matchedMeaning:'other'}])
  assert.equal(relatedFinding(source,{...ref,...bad},gloss),undefined);
 assert.equal(relatedFinding(source,ref,'unrelated'),undefined);
 assert.equal(finding(entry,a,other),undefined);
 assert.equal(finding(entry,{...a,restrictions:[{type:'unresolved',value:'?'}]},pair),undefined);
});

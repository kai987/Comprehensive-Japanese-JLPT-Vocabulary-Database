/** Invented entries only. Shared by SDK tests and browser presentation probes. */
import {createHash} from 'node:crypto';
import {createVocabularyClient,japaneseTargetHash} from '../../public/sdk/v1/client.mjs';

export function canonical(value){
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
 if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
 return JSON.stringify(value);
}
export const hash=value=>createHash('sha256').update(canonical(value)).digest('hex');
export function rehashLearning(row){const {contentHash,...body}=row;return {...body,contentHash:hash(body)}}

export async function learningFixtureEntry(id=41){
 const pairs=[{form:'仮項目乙',reading:'かりこうもくおつ'},{form:'仮項目甲',reading:'かりこうもくこう'}];
 const entry={id,forms:['仮項目甲','仮項目乙'],readings:['かりこうもくこう','かりこうもくおつ'],pairs,
  senses:[{id:1,pos:['n'],glosses:[{lang:'eng',text:'first synthetic meaning',kind:null}],restrictions:[{type:'stagk',value:'仮項目甲'}],notes:[]},
   {id:2,pos:['n'],glosses:[],restrictions:[{type:'stagk',value:'仮項目乙'}],notes:[]}],
  examples:[{sense:1,ja:'合成例文の一つ目。',en:'A separate core example.',source_type:'fixture',source_id:'independent',target:'仮項目甲'}]};
 const sources=['wordnet','wordnet_english','verb_handbook','jmdict_ja_supplement'].map(id=>({id,name:'Synthetic '+id,version:'fixture',url:'https://example.invalid/'+id,license:'CC BY-SA 4.0',licenseUrl:'https://creativecommons.org/licenses/by-sa/4.0/',licenseText:'Synthetic attribution fixture.',attribution:'Invented test content.',modifications:'Invented fixture, not a dictionary quotation.'}));
 const definitions=[],notes=[];
 for(const sense of entry.senses){
  const targetHash=await japaneseTargetHash(entry,sense.id),scope=[pairs[sense.id===1?1:0]];
  const body={source:'jmdict_ja_supplement',sourceEntry:String(id),sourceSense:String(sense.id),targetHash,text:'合成試験用の説明 '+sense.id+'。',examples:sense.id===1?['合成例文の一つ目。','合成例文の二つ目。','合成例文の三つ目。']:[],method:'ai_assisted'};
  const definition={...body,key:`jmdict_ja_supplement:${id}:${sense.id}`,sourceHash:hash(body),pairs:scope,status:'supplement',sense:sense.id,reviewStatus:'unreviewed'};
  definitions.push(definition);
  notes.push(rehashLearning({id,sense:sense.id,definitionKey:definition.key,definitionHash:definition.sourceHash,targetHash,pairs:scope,
   explanationZh:'用于学习补充测试的中文说明 '+sense.id+'。',usageZh:'用于独立验证用法说明的显示。',
   collocations:[{ja:'合成項目を示す',zh:'展示合成测试项目'}],distinctionZh:'此处是合成测试辨析，不对应真实词典内容。',
   exampleTranslations:body.examples.map((ja,i)=>({ja,zh:'第 '+(i+1)+' 条项目例句的合成译文。'})),method:'ai_assisted',reviewStatus:'unreviewed'}));
 }
 return {entry,definitions,notes,sources,enriched:{...entry,japaneseDefinitions:definitions,japaneseSources:sources,japaneseStatus:'available',japaneseLearningNotes:notes,japaneseLearningStatus:'available'}};
}

export async function learningCatalogFixture({version='6'.repeat(20),capability=true}={}){
 const f=await learningFixtureEntry(),id=f.entry.id,missing={...f.entry,id:id+1};
 const metadata={mode:'public',version,snapshot:'7'.repeat(64),created:'2026-12-09',entries:2,sources:['dictionary'],credits:{dictionary:'Invented fixture'},license:'fixture',
  japaneseIndex:1,japaneseBucketCount:256,japaneseEntryCount:1,japaneseDefinitionCount:2,japaneseCandidateCount:0,japaneseSupplementCount:2,japaneseReviewedCount:0,
  ...(capability?{japaneseLearning:1,japaneseLearningEntryCount:1,japaneseLearningNoteCount:2}:{})};
 const data=new Map(),calls=[],failed=new Set();
 const set=(path,value)=>data.set(path,JSON.stringify(value));
 set('manifest.json',metadata);set(version+'/search/0.json',[]);
 set(version+'/entries/'+id%1024+'.json',[f.entry]);set(version+'/entries/'+missing.id%1024+'.json',[missing]);
 set(version+'/japanese/index.json',Array.from({length:256},(_,i)=>[i,i===id%256?1:0,i===id%256?2:0]));
 set(version+'/japanese/sources.json',f.sources);set(version+'/japanese/entries/'+id%256+'.json',[{id,definitions:f.definitions}]);
 set(version+'/japanese-learning.json',f.notes);
 function seal(){
  const files=Object.fromEntries([...data].filter(([p])=>p!=='catalog-integrity.json').map(([p,body])=>[p,{bytes:Buffer.byteLength(body),sha256:createHash('sha256').update(body).digest('hex')}]));
  set('catalog-integrity.json',{schema:1,producer:'8'.repeat(64),files});
 }
 seal();
 const fetchImpl=async input=>{const path=String(input).split('/data/')[1]??'';calls.push(path);return data.has(path)&&!failed.has(path)?new Response(data.get(path)):new Response('',{status:503})};
 return {...f,metadata,version,missing,data,set,seal,calls,failed,fetchImpl,client:createVocabularyClient({baseUrl:'https://example.invalid/',fetchImpl})};
}

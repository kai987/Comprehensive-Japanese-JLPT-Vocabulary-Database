import test from 'node:test';
import assert from 'node:assert/strict';
import type {Entry,Sense} from '../src/catalog.ts';
import type {JapaneseDefinition} from '../src/japanese-definitions.ts';
import {exampleCoverage,readableSenses} from '../src/readable-senses.ts';

const sense=(id:number,text=''):Sense=>({id,pos:['n'],restrictions:[],notes:[],glosses:text?[{lang:'eng',text,kind:null}]:[]});
const entry:Entry={id:1,forms:['例'],readings:['れい'],pairs:[{form:'例',reading:'れい'}],senses:[sense(2),sense(5,'example'),sense(9),sense(11),sense(14)]};
test('readable senses retain sparse original IDs, standalone examples and current-language text',()=>{
 const input:Entry={...entry,translations:[{master_sense:11,glosses:[{text:'中文说明'}],review_status:'source_unreviewed'}],examples:[{sense:9,ja:'例を挙げる。',en:'Give an example.',source_type:'test',source_id:'1',target:''}]};
 const before=JSON.stringify(input);
 assert.deepEqual(readableSenses(input,'ja').readable.map(row=>row.id),[5,9,11]);
 assert.deepEqual(readableSenses(input,'en').readable.map(row=>row.id),[5,9]);
 assert.deepEqual(readableSenses(input,'en').emptyIds,[2,11,14]);
 assert.equal(readableSenses(input,'ja').readable[0],input.senses[1]);
 assert.equal(JSON.stringify(input),before);
});
test('assigned Japanese text is readable only in Japanese, unaligned references do not create senses',()=>{
 const definition={sense:2,status:'supplement',text:'事柄を具体的に示すもの。',examples:[]} as JapaneseDefinition;
 const input={...entry,japaneseDefinitions:[definition,{...definition,sense:14,status:'candidate' as const}]};
 assert.deepEqual(readableSenses(input,'ja').readable.map(row=>row.id),[2,5]);
 assert.deepEqual(readableSenses(input,'zh').readable.map(row=>row.id),[5]);
});
test('whitespace and empty examples do not consume a readable row',()=>{
 const input:Entry={...entry,senses:[sense(2,'  ')],examples:[{sense:2,ja:' ',en:' ',source_type:'test',source_id:'1',target:''}]};
 assert.deepEqual(readableSenses(input,'ja'),{readable:[],emptyIds:[2]});
});

test('example coverage counts visible senses once, excludes candidates and distinguishes hidden Japanese examples',()=>{
 const definition={sense:5,status:'supplement',text:'説明',examples:['例です。']} as JapaneseDefinition;
 const example={sense:9,ja:'例を挙げる。',en:'Give an example.',source_type:'test',source_id:'1',target:''};
 const input:Entry={...entry,levels:[{level:'N1',source:'fixture'}],senses:[sense(2),sense(5,'example'),sense(9),sense(11,'test')],
  examples:[example,example,{...example,sense:11,ja:' '}],japaneseDefinitions:[definition,{...definition,sense:11,status:'candidate'}]};
 const coverage=(language:'ja'|'zh'|'en')=>exampleCoverage(input,language,readableSenses(input,language).readable);
 assert.deepEqual(coverage('ja'),{shown:2,total:3,missing:[11],hidden:[]});
 assert.deepEqual(coverage('zh'),{shown:1,total:3,missing:[11],hidden:[5]});
 input.japaneseLearningNotes=[{id:1,sense:5,exampleTranslations:[{ja:'例です。',zh:'这是例子。'}]} as NonNullable<Entry['japaneseLearningNotes']>[number]];
 assert.deepEqual(coverage('zh'),coverage('ja'));
 assert.deepEqual(coverage('en'),{shown:1,total:3,missing:[11],hidden:[5]});
 input.japaneseLearningStatus='error';
 assert.equal(coverage('zh'),null);
 input.japaneseLearningStatus='available';
 input.japaneseStatus='error';
 assert.equal(coverage('ja'),null);
 assert.equal(exampleCoverage(entry,'ja',entry.senses),null);
});

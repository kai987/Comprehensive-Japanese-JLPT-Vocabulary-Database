import test from 'node:test';
import assert from 'node:assert/strict';
import {norm,choose,kanaPage,KANA_ROWS} from '../src/catalog.ts';
import type {IndexRow} from '../src/catalog.ts';
test('kana and width normalization',()=>assert.equal(norm(' ｶﾀｶﾅ '),'かたかな'));
test('exact first; reading, level and duplicate filters',()=>{
 const rows:IndexRow[]=[['甲乙',2,'甲乙','こうおつ','こうおつ','N2'],['甲',1,'甲','こう','こう','N1'],['甲',1,'甲','こう','こう','N1']];
 assert.deepEqual(choose(rows,'甲').map(x=>x.id),[1,2]);
 assert.deepEqual(choose(rows,'甲','コウ','N1').map(x=>x.id),[1]);
 assert.deepEqual(choose(rows,'甲','','N3'),[]);
});

test('gojuon groups and complete level-filtered pagination',()=>{
 assert.equal(KANA_ROWS.flat().filter(Boolean).length,47);
 const rows=Array.from({length:125},(_,i):[number,string,string,string]=>[i,'あ','あ',i%2?'N1':'N2']);
 const p1=kanaPage(rows,'N1',1),p2=kanaPage(rows,'N1',2);
 assert.equal(p1.total,62);assert.equal(p1.items.length,60);assert.deepEqual(p2.items.map(x=>x.id),[121,123]);
 assert.equal(kanaPage(rows,'',99).page,3);
 assert.equal(kanaPage(rows,'N3',2).total,0);assert.equal(kanaPage(rows,'N3',2).page,1);
});

test('word-type filter applies before search limit and kana pagination',()=>{
 const rows:IndexRow[]=Array.from({length:100},(_,i)=>['か',i,'か','か','か','N1']);
 assert.deepEqual(choose(rows,'か','','N1',2,new Set([70,71,72])).map(x=>x.id),[70,71]);
 const k=rows.map((r):[number,string,string,string]=>[r[1],r[2],r[3],r[5]]);
 assert.equal(kanaPage(k,'N1',1,new Set([61,62])).total,2);
 assert.deepEqual(kanaPage(k,'N1',1,new Set([61,62])).items.map(x=>x.id),[61,62]);
});

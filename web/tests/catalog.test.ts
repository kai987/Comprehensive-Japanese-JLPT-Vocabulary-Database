import test from 'node:test';
import assert from 'node:assert/strict';
import {norm,choose} from '../src/catalog.ts';
import type {IndexRow} from '../src/catalog.ts';
test('kana and width normalization',()=>assert.equal(norm(' ｶﾀｶﾅ '),'かたかな'));
test('exact first; reading, level and duplicate filters',()=>{
 const rows:IndexRow[]=[['甲乙',2,'甲乙','こうおつ','こうおつ','N2'],['甲',1,'甲','こう','こう','N1'],['甲',1,'甲','こう','こう','N1']];
 assert.deepEqual(choose(rows,'甲').map(x=>x.id),[1,2]);
 assert.deepEqual(choose(rows,'甲','コウ','N1').map(x=>x.id),[1]);
 assert.deepEqual(choose(rows,'甲','','N3'),[]);
});

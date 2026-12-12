import test from 'node:test';
import assert from 'node:assert/strict';
import {bindExercise,dictationSet,matchesReading} from '../src/dictation.ts';
import type {Entry} from '../src/catalog.ts';
import {levels} from '../src/practice.ts';
import {norm} from '../src/catalog.ts';

test('25 fixed, distinct source targets, five per level and scoped to one installed pack',()=>{
 const rows=levels.flatMap(level=>{
  const prompts=dictationSet(level);
  assert.equal(prompts.length,5);
  assert.deepEqual(prompts,dictationSet(level,level));
  for(const other of levels.filter(l=>l!==level))assert.deepEqual(dictationSet(level,other),[]);
  return prompts;
 });
 assert.equal(new Set(rows.map(p=>p.source)).size,25);
 assert.equal(new Set(rows.map(p=>p.id)).size,25);
 assert.deepEqual(dictationSet('all'),[]);
 for(const row of rows){
  assert.match(row.source,/^[0-9]+$/);
  assert.equal(row.ja.split(row.form).length,2);
  assert.equal(row.kana.split(row.reading).length,2);
  assert.match(row.kana,/^[ぁ-ゖァ-ヶー]+。$/u);
  const katakana=norm(row.reading).replace(/[ぁ-ゖ]/g,c=>String.fromCharCode(c.charCodeAt(0)+96));
  assert.ok(matchesReading(' '+katakana+' ',row));
  assert.ok(matchesReading(row.reading.normalize('NFD'),row));
  assert.ok(!matchesReading(row.form,row));
  assert.ok(!matchesReading('',row));
 }
});
test('IME width variants work without guessing voicing, long vowels or small kana',()=>{
 const rows=dictationSet('N5');
 assert.ok(matchesReading('ｻﾞｯｼ',rows[4]));
 assert.ok(!matchesReading('ざつし',rows[4]));
 assert.ok(!matchesReading('さっし',rows[4]));
 assert.ok(!matchesReading('たいふ',dictationSet('N4')[3]));
 assert.ok(!matchesReading('しゆくだい',rows[1]));
});

test('a source change, incompatible pair or restriction withholds the prompt',()=>{
 const text=dictationSet('N5')[0];
 const {id,form,reading,level,sense,source,ja}=text;
 const example={source_id:source,source_type:'tat',ja,sense,target:form,en:''};
 const entry={id,levels:[{level}],pairs:[{form,reading}],examples:[example],
  senses:[{id:sense,restrictions:[]}],pitchAccents:[
   {form,reading,senseIds:[sense]},{form,reading,senseIds:[sense,2]},
   {form,reading,senseIds:[2]},{form:'別',reading,senseIds:[sense]},
   {form,reading:'あるき',senseIds:[sense]}]} as unknown as Entry;
 const bound=bindExercise(text,entry);
 assert.deepEqual(bound?.entry.pitchAccents,entry.pitchAccents?.slice(0,2));
 assert.deepEqual(bindExercise(text,{...entry,pitchAccents:[]})?.entry.pitchAccents,[]);
 for(const change of [{id:1},{levels:[]},{pairs:[]},{examples:[]},{senses:[]},{examples:[example,example]},
  {senses:[{id:sense,restrictions:[{type:'stagr',value:'ほか'}]}]},
  ...[{ja:'別の文。'},{source_type:'project'},{target:'別'},{sense:2},{source_id:'1'}].map(x=>({examples:[{...example,...x}]}))]){
  assert.equal(bindExercise(text,{...entry,...change} as Entry),undefined);
 }
});

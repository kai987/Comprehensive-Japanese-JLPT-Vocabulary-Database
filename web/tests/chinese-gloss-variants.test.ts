import test from 'node:test';
import assert from 'node:assert/strict';
import {chineseGlossPairRule,glossVariantText,isChineseGlossPairs} from '../src/chinese-gloss-variants.ts';

test('closed hyphen phrases and independent lowercase icecream tokens keep all other text',()=>{
 for(const [source,target,rule] of [
  ['computer human interface','computer-human interface','hyphen_phrase'],
  ['room-service','room service','hyphen_phrase'],
  ['icecream cone popular in Akita Prefecture','ice cream cone popular in Akita Prefecture','ice_cream'],
  ['thick toast with honey (and often with fruit, icecream, etc.)','thick toast with honey (and often with fruit, ice cream, etc.)','ice_cream']
 ]){
  assert.equal(chineseGlossPairRule(source,target),rule);
  assert.equal(chineseGlossPairRule(target,source),rule);
 }
 for(const [left,right] of [['re-sign','resign'],['pitch black','pitch-black'],['a room-service','a room service'],['ICECREAM','ice cream'],['Icecream','Ice cream'],['icecream','gelato']]){
  assert.equal(chineseGlossPairRule(left,right),undefined,left);
 }
 for(const token of ['a','é','𠀀','\u0301','1','_','-','‐','—',"'",'’']){
  for(const text of [token+'icecream','icecream'+token])assert.equal(glossVariantText(text),text,text);
 }
});

test('approximate dates require balanced parentheses, ASCII dates and explicit era or century',()=>{
 for(const [source,target] of [
  ['Hitachi Fudoki (description; approx. 720 CE)','Hitachi Fudoki (description; ca. 720 CE)'],
  ['Mahabharata (Sanskrit Hindu epic, circa 400 CE)','Mahabharata (Sanskrit Hindu epic, ca. 400 CE)'],
  ['The Art of War (military text; c. 5th century BCE)','The Art of War (military text; ca. 5th century BCE)'],
  ['Omoro Sōshi (songs from c. 12th century)','Omoro Sōshi (songs from ca. 12th century)'],
  ['text ((c. 12th century))','text ((ca. 12th century))']
 ]){
  assert.equal(chineseGlossPairRule(source,target),'approximate_date');
  assert.equal(chineseGlossPairRule(target,source),'approximate_date');
 }
 for(const text of [
  'text circa 400 CE','text (circa 400 CE','text ) (circa 400 CE)',
  'text (c. 400)','text (c. 400 AD)','text (c. 400 BC)','text (c. ４００ CE)',
  'text (abc.c. 400 CE)','text (éc. 400 CE)','text (c. 400 CEextra)',
  'text (c. 400 CE_suffix)','text (c. 400 CE-like)','text (Circa 400 CE)'
 ])assert.equal(glossVariantText(text),text,text);
 for(const [source,target] of [
  ['text (c. 400 CE)','text (ca. 401 CE)'],['text (c. 400 CE)','text (ca. 400 BCE)'],
  ['text (c. 5th century)','text (ca. 6th century)'],['text (c. 400 CE)','text (400 CE)']
 ])assert.equal(chineseGlossPairRule(source,target),undefined);
});

test('full one-to-one evidence rejects kind collisions, mixed-rule pairs and fabricated rules',()=>{
 const row={kind:'',source:'icecream',target:'ice cream',rule:'ice_cream'};
 assert.equal(isChineseGlossPairs([row]),true);
 assert.equal(isChineseGlossPairs([row,{...row,kind:'lit'}]),true,'different kinds are never collapsed');
 for(const rows of [
  [{...row,rule:'exact'}],[{...row,rule:'unknown'}],[{...row,kind:null}],
  [{...row,source:' icecream'}],[{...row,target:'ice  cream'}],[{...row,extra:'unexpected'}],
  [{kind:'',source:'ice cream',target:'ice cream',rule:'exact'},row],
  [{kind:'',source:'ice cream',target:'icecream',rule:'ice_cream'},row],
  [{kind:'',source:'icecream (c. 400 CE)',target:'ice cream (ca. 400 CE)',rule:'ice_cream'}]
 ])assert.equal(isChineseGlossPairs(rows),false,JSON.stringify(rows));
 for(const space of ['\n','\t','\u001C','\u0085','\uFEFF','\u00A0']){
  assert.equal(isChineseGlossPairs([{...row,source:'sweet'+space+'icecream',target:'sweet'+space+'ice cream'}]),false,'both Python and JS whitespace must already be normalized');
 }
 assert.equal(isChineseGlossPairs([{...row,source:'cafe\u0301 icecream',target:'café ice cream'}]),false,'decomposed NFC evidence is not accepted');
 assert.equal(glossVariantText('icecream (c. 400 CE)'),'ice cream (ca. 400 CE)','composition is retained only for collision/competition detection');
});

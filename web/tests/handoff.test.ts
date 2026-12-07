import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewAddLink,reviewHomeLink,readDictionaryRoute,verifyReviewTarget} from '../src/handoff.mjs';
import {cardKey,signature,makeCard} from '../src/review.ts';
import type {Entry} from '../src/catalog.ts';
const snapshot='a'.repeat(64),version='b'.repeat(20);
const entry:Entry={id:1,forms:['紙'],readings:['かみ'],pairs:[{form:'紙',reading:'かみ'},{form:'かみ',reading:'かみ'}],senses:[{id:1,pos:['n'],glosses:[{lang:'eng',kind:null,text:'paper'}],notes:[],restrictions:[]}]};
test('handoff is a private fragment, validated reference and confirmed card identity',async()=>{
 const fingerprint=await signature(entry);
 const ref={schema:1 as const,ent_seq:1,form:'紙',reading:'カミ',snapshot,version,fingerprint,key:cardKey(1,'紙','かみ')};
 const url=new URL(reviewAddLink(ref,'it-daily'));assert.equal(url.search,'');
 const route=readDictionaryRoute(url);assert.equal(route.kind,'add');
 if(route.kind!=='add')throw Error('Expected add route');
 const match=verifyReviewTarget(route.target,entry,{snapshot,version},fingerprint);
 assert.equal(match.status,'exact');if(!('pair' in match))throw Error('Expected pair');
 assert.equal((await makeCard(entry,match.pair,snapshot)).key,ref.key);
 assert.equal(verifyReviewTarget(route.target,entry,{snapshot:'c'.repeat(64),version},fingerprint).status,'unchanged');
 assert.equal(verifyReviewTarget(route.target,entry,{snapshot,version},'c'.repeat(64)).status,'changed');
 assert.equal(verifyReviewTarget(route.target,{...entry,pairs:[]},{snapshot,version},fingerprint).status,'unavailable');
 assert.throws(()=>reviewAddLink({...ref,key:'bad'},'n1'));
 url.hash+='&entry=2';assert.equal(readDictionaryRoute(url).kind,'invalid');
});
test('central review and existing public lookup routes',()=>{
 assert.equal(readDictionaryRoute(reviewHomeLink()).kind,'review');
 assert.deepEqual(readDictionaryRoute('https://example.invalid/?entry=1'),{kind:'entry',id:1});
 assert.deepEqual(readDictionaryRoute('https://example.invalid/?q=紙&reading=かみ'),{kind:'search',word:'紙',reading:'かみ'});
 assert.equal(readDictionaryRoute('https://example.invalid/#review-add?entry=1').kind,'invalid');
 assert.equal(readDictionaryRoute('https://example.invalid/?entry=-1').kind,'invalid');
});

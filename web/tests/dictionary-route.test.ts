import test from 'node:test';
import assert from 'node:assert/strict';
import {createDictionaryNavigation,navigationUrl,readNavigation} from '../src/dictionary-route.ts';
import type {DictionaryRoute} from '../src/dictionary-route.ts';
import {readDictionaryRoute,verifyReviewTarget} from '../src/handoff.mjs';

test('selected entry, search, reading-only input and every filter round-trip in the URL',()=>{
 const routes:DictionaryRoute[]=[
  {kind:'entry',id:1424270},
  {kind:'search',word:'中国',reading:'ちゅうごく',level:'N1',pos:'noun'},
  {kind:'search',word:'',reading:'あい',level:'',pos:''},
  {kind:'browse',kana:'あ',level:'N1',pos:'verb',page:2},
  {kind:'browse',kana:'all',level:'',pos:'adj-i',page:1},
  {kind:'browse',kana:'other',level:'N5',pos:'',page:9},
  {kind:'review'},{kind:'ranked'}
 ];
 for(const route of routes){
  const url=navigationUrl('https://example.invalid/dictionary/?entry=1#review',route);
  assert.deepEqual(readNavigation(url),route);
  assert.equal(url.origin,'https://example.invalid');assert.equal(url.pathname,'/dictionary/');
 }
 assert.deepEqual(readNavigation('https://example.invalid/?q=紙'),{kind:'search',word:'紙',reading:'',level:'',pos:''});
 assert.deepEqual(readNavigation('https://example.invalid/?level=N2&pos=noun'),{kind:'browse',kana:'all',level:'N2',pos:'noun',page:1});
});

test('invalid navigation cannot manufacture unsupported indexes or ambiguous state',()=>{
 for(const query of [
  'entry=1&entry=2','entry=-1','q=紙&q=火','q=紙&level=N6','q=紙&pos=private',
  'view=browse&kana=unknown','view=browse&kana=all&page=0','view=browse&page=1.5',
  'view=browse&page=1000000000','view=search','q=%20','reading=%20','view=invalid'
 ])assert.deepEqual(readNavigation('https://example.invalid/?'+query),{kind:'invalid'},query);
 assert.equal(readNavigation('https://example.invalid/#review-add?entry=1').kind,'invalid');
});

test('same-document handoff navigation keeps proof private and uses the original identity checks',()=>{
 const target={ent_seq:1,form:'紙',reading:'かみ',snapshot:'a'.repeat(64),version:'b'.repeat(20),fingerprint:'c'.repeat(64),source:'n1' as const};
 const url=navigationUrl('https://example.invalid/dictionary/?q=old',{kind:'add',target});
 assert.equal(url.search,'');assert.match(url.hash,/^#review-add\?/);
 assert.deepEqual(readNavigation(url),{kind:'add',target});
 assert.deepEqual(readDictionaryRoute(url),{kind:'add',target});
 assert.equal(verifyReviewTarget(target,{id:1,pairs:[{form:'紙',reading:'かみ'}]},{snapshot:target.snapshot,version:target.version},target.fingerprint).status,'exact');
 assert.equal(verifyReviewTarget(target,{id:2,pairs:[{form:'紙',reading:'かみ'}]},{snapshot:target.snapshot,version:target.version},target.fingerprint).status,'unavailable');
 assert.equal(verifyReviewTarget(target,{id:1,pairs:[{form:'紙',reading:'かみ'}]},{snapshot:target.snapshot,version:target.version},'d'.repeat(64)).status,'changed');
});

test('back, forward and hash changes apply once, while explicit writes do not replay themselves',()=>{
 const events=new EventTarget(),location={href:'https://example.invalid/?entry=1'},urls=[location.href];let cursor=0;
 const history={
  pushState(_data:unknown,_unused:string,url:URL|string|null){urls.splice(cursor+1);urls.push(String(url));cursor++;location.href=urls[cursor];},
  replaceState(_data:unknown,_unused:string,url:URL|string|null){urls[cursor]=String(url);location.href=urls[cursor];}
 };
 const fake={location,history,addEventListener:events.addEventListener.bind(events),removeEventListener:events.removeEventListener.bind(events)};
 const observed:DictionaryRoute[]=[];
 const nav=createDictionaryNavigation(fake as unknown as Window,route=>observed.push(route));
 nav.write({kind:'entry',id:2});nav.write({kind:'entry',id:2});
 assert.equal(urls.length,2);assert.equal(location.href,'https://example.invalid/?entry=2');assert.deepEqual(observed,[]);
 cursor--;location.href=urls[cursor];events.dispatchEvent(new Event('popstate'));events.dispatchEvent(new Event('hashchange'));
 assert.deepEqual(observed,[{kind:'entry',id:1}]);
 cursor++;location.href=urls[cursor];events.dispatchEvent(new Event('popstate'));
 assert.deepEqual(observed.at(-1),{kind:'entry',id:2});
 location.href='https://example.invalid/#review';events.dispatchEvent(new Event('hashchange'));events.dispatchEvent(new Event('popstate'));
 assert.equal(observed.length,3);assert.deepEqual(observed.at(-1),{kind:'review'});
 nav.write({kind:'browse',kana:'all',level:'N1',pos:'',page:1},true);assert.equal(urls.length,2);
 nav.dispose();location.href='https://example.invalid/?entry=3';events.dispatchEvent(new Event('popstate'));assert.equal(observed.length,3);
});

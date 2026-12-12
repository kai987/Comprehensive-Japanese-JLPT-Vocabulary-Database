import {KANA_ROWS,POS_OPTIONS} from './catalog.ts';
import {readDictionaryRoute} from './handoff.mjs';
import type {ReviewTarget} from './handoff.mjs';

export type LearnRoute={kind:'learn';level?:string;lesson?:number};
export type ReviewRoute={kind:'review';panel?:'practice'|'progress'|'exam';level?:string};
export type DictionaryRoute=
 | {kind:'default'|'invalid'|'ranked'}
 | LearnRoute|ReviewRoute
 | {kind:'entry';id:number}
 | {kind:'add';target:ReviewTarget}
 | {kind:'search';word:string;reading:string;level:string;pos:string;meaning?:true|'en'}
 | {kind:'browse';kana:string;level:string;pos:string;page:number};
const levels=new Set(['','N1','N2','N3','N4','N5']);
const positions=new Set<string>(POS_OPTIONS.map(p=>p.id));
const groups=new Set(['all',...KANA_ROWS.flat().filter(Boolean)]);
const word=(text:string)=>text.length<=100&&!!text.trim();

/** Preserve the existing private handoff parser and add bookmarkable filters. */
export function readNavigation(input:URL|string):DictionaryRoute{
 const url=input instanceof URL?input:new URL(input),params=url.searchParams;
 if(url.hash.startsWith('#learn')||url.hash.startsWith('#review/')){
  if(url.search)return {kind:'invalid'};
  if(url.hash==='#learn')return {kind:'learn'};
  if(url.hash==='#review/exam')return {kind:'review',panel:'exam'};
  if(url.hash==='#review/progress')return {kind:'review',panel:'progress'};
  const lesson=/^#learn\/(N[1-5])(?:\/([1-9]\d{0,3}))?$/.exec(url.hash);
  if(lesson)return {kind:'learn',level:lesson[1],...(lesson[2]?{lesson:Number(lesson[2])}:{})};
  const practice=/^#review\/practice\/(N[1-5])$/.exec(url.hash);
  if(practice)return {kind:'review',panel:'practice',level:practice[1]};
  return {kind:'invalid'};
 }
 if(url.hash==='#review'||url.hash.startsWith('#review-add')||params.has('entry')||params.get('mode')==='review'){
  if(params.getAll('entry').length>1)return {kind:'invalid'};
  const route=readDictionaryRoute(url);
  return route.kind==='search'?{...route,level:'',pos:''}:route;
 }
 for(const key of ['view','q','reading','level','pos','kana','page','meaning'])if(params.getAll(key).length>1)return {kind:'invalid'};
 const view=params.get('view'),level=params.get('level')??'',pos=params.get('pos')??'',meaning=params.get('meaning');
 if(meaning!==null&&(meaning!=='zh'&&meaning!=='en'||!params.get('q')?.trim()||view&&view!=='search'||params.has('kana')||params.has('page')))return {kind:'invalid'};
 if(!levels.has(level)||!positions.has(pos))return {kind:'invalid'};
 if(view==='ranked')return {kind:'ranked'};
 if(view==='browse'||params.has('kana')||params.has('page')){
  const kana=params.get('kana')??'all',rawPage=params.get('page')??'1';
  if(view&&view!=='browse'||!groups.has(kana)||!(/^[1-9][0-9]{0,8}$/).test(rawPage))return {kind:'invalid'};
  return {kind:'browse',kana,level,pos,page:Number(rawPage)};
 }
 const q=params.get('q')??'',reading=params.get('reading')??'';
 if(view&&view!=='search')return {kind:'invalid'};
 if(q||reading||view==='search'){
  if((!q&&!reading)||(q&&!word(q))||(reading&&!word(reading)))return {kind:'invalid'};
  return {kind:'search',word:q,reading,level,pos,...(meaning==='zh'?{meaning:true as const}:meaning==='en'?{meaning:'en' as const}:{})};
 }
 if(params.has('level')||params.has('pos'))return {kind:'browse',kana:'all',level,pos,page:1};
 return {kind:'default'};
}

/** Only public dictionary state enters the URL; handoff proofs stay in its fragment. */
export function navigationUrl(current:URL|string,route:DictionaryRoute){
 const url=new URL(current);url.search='';url.hash='';
 const p=url.searchParams;
 if(route.kind==='entry')p.set('entry',String(route.id));
 else if(route.kind==='learn')url.hash='learn'+(route.level?'/'+route.level:'')+(route.lesson?'/'+route.lesson:'');
 else if(route.kind==='review')url.hash=route.panel==='practice'?'review/practice/'+route.level:route.panel==='progress'?'review/progress':route.panel==='exam'?'review/exam':'review';
 else if(route.kind==='ranked')p.set('view','ranked');
 else if(route.kind==='search'){
  if(route.word)p.set('q',route.word);if(route.reading)p.set('reading',route.reading);if(route.meaning)p.set('meaning',route.meaning==='en'?'en':'zh');
  if(route.level)p.set('level',route.level);if(route.pos)p.set('pos',route.pos);
 }else if(route.kind==='browse'){
  p.set('view','browse');p.set('kana',route.kana);
  if(route.level)p.set('level',route.level);if(route.pos)p.set('pos',route.pos);
  if(route.page!==1)p.set('page',String(route.page));
 }else if(route.kind==='add'){
  const t=route.target;
  url.hash='review-add?'+new URLSearchParams({entry:String(t.ent_seq),form:t.form,reading:t.reading,snapshot:t.snapshot,version:t.version,fingerprint:t.fingerprint,source:t.source});
 }
 return url;
}

type NavigationWindow=Pick<Window,'location'|'history'|'addEventListener'|'removeEventListener'>;
/** History traversal may emit both events; apply each distinct URL only once. */
export function createDictionaryNavigation(browser:NavigationWindow,onNavigate:(route:DictionaryRoute)=>void){
 let observed=browser.location.href;
 const changed=()=>{
  if(browser.location.href===observed)return;
  observed=browser.location.href;onNavigate(readNavigation(observed));
 };
 browser.addEventListener('popstate',changed);browser.addEventListener('hashchange',changed);
 return {
  current:()=>readNavigation(browser.location.href),
  write(route:DictionaryRoute,replace=false){
   const url=navigationUrl(browser.location.href,route);
   if(url.href!==browser.location.href)browser.history[replace?'replaceState':'pushState'](null,'',url);
   observed=browser.location.href;
  },
  dispose(){browser.removeEventListener('popstate',changed);browser.removeEventListener('hashchange',changed);}
 };
}

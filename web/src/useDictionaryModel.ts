import {settingsChanged} from './progress-settings.ts';
import {useEffect,useRef,useState} from 'react';
import type {FormEvent,ComponentType} from 'react';
import {createSearchDraft} from './search-draft.ts';
import {manifest,ranked,posLabel} from './catalog.ts';
import {search,detail,browse} from './catalog-client.ts';
import type {Manifest,Hit,Entry,BrowsePage,SearchMode} from './catalog.ts';
import {applyTheme,readTheme} from './theme.ts';
import type {Theme} from './theme.ts';
import {verifyReviewTarget} from './handoff.mjs';
import type {ReviewTarget,Pair} from './handoff.mjs';
import {signature} from './entry-signature.ts';
import {createLatestRequest} from './request-queue.ts';
import {createDictionaryNavigation} from './dictionary-route.ts';
import type {DictionaryRoute,LearnRoute,ReviewRoute} from './dictionary-route.ts';
type NavigationAction='push'|'replace'|'none';
type StudyView=ComponentType<{meta:Manifest;destination?:ReviewRoute;navigate:(route:ReviewRoute)=>void}>;
let studyModule:Promise<StudyView>|undefined;
function loadStudy(){
 if(!studyModule)studyModule=import('./Study.tsx').then(m=>m.StudyPanel).catch(e=>{studyModule=undefined;throw e});
 return studyModule;
}
export function preloadStudy(){void loadStudy().catch(()=>{})}
export function useDictionaryModel(){
 const [searchMode,setSearchMode]=useState<SearchMode>('auto');
 const [hints,showHints]=useState(()=>{try{return localStorage.getItem('jlpt-search-hints')!=='off'}catch{return true}});
 const hintPreference=useRef(hints);
 function setHints(value:boolean){
  hintPreference.current=value;showHints(value);
  try{localStorage.setItem('jlpt-search-hints',value?'on':'off')}catch{}
  if(meta&&searchMode==='auto'&&view==='search'&&dictionaryRoute.current?.kind==='search'){
   const {query,reading}=draft.get();
   if(query.trim())void run(meta,query,reading,level,pos);
  }
 }
 const [meta,setMeta]=useState<Manifest>(),[draft]=useState(createSearchDraft),[level,setLevel]=useState('N1');
 const [hits,setHits]=useState<Hit[]>([]),[entry,setEntry]=useState<Entry>(),[error,setError]=useState(''),[busy,setBusy]=useState(false),[detailBusy,setDetailBusy]=useState(false),[heading,setHeading]=useState('词汇浏览');
 const [learningBusy,setLearningBusy]=useState(false);
 const [mode,updateMode]=useState<'dictionary'|'review'|'learn'>('dictionary'),[view,setView]=useState<'browse'|'search'|'ranked'>('browse');
 const [learnRoute,setLearnRoute]=useState<LearnRoute>({kind:'learn'});
 const [reviewRoute,setReviewRoute]=useState<ReviewRoute>({kind:'review'});
 const [StudyView,setStudyView]=useState<StudyView>(),[studyError,setStudyError]=useState('');
 const [kana,setKana]=useState('あ'),[pos,setPos]=useState(''),[pageInfo,setPageInfo]=useState<BrowsePage>();
 const [theme,setTheme]=useState<Theme>(readTheme);
 const [incoming,setIncoming]=useState<{pair:Pair;origin:string;exact:boolean}>();
 const [detailReveal,setDetailReveal]=useState<{isCurrent:()=>boolean}>();
 const requests=useRef(createLatestRequest()),selections=useRef(createLatestRequest());
 const request=useRef(0),selection=useRef(0),resultsRef=useRef<HTMLElement>(null),detailRef=useRef<HTMLElement>(null);
 const learningRequest=useRef(0);
 const navigation=useRef<ReturnType<typeof createDictionaryNavigation>>(undefined),dictionaryRoute=useRef<DictionaryRoute>(undefined);
 useEffect(()=>applyTheme(theme),[theme]);
 useEffect(()=>{
  const update=()=>{
   setTheme(readTheme());
   try{hintPreference.current=localStorage.getItem('jlpt-search-hints')!=='off';showHints(hintPreference.current)}catch{}
  };
  window.addEventListener(settingsChanged,update);
  return ()=>window.removeEventListener(settingsChanged,update);
 },[]);
 // Load asynchronously without a Suspense reveal delay; hover/focus may start it
 // earlier, but normal dictionary visits do not fetch FSRS.
 useEffect(()=>{
  if(mode!=='review'||StudyView)return;
  let active=true;setStudyError('');
  loadStudy().then(component=>{if(active)setStudyView(()=>component)}).catch(e=>{if(active)setStudyError(String(e))});
  return()=>{active=false};
 },[mode,StudyView]);
 // Entry data, result rows and their loading states commit together. Schedule
 // scrolling from this effect, so the target has its final entry layout rather
 // than the shorter placeholder used while the request was pending.
 useEffect(()=>{
  if(!entry||!detailReveal||mode!=='dictionary'||!window.matchMedia('(max-width: 760px)').matches)return;
  const frame=requestAnimationFrame(()=>{
   if(detailReveal.isCurrent())detailRef.current?.scrollIntoView({block:'start',behavior:'smooth'});
  });
  return()=>cancelAnimationFrame(frame);
 },[entry,detailReveal,mode]);
 function begin(){
  ++learningRequest.current;setLearningBusy(false);
  const token=++request.current;++selection.current;selections.current.cancel();const signal=requests.current.start();updateMode('dictionary');setBusy(true);setError('');setIncoming(undefined);setEntry(undefined);setDetailReveal(undefined);setDetailBusy(false);setHits([]);setPageInfo(undefined);return {token,signal};
 }
 function remember(route:DictionaryRoute,action:NavigationAction){
  if(route.kind!=='review'&&route.kind!=='learn'&&route.kind!=='invalid')dictionaryRoute.current=route;
  if(action!=='none')navigation.current?.write(route,action==='replace');
 }
 function revealDetail(current:()=>boolean){
  const selected=selection.current;
  // A new ticket also handles reopening the same cached Entry object.
  setDetailReveal({isCurrent:()=>current()&&selected===selection.current});
 }
 async function run(m:Manifest,q:string,r:string,l:string,p:string,ranking=false,action:NavigationAction='push',searchBy:SearchMode='auto'){
  l=m.offlineLevel??l;
  const {token,signal}=begin();setView(ranking?'ranked':'search');
  const meaningOnly=searchBy==='en'?'en':searchBy==='zh';
  const supported=m.mode==='public'&&(searchBy==='en'?m.englishSearch:m.chineseSearch)===1;
  setSearchMode(supported?searchBy:'auto');draft.set(q,r);setLevel(l);setPos(p);
  remember(ranking?{kind:'ranked'}:q.trim()||r.trim()?{kind:'search',word:q,reading:r,level:l,pos:p,...(meaningOnly?{meaning:meaningOnly}:{})}:{kind:'browse',kana:'all',level:l,pos:p,page:1},action);
  setHeading(ranking?'考试学习优先级':((searchBy==='en'?'英文释义：':meaningOnly?'中文释义：':'检索：')+(q.trim()||r.trim()||'全部')));
  try{const list=ranking?await ranked(signal):await search(m,q,r,l,p,signal,{hints:hintPreference.current,meaning:meaningOnly});if(token!==request.current)return;setHits(list);resultsRef.current?.scrollTo({top:0})}
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 async function loadBrowse(m:Manifest,g:string,l:string,p:string,page=1,action:NavigationAction='push',keepMode:SearchMode='auto'){
  l=m.offlineLevel??l;
  const {token,signal}=begin();setView('browse');setKana(g);draft.set('','');setSearchMode(keepMode);
  setLevel(l);setPos(p);remember({kind:'browse',kana:g,level:l,pos:p,page},action);
  setHeading(g==='all'?(p?posLabel(p):'全部词汇'):g==='other'?'其他读音':'「'+g+'」行词汇');
  try{
   const result=await browse(m,g,l,page,p,signal);if(token!==request.current)return;
   setPageInfo(result);setHits(result.items);
   if(result.page!==page){
    const shown=navigation.current?.current();
    const same=shown?.kind==='browse'&&shown.kana===g&&shown.level===l&&shown.pos===p&&shown.page===page;
    remember({kind:'browse',kana:g,level:l,pos:p,page:result.page},same?'replace':'none');
   }
   resultsRef.current?.scrollTo({top:0});
  }
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 async function openIncoming(m:Manifest,id:number,target?:ReviewTarget){
  const {token,signal}=begin();setView('search');setSearchMode('auto');setLevel('');setPos('');setKana(m.posIndex?'all':'あ');setHeading(target?'共通词库 · 复习确认':'词条详情');
  remember(target?{kind:'add',target}:{kind:'entry',id},'none');
  if(target){draft.set(target.form,target.reading)}
  try{
   const x=await detail(m,id,signal);if(token!==request.current)return;
   if(x.id!==id)throw Error('词条身份不一致');
   if(target){
    const checked=verifyReviewTarget(target,x,m,await signature(x));if(token!==request.current)return;
    if(checked.status==='changed'||checked.status==='unavailable'){
     setError('共享链接的词条已变化或表记读音不再适用。未写入任何复习记录，请使用上方检索重新核对。');return
    }
    if(!('pair' in checked))throw Error('无法确认词条');
    const origin=target.source==='it-daily'?'IT / AI 日报':'N1 沉浸式陪练';
    setIncoming({pair:checked.pair,origin,exact:checked.status==='exact'});
    setHits([{id,form:checked.pair.form,reading:checked.pair.reading}]);
   }else{
    const form=x.forms[0]??x.readings[0]??'',reading=x.readings[0]??'';
    draft.set(form,'');setHits([{id,form,reading}]);
   }
   setEntry(x);revealDetail(()=>token===request.current);
  }catch(e){if(token===request.current)setError('无法打开词条：'+String(e))}
  finally{if(token===request.current)setBusy(false)}
 }
 function applyRoute(m:Manifest,route:DictionaryRoute){
  if(route.kind==='learn'){setLearnRoute(route);updateMode('learn');return}
  if(route.kind==='review'){setReviewRoute(route);updateMode('review');return}
  if(route.kind==='add'){void openIncoming(m,route.target.ent_seq,route.target);return}
  if(route.kind==='entry'){void openIncoming(m,route.id);return}
  if(route.kind==='search'){void run(m,route.word,route.reading,route.level,route.pos,false,'none',route.meaning==='en'?'en':route.meaning?'zh':'auto');return}
  if(route.kind==='browse'){
   if(m.kanaIndex)void loadBrowse(m,route.kana,route.level,route.pos,route.page,'none');
   else void run(m,'','',route.level,route.pos,false,'none');
   return;
  }
  if(route.kind==='ranked'&&m.mode==='local'&&m.sources.includes('priority')){void run(m,'','','','',true,'none');return}
  if(route.kind==='invalid'||route.kind==='ranked'){
   begin();dictionaryRoute.current=undefined;setBusy(false);setLevel('');setPos('');draft.set('','');setSearchMode('auto');setHeading('词汇浏览');setError('共享链接或筛选条件无效，请直接检索词汇。');return;
  }
  const l=m.offlineLevel??(m.sources.includes('levels')||m.sources.includes('priority')?'N1':'');setLevel(l);
  if(m.kanaIndex)void loadBrowse(m,'あ',l,'',1,'replace');else if(l)void run(m,'','',l,'',false,'replace');
 }
 useEffect(()=>{
  let active=true,router:ReturnType<typeof createDictionaryNavigation>|undefined;
  manifest().then(m=>{
   if(!active)return;setMeta(m);
   router=createDictionaryNavigation(window,route=>applyRoute(m,route));navigation.current=router;
   applyRoute(m,router.current());
  }).catch(e=>{if(active)setError('词典尚未加载：'+String(e))});
  return()=>{active=false;router?.dispose();if(navigation.current===router)navigation.current=undefined;++request.current;++selection.current;++learningRequest.current;requests.current.cancel();selections.current.cancel()};
 },[]);
 async function open(id:number){
  ++learningRequest.current;setLearningBusy(false);
  if(!meta)return;const token=++selection.current;const signal=selections.current.start();setIncoming(undefined);setEntry(undefined);setDetailReveal(undefined);setDetailBusy(true);setError('');
  remember({kind:'entry',id},'push');
  try{const x=await detail(meta,id,signal);if(token===selection.current){setEntry(x);revealDetail(()=>token===selection.current)}}
  catch(e){if(token===selection.current)setError(String(e))}
  finally{if(token===selection.current)setDetailBusy(false)}
 }
 async function retryLearning(){
  if(!meta||!entry||learningBusy)return;
  const current=entry,ticket=++learningRequest.current;setLearningBusy(true);
  try{
   const updated=await detail(meta,current.id);
   if(ticket===learningRequest.current)setEntry(previous=>previous===current?{...previous,expressionExamples:updated.expressionExamples,expressionError:updated.expressionError,japaneseLearningNotes:updated.japaneseLearningNotes??[],japaneseLearningStatus:updated.japaneseLearningStatus??'unsupported'}:previous);
  }catch{
   if(ticket===learningRequest.current)setEntry(previous=>previous===current?{...previous,japaneseLearningNotes:[],japaneseLearningStatus:'error'}:previous);
  }finally{if(ticket===learningRequest.current)setLearningBusy(false)}
 }
 function chooseMode(next:SearchMode){
  if(next===searchMode)return;
  setSearchMode(next);
  const {query,reading}=draft.get();
  if(meta&&query.trim()&&dictionaryRoute.current?.kind==='search')void run(meta,query,reading,level,pos,false,'push',next);
 }
 function applyFilters(l:string,p:string){
  setLevel(l);setPos(p);
  if(!meta)return;
  const {query,reading}=draft.get();
  if(searchMode!=='auto'&&!query.trim()){
   if(meta.kanaIndex&&!reading.trim())void loadBrowse(meta,kana,l,p,1,'push',searchMode);
   return;
  }
  if(searchMode!=='auto')void run(meta,query,reading,l,p,false,'push',searchMode);
  else if(view==='search'&&(query.trim()||reading.trim()))void run(meta,query,reading,l,p);
  else if(meta.kanaIndex)void loadBrowse(meta,view==='ranked'?(meta.posIndex?'all':'あ'):kana,l,p);
  else void run(meta,query,reading,l,p);
 }
 function submit(e:FormEvent){
  e.preventDefault();if(!meta)return;
  const {query,reading}=draft.get();
  if(searchMode!=='auto'&&!query.trim())return;
  if(!query.trim()&&!reading.trim()&&meta.kanaIndex)void loadBrowse(meta,kana,level,pos);
  else void run(meta,query,reading,level,pos,false,'push',searchMode);
 }
 function reset(){
  if(!meta)return;
  if(meta.kanaIndex)void loadBrowse(meta,meta.posIndex?'all':'あ','','');else void run(meta,'','','','');
 }
 function navigate(route:LearnRoute|ReviewRoute|{kind:'entry';id:number}){
  if(!meta)return;
  navigation.current?.write(route);
  applyRoute(meta,route);
 }
 function setMode(next:'dictionary'|'review'|'learn'){
  if(next===mode)return;
  if(next==='learn'){navigate(learnRoute);return}
  if(next==='review'){navigate({kind:'review'});return}
  if(dictionaryRoute.current){navigation.current?.write(dictionaryRoute.current);updateMode('dictionary')}
  else if(meta){navigation.current?.write({kind:'default'});applyRoute(meta,{kind:'default'})}
  else updateMode('dictionary');
 }
 return {meta,draft,hints,setHints,searchMode,chooseMode,level,hits,entry,error,busy,detailBusy,learningBusy,retryLearning,heading,mode,view,StudyView,studyError,kana,pos,pageInfo,theme,incoming,resultsRef,detailRef,setTheme,setMode,run,loadBrowse,open,applyFilters,submit,reset,navigate,learnRoute,reviewRoute};
}
export type DictionaryModel=ReturnType<typeof useDictionaryModel>;

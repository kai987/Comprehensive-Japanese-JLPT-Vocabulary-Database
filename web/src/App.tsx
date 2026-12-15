import {NotebookAccess} from './NotebookAccess.tsx';
import {UpdateNotice} from './UpdateNotice.tsx';
import {lazy,Suspense,useEffect,useState} from 'react';
import {useUi} from './ui-language.tsx';
import './style.css';
import {useDictionaryModel} from './useDictionaryModel.ts';
import {ReviewBoundary} from './ReviewBoundary.tsx';
import {DictionaryHeader} from './DictionaryHeader.tsx';
import {SentenceLookup} from './SentenceLookup.tsx';
import {SearchPanel} from './SearchPanel.tsx';
import {FilterPanel} from './FilterPanel.tsx';
import {ResultList} from './ResultList.tsx';
import {EntryDetail} from './EntryDetail.tsx';
import {DictionaryFooter} from './DictionaryFooter.tsx';

const Topics=lazy(()=>import('./wlsp/Topics.tsx'));
const Learn=lazy(()=>import('./Learn.tsx'));

export default function App(){
 const {t}=useUi();
 const model=useDictionaryModel(),{mode,meta,StudyView,studyError,error}=model;
 const [topic,setTopic]=useState<string>();
 const [sentence,setSentence]=useState<string>();
 useEffect(()=>{
  const clear=()=>{setSentence(undefined);setTopic(undefined)};
  window.addEventListener('popstate',clear);
  window.addEventListener('pagehide',clear);
  return ()=>{window.removeEventListener('popstate',clear);window.removeEventListener('pagehide',clear)};
 },[]);
 useEffect(()=>{if(mode!=='dictionary'){setSentence(undefined);setTopic(undefined)}},[mode]);
 return <main><NotebookAccess meta={meta} current={model.entry}>
  <DictionaryHeader {...model} setMode={next=>{setSentence(undefined);setTopic(undefined);model.setMode(next)}}/>
  <UpdateNotice/>
  {mode==='learn'&&meta?<ReviewBoundary key="learn">
   <Suspense fallback={<section className="study" role="status">{t('正在加载课程…')}</section>}>
    <Learn meta={meta} route={model.learnRoute} navigate={model.navigate}/>
   </Suspense>
  </ReviewBoundary>:mode==='review'&&meta?<ReviewBoundary key="review">{StudyView?<StudyView key={JSON.stringify(model.reviewRoute)} meta={meta} destination={model.reviewRoute} navigate={model.navigate}/>:studyError?<section className="study" role="alert"><p>{t("智能复习加载失败，学习记录未被清除。")}</p><button type="button" onClick={()=>location.reload()}>{t("刷新页面")}</button></section>:<section className="study" role="status">{t("正在加载智能复习…")}</section>}</ReviewBoundary>:topic!==undefined&&meta?.mode==='public'?
   <ReviewBoundary key="topics"><Suspense fallback={<p role="status">{t('正在加载…')}</p>}>
    <Topics key={meta.integrityHash} initial={topic} meta={meta} close={()=>setTopic(undefined)}
     open={id=>{setTopic(undefined);void model.open(id)}}/>
   </Suspense></ReviewBoundary>:sentence!==undefined&&meta?.mode==='public'?
   <SentenceLookup key={meta.version} initial={sentence} meta={meta} hints={model.hints}
    close={()=>setSentence(undefined)} open={id=>{setSentence(undefined);void model.open(id)}}/>:<>
   <SearchPanel {...model} sentence={setSentence} topics={()=>setTopic('')}/>
   {error&&<div role="alert" className="error">{t(error)}</div>}
   <div className="layout">
    <FilterPanel {...model}/>
    <ResultList {...model}/>
    <EntryDetail {...model} topics={setTopic}/>
   </div>
  </>}
  <DictionaryFooter meta={meta}/>
 </NotebookAccess></main>
}

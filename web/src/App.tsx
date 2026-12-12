import {useUi} from './ui-language.tsx';
import './style.css';
import {useDictionaryModel} from './useDictionaryModel.ts';
import {ReviewBoundary} from './ReviewBoundary.tsx';
import {DictionaryHeader} from './DictionaryHeader.tsx';
import {SearchPanel} from './SearchPanel.tsx';
import {FilterPanel} from './FilterPanel.tsx';
import {ResultList} from './ResultList.tsx';
import {EntryDetail} from './EntryDetail.tsx';
import {DictionaryFooter} from './DictionaryFooter.tsx';

export default function App(){
 const {t}=useUi();
 const model=useDictionaryModel(),{mode,meta,StudyView,studyError,error}=model;
 return <main>
  <DictionaryHeader {...model}/>
  {mode==='review'&&meta?<ReviewBoundary>{StudyView?<StudyView meta={meta}/>:studyError?<section className="study" role="alert"><p>{t("智能复习加载失败，学习记录未被清除。")}</p><button type="button" onClick={()=>location.reload()}>{t("刷新页面")}</button></section>:<section className="study" role="status">{t("正在加载智能复习…")}</section>}</ReviewBoundary>:<>
   <SearchPanel {...model}/>
   {error&&<div role="alert" className="error">{t(error)}</div>}
   <div className="layout">
    <FilterPanel {...model}/>
    <ResultList {...model}/>
    <EntryDetail {...model}/>
   </div>
  </>}
  <DictionaryFooter meta={meta}/>
 </main>
}

import {ExpressionExample} from './ExpressionExample.tsx';
import {createContext,useContext,useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import type {Entry,Manifest} from './catalog.ts';
import type {Finding} from './context-search.ts';
import {detail} from './catalog-client.ts';
import {displayExamples} from './context-examples.ts';
import {useUi} from './ui-language.tsx';

const Layer=createContext<Entry|undefined>(undefined);

// Fetch once per visible result, after the original ranking is complete.
// A slow or unavailable supplement must never delay a core answer.
export function ExampleLayer({meta,entry,comparison=false,children}:{
 meta:Manifest;entry:Entry;comparison?:boolean;children:ReactNode;
}){
 const {t}=useUi();
 const box=useRef<HTMLDivElement>(null);
 const [loaded,setLoaded]=useState<{core:Entry;data?:Entry}>();
 const [attempt,retry]=useState(0);
 const available=meta.mode==='public'&&meta.japaneseIndex===1&&
  (!meta.offlineLevel||entry.levels?.some(l=>l.level===meta.offlineLevel));
 useEffect(()=>{
  if(!available)return;
  const controller=new AbortController();
  const {signal}=controller;
  async function load(){
   try{
    const data=await detail(meta,entry.id,signal,'examples');
    if(data.id!==entry.id||data.japaneseStatus==='error'||data.japaneseLearningStatus==='error')throw Error();
    if(!signal.aborted)setLoaded({core:entry,data});
   }catch{if(!signal.aborted)setLoaded({core:entry})}
  }
  let observer:IntersectionObserver|undefined;
  if(comparison||typeof IntersectionObserver==='undefined')void load();
  else{
   observer=new IntersectionObserver(records=>{
    if(records.some(r=>r.isIntersecting)){observer?.disconnect();void load()}
   },{rootMargin:'200px'});
   observer.observe(box.current!);
  }
  return ()=>{controller.abort();observer?.disconnect()};
 },[entry,meta,available,attempt,comparison]);
 const current=available&&loaded?.core===entry?loaded:undefined;
 const failed=current&&(!current.data||current.data.expressionError);
 return <div ref={box} className={comparison?'comparison-entry':'context-result'}
  data-context-id={comparison?undefined:entry.id} data-example-layer={!available?'unsupported':!current?'pending':failed?'error':'ready'}>
  <Layer.Provider value={current?.data}>{children}</Layer.Provider>
  {failed&&<p className="example-unavailable" role="status">
   {t('暂时无法核验补充例句。')} <button className="text-button" onClick={()=>{setLoaded(undefined);retry(n=>n+1)}}>{t('重试')}</button>
  </p>}
 </div>;
}

export function ExtraExamples({value}:{value:Finding}){
 const {t}=useUi();
 const data=useContext(Layer);
 if(!data||data.id!==value.entry.id)return null;
 const groups=displayExamples(data,value.sense,value.pair);
 return <><ExpressionExample entry={data} sense={value.sense} pair={value.pair}/>{groups.map(({source,definition:d,reviewed,examples,noteHash})=>
  <section className="supplement-examples" key={d.key} data-definition={d.key}
   data-review={reviewed?'reviewed':'unreviewed'} data-source-hash={d.sourceHash} data-note-hash={noteHash}>
   <div className="example-badges">
    <strong>{d.status==='supplement'?t('项目补充例句'):source.name}</strong>
    <b lang="ja" data-example-reading>{value.pair.form}{value.pair.reading!==value.pair.form?'（'+value.pair.reading+'）':''}</b>
    <span>{reviewed?t('人工审校'):t(d.method==='ai_assisted'?'AI 辅助整理 · 未人工审校':'原创补充 · 未人工审校')}</span>
   </div>
   {examples.map(({ja,zh},i)=><div key={i} className="paired-example">
    <div lang="ja">{ja}</div>{zh&&<div lang="zh">{zh}</div>}
   </div>)}
   <small>{t('仅供学习，不参与语境排序。')}</small>
   <small className="example-credit">
    {reviewed&&<>{d.reviewer} · {d.reviewDate} · </>}
    <a href={source.licenseUrl} rel="noreferrer" target="_blank">{source.license}</a>
    {' · '}<span title={source.attribution}>{d.key}</span>{' · '}
    <code title={d.sourceHash}>{d.sourceHash.slice(0,12)}</code>
   </small>
  </section>)}</>;
}

import {NotebookButton} from './NotebookAccess.tsx';
import {ExampleLayer} from './ExampleLayer.tsx';
import {useEffect,useMemo,useRef,useState} from 'react';
import {detail,search} from './catalog-client.ts';
import type {Manifest,Entry} from './catalog.ts';
import {contextualMatches,segments,selectable} from './context-search.ts';
import type {Finding,Span} from './context-search.ts';
import {SenseEvidence,Comparison} from './SenseEvidence.tsx';
import {useUi} from './ui-language.tsx';

type Props={meta:Manifest;initial:string;hints:boolean;close:()=>void;open:(id:number)=>void};
export function SentenceLookup({meta,initial,hints,close,open}:Props){
 const {t}=useUi();
 const [text,setText]=useState(initial),[span,setSpan]=useState<Span>();
 const [result,setResult]=useState<ReturnType<typeof contextualMatches>>();
 const [error,setError]=useState(''),[loading,setLoading]=useState(false);
 const [compare,setCompare]=useState<Finding>();
 const input=useRef<HTMLTextAreaElement>(null),active=useRef<AbortController|undefined>(undefined);
 const chunks=useMemo(()=>segments(text),[text]);
 const selected=span?text.slice(span.start,span.end):'';
 useEffect(()=>{
  input.current?.focus();
  return ()=>active.current?.abort();
 },[]);
 function reset(){
  active.current?.abort();setLoading(false);setSpan(undefined);setResult(undefined);setError('');setCompare(undefined);
 }
 async function lookup(s:Span){
  reset();
  const word=text.slice(s.start,s.end);
  if(!selectable(word)){setError('请选中一个日语词语，最多64个字符。');return}
  const controller=active.current=new AbortController();
  const {signal}=controller;
  setSpan(s);setLoading(true);
  try{
   if(meta.mode!=='public')throw Error();
   // The sentence never leaves this component. The worker only receives
   // the selected word and loads verified numeric shards, including offline.
   const hits=await search(meta,word,'',meta.offlineLevel??'','',signal,{span:true,hints});
   signal.throwIfAborted();
   const ids=[...new Set(hits.map(h=>h.id))];
   const entries=new Map<number,Entry>();
   await Promise.all(ids.map(async id=>{
    const entry=await detail(meta,id,signal,'practice');
    if(entry.id!==id||meta.offlineLevel&&!entry.levels?.some(l=>l.level===meta.offlineLevel))throw Error();
    entries.set(id,entry);
   }));
   if(!signal.aborted)setResult(contextualMatches(text.slice(0,s.start),hits,entries));
  }catch{if(!signal.aborted)setError('无法核对词典数据，请重试。')}
  finally{if(!signal.aborted)setLoading(false)}
 }
 function selection(){
  const field=input.current!;
  const {selectionStart:start,selectionEnd:end}=field;
  void lookup(start===end&&selectable(text)?{start:0,end:text.length}:{start,end});
 }
 const first=result?.matches[0]?.senses[0];
 return <section className="searchbox sentence-lookup" aria-label={t('句子查词')}>
  <div className="context-heading">
   <h2>{t('句子查词')} <small>{meta.offlineLevel??t('全部')}</small></h2>
   <button type="button" className="secondary" data-context-close onClick={close}>← {t('返回单词检索')}</button>
  </div>
  <p className="context-privacy">{t('句子仅在本机处理，不保存到搜索历史。查词时可能加载词典文件。')}</p>
  {meta.offlineLevel&&<p data-pack-scope>{meta.offlineLevel} · {t('仅限已下载等级。其他词条需联网后查询。')}</p>}
  <label htmlFor="sentence-text">{t('选中文字后查词，或点击下方词语。')}</label>
  <textarea id="sentence-text" ref={input} rows={3} value={text} lang="ja" translate="no" spellCheck={false}
   autoComplete="off" autoCapitalize="off" autoCorrect="off" maxLength={1000} placeholder="昨日、寿司を食べました。"
   onChange={event=>{reset();setText(event.target.value)}}
   onKeyDown={event=>{if((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&!event.nativeEvent.isComposing){
    event.preventDefault();selection();
   }}}/>
  <div className="context-actions">
   <button type="button" data-selected-lookup onClick={selection} disabled={!text.trim()}>{t('查询所选词语')}</button>
   <button type="button" className="text-button" onClick={()=>{reset();setText('');input.current?.focus()}}>{t('清空句子')}</button>
   <small>{text.length} / 1000</small>
  </div>
  {chunks.length>0&&<div className="context-chunks" role="group" aria-label={t('分词候选')}>
   {chunks.map(chunk=><button key={chunk.start} className="secondary" type="button" lang="ja"
    aria-pressed={span?.start===chunk.start&&span.end===chunk.end}
    onClick={()=>void lookup(chunk)}>{text.slice(chunk.start,chunk.end)}</button>)}
  </div>}
  {!!error&&<p role="alert">{t(error)}</p>}
  {loading&&<p role="status">{t('正在加载词条…')}</p>}
  {result&&<div className="context-results" key={span?.start+'-'+span?.end}>
   <div role="status" data-context-status={first?result.likely?'likely':'open':'empty'}>
    <b lang="ja">{selected}</b> · {t(!first?(meta.offlineLevel?'已下载等级中没有可用词条':'没有匹配词条，请调整选区。'):
      result.likely?'根据上下文推测，请核对原义。':'线索不足，以下是可能的解释。')}
   </div>
   {result.matches[0]?.hit.suggestion==='spelling'&&<p>{t(meta.offlineLevel?'已下载等级中没有完全匹配，仅显示拼写建议。':'没有完全匹配，仅显示拼写建议。')}</p>}
   {result.matches.map(({hit,senses})=>{
    const top=senses[0];
    return <ExampleLayer key={hit.id+'/'+hit.reading} meta={meta} entry={top.entry}>
     <div className="context-heading">
      <h3 lang="ja">{top.pair.form} {top.pair.form!==top.pair.reading&&<span>{top.pair.reading}</span>}</h3>
      <div><NotebookButton capture={{entry:top.entry,pair:top.pair,sense:top.sense.id}}/>{first&&first!==top&&<button className="text-button" data-context-compare onClick={()=>setCompare(top)}>
       {t('与首项对比')}</button>}
       <button className="text-button" onClick={()=>open(hit.id)}>{t('查看完整词条')} →</button>
      </div>
     </div>
     <small className="context-derivation" data-form={hit.suggestion??'direct'}>
      {t(hit.voicing?'首个假名的清浊音不同':hit.suggestion==='base'?'根据词尾推测原形':hit.suggestion==='spelling'?'假名相差一处，请确认拼写':'表记或读音完全匹配')}
      {' · '}<span lang="ja">{selected}{selected!==hit.form?' → '+hit.form:''}</span>
     </small>
     <SenseEvidence value={top} heading={false}/>
     {senses.length>1&&<details><summary>{t('其他候选义项')} · {senses.length-1}</summary>
      {senses.slice(1).map(item=><SenseEvidence key={item.sense.id} value={item} heading={false}/>)}
     </details>}
    </ExampleLayer>;
   })}
  </div>}
  {first&&compare&&<Comparison meta={meta} left={first} right={compare} close={()=>setCompare(undefined)}/>}
 </section>;
}

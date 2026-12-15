import {useEffect,useMemo,useRef,useState} from 'react';
import type {Manifest} from '../catalog.ts';
import {useUi} from '../ui-language.tsx';
import {chineseQueries} from '../chinese-query.ts';
import {loadIndex} from './index.ts';
import type {Index,Candidate} from './index.ts';
import {areaName,catalogTopics,idOf,loadReference,loadTerms,searchTopics} from './topics.ts';
import type {Library,Meanings,Result} from './topics.ts';
import {CompareTopic,TopicStudy} from './TopicStudy.tsx';
import './topics.css';

type Props={meta:Manifest;initial:string;open:(id:number)=>void;close:()=>void};
type Data={index:Index;terms:Meanings;library?:Library};
const pageSize=12;

export default function Topics(props:Props){
 const {t}=useUi();
 const [startCode,setStartCode]=useState(props.initial);
 const [full,setFull]=useState(false),[attempt,retry]=useState(0);
 const [data,setData]=useState<Data|null>();
 const heading=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{
  heading.current?.focus();
  let active=true;
  void Promise.all([loadIndex(),loadTerms(),full&&!props.meta.offlineLevel?loadReference():undefined])
   .then(([index,terms,library])=>{if(active)setData({index,terms,library})})
   .catch(()=>{if(active)setData(null)});
  return ()=>{active=false};
 },[attempt,full,props.meta]);
 return <section className="searchbox topics" data-topics>
  <div className="topic-line">
   <h2 ref={heading} tabIndex={-1}>{t('主题词汇')}</h2>
   <button className="secondary" onClick={props.close}>{t('返回词典')}</button>
  </div>
  {!props.meta.offlineLevel?<div className="topic-actions">
   {[false,true].map(source=><button key={String(source)} aria-pressed={full===source}
    onClick={()=>{if(full!==source){setStartCode('');setData(undefined);setFull(source)}}}>
    {t(source?'完整分类词表':'课程主题学习')}</button>)}
  </div>:<p>{props.meta.offlineLevel} · {t('仅显示此离线包的课程主题。')}</p>}
  {data?<Browse {...props} {...data} initial={startCode}/>:data===null?<p role="alert">{t('无法核对词典数据，请重试。')}
   <button onClick={()=>{setData(undefined);retry(x=>x+1)}}>{t('重试')}</button></p>:<p role="status">{t('正在加载…')}</p>}
  <p className="topic-credit">NINJAL · WLSP · <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 3.0</a> · {t('来源详见页脚')}</p>
 </section>;
}

function Browse({index,terms,library,initial,meta,open}:Props&Data){
 const {t,lang}=useUi();
 const [query,setQuery]=useState(''),[keys,setKeys]=useState<string[]>([]);
 const [area,setArea]=useState(''),[level,setLevel]=useState(meta.offlineLevel??'');
 const [page,setPage]=useState(0),[code,setCode]=useState(initial);
 const topics=useMemo(()=>catalogTopics(index,meta,level,library),[meta,index,level,library]);
 const areas=useMemo(()=>[...new Set(topics.map(x=>x.area))],[topics]);
 const results=useMemo(()=>searchTopics(topics,terms,keys,area),[topics,terms,keys,area]);
 const selected=results.find(r=>r.code===code);
 const request=useRef(0);
 function reset(){setCode('');setPage(0)}
 async function filter(text:string){
  setQuery(text);
  const ticket=++request.current;
  const queries=/\p{Script=Han}/u.test(text)?await chineseQueries(text).catch(()=>[text]):[text];
  if(ticket===request.current){reset();setKeys(queries)}
 }
 if(selected)return <TopicPage topic={selected} terms={terms} meta={meta} open={open}
  index={index} back={()=>setCode('')}/>;
 return <>
  <p className="muted">{t(library?'独立词表，未与词典义项绑定。可按日语词、读音或主题查找。':'输入日语词、读音、中文或英文词义，从匹配的概念探索同类词。')}</p>
  <div className="topic-search">
   <label>{t('语义搜索')}
    <input type="search" value={query} maxLength={64} placeholder={t('学习、悲伤、家族、travel…')}
     onChange={e=>void filter(e.target.value)} autoComplete="off" spellCheck={false}/>
   </label>
   <label>{t('主题')}<select value={area} onChange={e=>{reset();setArea(e.target.value)}}>
    <option value="">{t('全部主题')}</option>
    {areas.map(a=><option value={a[1]} key={a[1]}>{areaName(a,lang)}</option>)}
   </select></label>
   {!library&&!meta.offlineLevel&&<label>JLPT<select value={level} onChange={e=>{reset();setLevel(e.target.value);setArea('')}}>
    <option value="">{t('全部等级')}</option>
    {['N5','N4','N3','N2','N1'].map(l=><option key={l}>{l}</option>)}
   </select></label>}
  </div>
  <div className="topic-line">
   <span role="status">{results.length} {t('个分类')} · {results.reduce((n,g)=>n+(g.source?.words.length??g.members.length),0).toLocaleString()} {t(library?'条分类记录':'个课程词')}</span>
   {(area||query||level&&!meta.offlineLevel)&&<button className="text-button" onClick={()=>{setArea('');setLevel(meta.offlineLevel??'');void filter('')}}>{t('重置')}</button>}
  </div>
  {!results.length&&<p>{t('此范围内没有匹配分类。试试其他主题或读音。')}</p>}
  <div className="topic-grid">
   {results.slice(page*pageSize,(page+1)*pageSize).map(g=>
    <button key={g.code} data-topic={g.code} onClick={()=>setCode(g.code)}>
     <span>{areaName(g.area,lang)} · {g.code}</span>
     <strong lang="ja">{g.label}</strong>
     <span>{g.matched?t('匹配')+' · '+g.matched:
      (g.source?g.source.words.slice(0,3).map(w=>w[1]):g.members.slice(0,3).map(w=>w.form)).join('、')}</span>
     <b>{g.source?.words.length??g.members.length} ›</b>
    </button>)}
  </div>
  <Pages total={results.length} page={page} change={setPage}/>
 </>;
}

function Pages({total,page,change}:{total:number;page:number;change:(n:number)=>void}){
 const {t}=useUi();
 if(total<=pageSize)return null;
 return <div className="topic-pages">
  <button className="secondary" disabled={!page} onClick={()=>change(page-1)}>{t('上一页')}</button>
  <span aria-live="polite">{page+1} / {Math.ceil(total/pageSize)}</span>
  <button className="secondary" disabled={pageSize*(page+1)>=total} onClick={()=>change(page+1)}>{t('下一页')}</button>
 </div>;
}

function brief(glosses:string[],lang:string){
 const han=glosses.find(x=>/\p{Script=Han}/u.test(x));
 const english=glosses.find(x=>/[A-Za-z]/.test(x));
 const ordered=lang==='en'?[english,han]:[han,english];
 return [...new Set([...ordered,...glosses])].filter(Boolean).slice(0,2).join(' · ');
}

function TopicPage({topic,meta,index,terms,back,open}:{topic:Result;meta:Manifest;index:Index;terms:Meanings;
 back:()=>void;open:(id:number)=>void}){
 const {t,lang}=useUi();
 const {members,source,focus}=topic;
 const [page,setPage]=useState(Math.floor(Math.max(0,focus)/pageSize));
 const [practice,setPractice]=useState(false);
 const [picks,setPicks]=useState<Candidate[]>([]);
 const top=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{top.current?.focus()},[practice]);
 const start=page*pageSize;
 return <>
  <div className="topic-line topic-heading">
   <div><small>{areaName(topic.area,lang)} · WLSP {topic.code}</small>
    <h3 ref={top} tabIndex={-1} lang="ja">{topic.label}</h3></div>
   {!practice&&<button className="secondary" onClick={back}>{t('全部分类')}</button>}
  </div>
  {source?<>
   <p className="muted">{t('独立词表，未与词典义项绑定。可按日语词、读音或主题查找。')}</p>
   <div className="reference-grid">
    {source.words.slice(start,start+pageSize).map(([id,word,reading],i)=>
     <div key={id} lang="ja" data-reference-id={id} data-match={!!topic.matched&&i+start===focus}>
      <strong>{word}</strong> {word!==reading&&<span>{reading}</span>}<small>#{String(id).padStart(6,'0')}</small>
     </div>)}
   </div>
   <Pages total={source.words.length} page={page} change={setPage}/>
   {source.contrasts.length>0&&<details><summary>{t('反义与对照')} · {source.contrasts.length}</summary>
    <small>{t('调查中的对照关系，不能据此判断可互换。')}</small>
    {source.contrasts.map(([a,b,type],i)=><p lang="ja" key={i}>{a} ↔ {b} · {type}</p>)}
   </details>}
  </>:practice?<TopicStudy meta={meta} index={index} words={members} close={()=>setPractice(false)}/>:<>
   <div className="topic-line">
    <p>{t('候选 · 未人工审校')}{members.length>1&&<> · {t('同类词不一定近义。选择两个词进行辨析。')}</>}</p>
    <button onClick={()=>{setPicks([]);setPractice(true)}}>{t('开始主题练习')} · {members.length}</button>
   </div>
   {picks.length===1&&<div className="topic-actions" role="status"><strong>{t('已选')} · {picks[0].form}</strong>
    <button className="text-button" onClick={()=>setPicks([])}>{t('取消')}</button></div>}
   {picks.length===2&&<CompareTopic meta={meta} index={index} words={picks} close={()=>setPicks([])}/>}
   <div className="topic-grid">
    {members.slice(start,start+pageSize).map((word,i)=>
     <div key={word.id} data-topic-word={word.id} data-match={!!topic.matched&&i+start===focus}>
      <button className="topic-word" onClick={()=>open(word.id)}>
       <strong lang="ja">{word.form}</strong>
       <span lang="ja">{word.reading} · {word.level}</span>
       <span>{brief(terms[idOf(word)]??[],lang)}</span>
      </button>
      {members.length>1&&<button className="topic-pick" aria-pressed={picks.includes(word)}
       aria-label={t('辨析')+' '+word.form} disabled={picks.length===2}
       onClick={()=>setPicks(picks.includes(word)?[]:[...picks,word])}>{picks.includes(word)?t('已选'):t('辨析')}</button>}
     </div>)}
   </div>
   <Pages total={members.length} page={page} change={setPage}/>
  </>}
 </>;
}

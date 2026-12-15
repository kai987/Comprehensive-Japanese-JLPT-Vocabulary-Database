import {useEffect,useState} from 'react';
import type {Entry,Manifest} from '../catalog.ts';
import {useUi} from '../ui-language.tsx';
import {loadIndex,relationsFor,supported} from './index.ts';
import type {Candidate,Relations} from './index.ts';
import './semantic.css';

export function useRelations(meta?:Manifest,entry?:Entry){
 const [index,setIndex]=useState<Awaited<ReturnType<typeof loadIndex>>>();
 const [error,setError]=useState(false);
 const [attempt,retry]=useState(0);
 const active=!!(meta&&entry&&supported(meta)&&entry.levels?.some(l=>/^N[1-5]$/.test(l.level)));
 useEffect(()=>{
  if(!active||index)return;
  let current=true;
  setError(false);
  void loadIndex().then(data=>{if(current)setIndex(data)},()=>{if(current)setError(true)});
  return ()=>{current=false};
 },[active,index,attempt]);
 return {relations:active&&index&&meta&&entry?relationsFor(index,meta,entry):undefined,
  failed:active&&error,retry:()=>retry(n=>n+1)};
}

const types:Record<string,string>={
 '相補':'互补','典型（2値）':'二元对立','変化':'变化方向','両極':'两极','程度':'程度差异',
 '視点':'视角转换','2側面':'两面性','部分全体':'部分与整体'
};

export function SemanticPanel({data,open,topics}:{data:Relations;topics:(code:string)=>void;open:(id:number)=>Promise<void>}){
 const {t}=useUi();
 const {word,related,contrast,limited}=data;
 function link(target:Candidate){
  return <button type="button" key={target.id} data-wlsp-target={target.id} onClick={()=>void open(target.id)}>
   <span lang="ja">{target.form}{target.form!==target.reading&&<small>{target.reading}</small>}</span>
   <span className="wlsp-level">{target.level}</span>
  </button>;
 }
 return <section className="wlsp" data-wlsp={word.record} aria-label={t('语义分类与关联词')}>
  <div className="wlsp-head">
   <span>{t(word.lemmas.length?'语义分类':'反义与对照')}</span>
   {word.lemmas.length>0&&<strong lang="ja">{word.category}</strong>}
   <small>{t('候选 · 未人工审校')}</small>
  </div>
  {contrast&&<div className="wlsp-row wlsp-opposite">
   <span>{word.lemmas.length>0&&<>{t('反义与对照')} · </>}{t(types[contrast.type]??contrast.type)}</span>{link(contrast.word)}
  </div>}
  {related.length>0&&<div className="wlsp-row">
   <span>{t('同类词')}</span>{related.map(link)}
  </div>}
  {limited&&<small>{t('当前离线包仅显示本级词汇，部分关联词未列出。')}</small>}
  {word.lemmas.length>0&&<button className="text-button wlsp-browse" type="button" onClick={()=>topics(word.code)}>{t('浏览与练习此分类')} →</button>}
  <details className="wlsp-source">
   <summary>WLSP · {t('匹配依据与来源')}</summary>
   <p><span lang="ja">{word.form}（{word.reading}）</span> · {t('义项')} {word.sense}</p>
   <p>{t('分类位置')} {word.location} · #{String(word.record).padStart(6,'0')}</p>
   <p>{word.lemmas.length?t('表记、读音和 UniDic 词元一致。同类词不一定近义或可互换。'):
    t('仅提供对照关系，依据表记和读音匹配，未获词元交叉确认。')}</p>
   {contrast&&<p>{t('两种呈现顺序下，均有至少半数受访者认为这两个词有反义关系。')}</p>}
   <a href="#wlsp-credits" onClick={e=>{e.preventDefault();document.getElementById('wlsp-credits')?.focus()}}>
    {t('国立国语研究所')} · CC BY-NC-SA 3.0
   </a>
  </details>
 </section>;
}

import {Distinction} from './wlsp/Distinction.tsx';
import {ExampleLayer,ExtraExamples} from './ExampleLayer.tsx';
import type {Manifest} from './catalog.ts';
import {useEffect,useRef} from 'react';
import {displayNote,partLabels} from './jmdict-labels.ts';
import {applies} from './study-meaning.ts';
import {useUi} from './ui-language.tsx';
import type {Finding} from './context-search.ts';
import './context.css';

export function SenseEvidence({value,heading=true}:{value:Finding;heading?:boolean}){
 const {entry,pair,sense,example,reason,cue}=value;
 const {t}=useUi();
 const gloss=sense.glosses.filter(g=>g.lang==='eng').map(g=>g.text).join(' · ');
 const readings=heading?[...new Set([pair.reading,...(entry.pairs??[]).filter(p=>p.form===pair.form&&applies(sense,p)).map(p=>p.reading)])]:[];
 const translations=entry.translations?.filter(r=>r.master_sense===sense.id)??[];
 return <article className="sense-evidence" data-entry={entry.id} data-meaning={sense.id}>
  {heading&&<h4 lang="ja">{pair.form} <span>{readings.filter(r=>r!==pair.form).join(' · ')}</span></h4>}
  <div className="evidence-tags">
   <small>JMdict #{entry.id} · {t('义项')} {sense.id}</small>
   {sense.pos.map((p,i)=><small key={i}>{partLabels[p]?t(partLabels[p]):p.startsWith('v5')?t('五段动词 · ')+p:p}</small>)}
  </div>
  {gloss&&<p className="context-gloss" lang="en">{gloss}</p>}
  {sense.glosses.filter(g=>g.lang!=='eng').map((g,i)=><p key={i}>{g.text}</p>)}
  {translations.map((r,i)=><p key={i}><span lang="zh">{r.glosses.map(g=>g.text).join('；')}</span>
   {r.review_status==='ai_revised_unreviewed'&&<small> · {t('AI复核修订，未人工审校')}</small>}</p>)}
  {sense.restrictions.length>0&&<p className="context-scope">{t('限定：')} {sense.restrictions.map(r=>
    t(r.type==='stagk'?'表记 ':'读音 ')+r.value).join('、')}</p>}
  {sense.notes.length>0&&<small>{sense.notes.map(n=>n.startsWith('&')?t(displayNote(n)):n).join(' · ')}</small>}
  {reason&&<p className="context-clue" data-evidence={reason}>
   <b lang="ja">{cue}</b> · {t(reason==='example'?'原例句中也有这个搭配':'与本地搭配规则相符')}
  </p>}
  {example?<div className="context-example" data-example-source="core">
   <strong className="core-source">{t('词库原始例句')}</strong>
   <div lang="ja">{example.ja}</div>
   {example.en&&<div lang="en">{example.en}</div>}
   <small>{t('例句来源')} · JMdict / {example.source_type==='tat'&&/^\d+$/.test(example.source_id)?
    <a target="_blank" rel="noreferrer" href={'https://tatoeba.org/en/sentences/show/'+example.source_id}>Tatoeba #{example.source_id}</a>:
    example.source_type+' #'+example.source_id}</small>
  </div>:<small className="no-example">{t('此义项暂无词库原始例句。')}</small>}
  <ExtraExamples value={value}/>
 </article>;
}

export function Comparison({meta,left,right,close,shared,distinguish}:{distinguish?:boolean;meta:Manifest;left:Finding;right:Finding;close:()=>void;shared?:string}){
 const {t}=useUi(),box=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  const dialog=box.current!;
  dialog.showModal();
  return ()=>dialog.close();
 },[]);
 return <dialog ref={box} className="context-compare" aria-label={t('词条对比')} onCancel={close}>
  <div className="context-heading"><h3>{t('词条对比')}</h3>
   <button className="secondary" onClick={close}>{t('关闭')}</button></div>
  <p>{shared?<><b lang="en">{shared}</b> · {t('基于相同英文释义，具体用法可能不同。')}</>:t('对照候选词条，结合上下文判断。')}</p>
  {(distinguish||shared)&&<Distinction left={left} right={right} topic={distinguish}/>}
  <div className="comparison-columns">
   <ExampleLayer comparison meta={meta} entry={left.entry}><SenseEvidence value={left}/></ExampleLayer>
   <ExampleLayer comparison meta={meta} entry={right.entry}><SenseEvidence value={right}/></ExampleLayer>
  </div>
 </dialog>;
}

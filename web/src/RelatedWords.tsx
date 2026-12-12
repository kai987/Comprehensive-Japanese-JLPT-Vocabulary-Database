import {useEffect,useState} from 'react';
import type {Entry,Hit,Manifest,Sense} from './catalog.ts';
import {comparisonHeadword,relatedFinding} from './context-search.ts';
import type {Finding} from './context-search.ts';
import {Comparison} from './SenseEvidence.tsx';
import {search,detail} from './catalog-client.ts';
import {useUi} from './ui-language.tsx';

type Props={meta:Manifest;entry:Entry;sense:Sense;open:(id:number)=>Promise<void>};
export function RelatedWords({meta,entry,sense,open}:Props){
 const {t}=useUi();
 const entryId=entry.id;
 const [other,selectOther]=useState<Hit>();
 const [comparison,setComparison]=useState<Finding|null>();
 const glosses=[...new Set(sense.glosses.filter(g=>g.lang==='eng'&&g.text.length<=100&&
  /[a-z]{2}/i.test(g.text)&&(!g.kind||g.kind==='lit')).map(g=>g.text))];
 const [selected,setSelected]=useState(0),[expanded,setExpanded]=useState(false);
 const [result,setResult]=useState<Hit[]|null>();
 const gloss=glosses[selected];
 useEffect(()=>{
  if(!expanded||!gloss)return;
  const controller=new AbortController();
  void search(meta,gloss,'','','',controller.signal,{meaning:'en',relatedTo:entryId,preview:true})
   .then(rows=>{if(!controller.signal.aborted)setResult(rows)})
   .catch(()=>{if(!controller.signal.aborted)setResult(null)});
  return ()=>controller.abort();
 },[meta,entryId,gloss,expanded]);
 useEffect(()=>{
  if(!other)return;
  const controller=new AbortController();
  void detail(meta,other.id,controller.signal,'practice').then(e=>{
   if(!controller.signal.aborted)setComparison(relatedFinding(e,other,gloss)??null);
  }).catch(()=>{if(!controller.signal.aborted)setComparison(null)});
  return ()=>controller.abort();
 },[other,meta,gloss]);
 function reset(){setResult(undefined);selectOther(undefined);setComparison(undefined)}
 if(!gloss)return null;
 const left=other?comparisonHeadword(entry,sense):undefined;
 return <details className="related-words" onToggle={e=>{if(e.target!==e.currentTarget)return;setExpanded(e.currentTarget.open);reset()}}>
  <summary>{t('近义词与相关词')}</summary>
  {expanded&&<>
   {glosses.length===1?<p lang="en">{gloss}</p>:
    <select value={selected} aria-label={t('选择共同释义')} onChange={e=>{setSelected(Number(e.target.value));reset()}}>
     {glosses.map((text,i)=><option key={text} value={i} lang="en">{text}</option>)}
    </select>}
   <small>{t('基于相同英文释义，具体用法可能不同。')}</small>
   <div role="status">{result===undefined?t('正在加载…'):result===null?t('暂时无法加载相关词'):
    !result.length?t('未找到其他匹配词条。'):result.map(row=>
     <button className="secondary" type="button" key={row.id} onClick={()=>void open(row.id)}>
      <span lang="ja">{row.form}{row.reading!==row.form&&'（'+row.reading+'）'}</span>{row.level&&' · '+row.level}
     </button>)}</div>
   {result&&result.length>0&&<div className="compare-options">
    <small>{t('词条对比')}</small>
    {result.map(row=><button key={row.id} data-compare-related={row.id} className="text-button"
     onClick={()=>{if(other===row)return;setComparison(undefined);selectOther(row)}}>{t('对比')} · <span lang="ja">{row.form}</span></button>)}
   </div>}
   {other&&(comparison===null||!left?<p role="alert">{t('无法核对词典数据，请重试。')}</p>:
    comparison?<Comparison meta={meta} left={left} right={comparison} shared={gloss} close={()=>selectOther(undefined)}/>:
    <p role="status">{t('正在加载词条…')}</p>)}
  </>}
 </details>;
}

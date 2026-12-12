import {useEffect,useState} from 'react';
import type {Hit,Manifest,Sense} from './catalog.ts';
import {search} from './catalog-client.ts';
import {useUi} from './ui-language.tsx';

type Props={meta:Manifest;entryId:number;sense:Sense;open:(id:number)=>Promise<void>};
export function RelatedWords({meta,entryId,sense,open}:Props){
 const {t}=useUi();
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
 if(!gloss)return null;
 return <details className="related-words" onToggle={e=>{setExpanded(e.currentTarget.open);setResult(undefined)}}>
  <summary>{t('近义词与相关词')}</summary>
  {expanded&&<>
   {glosses.length===1?<p lang="en">{gloss}</p>:
    <select value={selected} aria-label={t('选择共同释义')} onChange={e=>{setSelected(Number(e.target.value));setResult(undefined)}}>
     {glosses.map((text,i)=><option key={text} value={i} lang="en">{text}</option>)}
    </select>}
   <small>{t('基于相同英文释义，具体用法可能不同。')}</small>
   <div role="status">{result===undefined?t('正在加载…'):result===null?t('暂时无法加载相关词'):
    !result.length?t('未找到其他匹配词条。'):result.map(row=>
     <button className="secondary" type="button" key={row.id} onClick={()=>void open(row.id)}>
      <span lang="ja">{row.form}{row.reading!==row.form&&'（'+row.reading+'）'}</span>{row.level&&' · '+row.level}
     </button>)}</div>
  </>}
 </details>;
}

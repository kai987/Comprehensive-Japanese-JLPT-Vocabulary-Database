import {useEffect,useState} from 'react';
import type {Manifest} from '../catalog.ts';
import {detail} from '../catalog-client.ts';
import {finding} from '../context-search.ts';
import type {Finding} from '../context-search.ts';
import {Comparison,SenseEvidence} from '../SenseEvidence.tsx';
import {ExampleLayer} from '../ExampleLayer.tsx';
import {Listen} from '../Pronunciation.tsx';
import {useUi} from '../ui-language.tsx';
import {relationsFor} from './index.ts';
import type {Index,Candidate} from './index.ts';
import {advance,begin} from './topics.ts';

type Props={meta:Manifest;index:Index;words:Candidate[];close:()=>void};

// Check the actual entry and applicable sense before using any learning evidence.
// Never substitute the first sense of an unavailable or changed word.
function Evidence({meta,index,words,close,compare=false,onReady}:{compare?:boolean;onReady?:(ok:boolean)=>void}&Props){
 const {t}=useUi();
 const [values,setValues]=useState<Finding[]|null>();
 const [attempt,retry]=useState(0);
 useEffect(()=>{
  const controller=new AbortController();
  const {signal}=controller;
  async function resolve(word:Candidate){
   if(meta.offlineLevel&&word.level!==meta.offlineLevel)throw Error('level');
   const entry=await detail(meta,word.id,signal);
   const relation=relationsFor(index,meta,entry);
   const sense=entry.senses.find(s=>s.id===word.sense);
   const result=relation?.word===word&&sense&&finding(entry,sense,word);
   if(!result)throw Error('binding');
   return result;
  }
  void Promise.all(words.map(resolve)).then(rows=>{if(!signal.aborted){setValues(rows);onReady?.(true)}})
   .catch(()=>{if(!signal.aborted){setValues(null);onReady?.(false)}});
  return ()=>controller.abort();
 },[index,meta,words,attempt,onReady]);
 if(!values)return <div className="topic-actions" role="status">
  {values===null?<>{t('无法核对词典数据，请重试。')}<button onClick={()=>{setValues(undefined);retry(n=>n+1)}}>{t('重试')}</button></>:t('正在加载…')}
  {compare&&<button className="secondary" onClick={close}>{t('取消')}</button>}
 </div>;
 if(compare)return <Comparison meta={meta} left={values[0]} right={values[1]} close={close} distinguish/>;
 return <ExampleLayer comparison meta={meta} entry={values[0].entry}><SenseEvidence value={values[0]} heading={false}/></ExampleLayer>;
}

export function CompareTopic(props:Props){
 return <Evidence {...props} compare/>;
}

export function TopicStudy({words,meta,index,close}:Props){
 const {t}=useUi();
 const [round,setRound]=useState(()=>begin(words));
 const [ready,setReady]=useState<boolean>();
 const [answer,setAnswer]=useState<Candidate[]>();
 const word=round.queue[round.seen];
 function next(repeat:boolean){
  setReady(undefined);setAnswer(undefined);
  setRound(r=>advance(r,repeat));
 }
 return <section className="topic-study">
  <div className="topic-line">
   <strong role="status">{word?t('主题练习')+' · '+(round.seen+1)+' / '+round.queue.length:t('本轮结束')}</strong>
   <button className="secondary" onClick={close}>{t('返回词表')}</button>
  </div>
  <p className="muted">{t('仅本轮自测，不修改学习进度或复习计划。')}</p>
  {word?<div key={word.id}>
   <h3 lang="ja">{word.form}</h3>
   {answer?<>
    <p lang="ja">{word.reading} · {word.level}</p>
    <Listen reading={word.reading}/>
    <Evidence words={answer} meta={meta} index={index} close={close} onReady={setReady}/>
    <div className="topic-actions">
     <button className="secondary" onClick={()=>next(true)}>{t('再练一次')}</button>
     <button disabled={!ready} onClick={()=>next(false)}>{t('已掌握，下一词')}</button>
    </div>
   </>:<button onClick={()=>setAnswer([word])}>{t('显示读音和释义')}</button>}
  </div>:<>
   <h3>{round.seen-round.retry.length} / {round.seen} · {t('自评掌握')}</h3>
   <div className="topic-actions">
    {round.retry.length>0&&<button onClick={()=>setRound(begin(round.retry))}>{t('重练标记词')} · {round.retry.length}</button>}
    <button className="secondary" onClick={()=>setRound(begin(words))}>{t('重新练习全部')}</button>
   </div>
  </>}
 </section>;
}

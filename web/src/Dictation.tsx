import {useEffect,useRef,useState} from 'react';
import {Listen} from './Pronunciation.tsx';
import {PitchAccent} from './PitchAccent.tsx';
import {matchesReading} from './dictation.ts';
import type {Exercise} from './dictation.ts';
import {useUi} from './ui-language.tsx';

function Sentence({item,next,last}:{item:Exercise;next:()=>void;last:boolean}){
 const {t}=useUi();
 const {text,entry}=item;
 const [before,after]=text.ja.split(text.form);
 const [value,setValue]=useState('');
 const [heard,setHeard]=useState(false);
 const [revealed,reveal]=useState<'matched'|'shown'>();
 const [retry,setRetry]=useState(false);
 const title=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{
  title.current?.focus();
  const clear=()=>{setValue('');setRetry(false)};
  const hide=()=>{if(document.hidden)clear()};
  window.addEventListener('pagehide',clear);
  document.addEventListener('visibilitychange',hide);
  return ()=>{
   window.removeEventListener('pagehide',clear);
   document.removeEventListener('visibilitychange',hide);
  };
 },[]);
 function show(result:'matched'|'shown'){
  setValue('');setRetry(false);reveal(result);
 }
 function check(){
  if(!heard||!value.trim())return;
  if(matchesReading(value,text))show('matched');
  else setRetry(true);
 }
 return <div className="question-body" data-dictation={text.source}>
  <h3 ref={title} tabIndex={-1}>{t(revealed?'听一句，跟读一句。':'听句子，用假名补全空白。')}</h3>
  <div className="gap-sentence" lang="ja">{before}<b>{revealed?text.form:'（　　）'}</b>{after}</div>
  {revealed&&<p lang="ja" className="kana-cue">{text.kana}</p>}
  <Listen reading={text.kana} shadow record={!!revealed} onPlayed={()=>setHeard(true)}
   onAttempt={()=>{setHeard(false);setRetry(false)}}/>
  {!revealed?<div className="dictation-answer">
   <label>{t('缺词读音')}
    <input lang="ja" autoComplete="off" autoCorrect="off" autoCapitalize="none" spellCheck={false}
     maxLength={56} value={value} onChange={e=>{setValue(e.target.value);setRetry(false)}}
     onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing&&e.keyCode!==229)check()}}/>
   </label>
   <button disabled={!heard||!value.trim()} onClick={check}>{t('核对假名')}</button>
   <p className="muted" role="status">{t(retry?'请再听一次，或查看原句。':heard?'平假名、片假名均可。':'播放完毕后可核对，也可直接查看原句。')}</p>
   <button className="secondary" onClick={()=>show('shown')}>{t('查看原句并跟读')}</button>
  </div>:<>
   {revealed==='matched'&&<p className="feedback" role="status">{t('回答正确')}</p>}
   <div className="answer-copy" data-transcript>
    <strong lang="ja">{text.form} · {text.reading}</strong>
    <p><small>{t('例句来源')} · <a href={'https://tatoeba.org/en/sentences/show/'+text.source} target="_blank" rel="noreferrer">
     Tanaka Corpus / Tatoeba #{text.source}</a> · CC BY · JMdict #{text.id} · {t('义项')} {text.sense}</small></p>
    <small>{t('假名为项目标注。合成语音的音调可能与辞书不同。')}</small>
   </div>
   <PitchAccent entry={entry} practice/>
  </>}
  <div className="round-nav">
   <button className={revealed?'':'secondary'} onClick={next}>{t(last?'返回练习':revealed?'下一题':'跳过本题')}</button>
  </div>
 </div>;
}

export function Dictation({items,exit}:{items:Exercise[];exit:()=>void}){
 const {t}=useUi();
 const [index,setIndex]=useState(0);
 const item=items[index],last=index===items.length-1;
 return <section className="practice-round dictation">
  <div className="section-head">
   <b>{t('听写与跟读')} · {item.text.level}</b><span>{index+1} / {items.length}</span>
   <button className="secondary" onClick={exit}>{t('结束练习')}</button>
  </div>
  {items.length<5&&<small role="status">{t('只显示当前词典可核验的例句。')}</small>}
  <Sentence key={item.text.source} item={item} last={last} next={()=>last?exit():setIndex(index+1)}/>
 </section>;
}

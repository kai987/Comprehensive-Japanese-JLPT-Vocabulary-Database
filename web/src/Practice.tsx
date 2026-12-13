import {useEffect,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';
import {levels,mistakeSet,shuffled} from './practice.ts';
import type {Question,QuizMode} from './practice.ts';
import {Dictation} from './Dictation.tsx';
import type {Exercise} from './dictation.ts';
import {createQuestions,loadDictation} from './practice-loader.ts';
import type {WeakWord} from './study-progress.ts';
import {studyMeaning} from './study-meaning.ts';
import {makeCard,saveNew} from './review.ts';
import {supportsPlayback} from './morioki.ts';
import {Listen,Pronunciation} from './Pronunciation.tsx';
import {useUi} from './ui-language.tsx';

const modes:Record<QuizMode,[string,string]>={
 reading:['读音选择','看日文表记，选出正确读音。'],
 sentence:['例句填空','选择原句中缺少的词形。'],
 listening:['听力与跟读','听日语读音，选择假名并跟读。'],
 exam:['混合回忆练习','回忆读音和例句原词。其他措辞也可能成立。'],
 weak:['薄弱词专项','先回想读音和释义，再自行核对。']
};
const exercises={...modes,dictation:['听写与跟读','听五个例句，补全假名并跟读。']};
type Options={mode:keyof typeof exercises;level:string};
type Props={
 meta:Manifest;
 language:DefinitionLanguage;
 weak:WeakWord[];
 initialWeak:boolean;
 initialLevel?:string;
 onSaved:()=>void;
};
type Round={questions:Question[];answers:string[];index:number};

export function SaveWord({q,meta,onSaved}:{q:Pick<Question,'entry'|'pair'>}&Pick<Props,'meta'|'onSaved'>){
 const {t}=useUi();
 const [status,setStatus]=useState<'idle'|'saving'|'saved'|'exists'|'error'>('idle');
 async function save(){
  setStatus('saving');
  try{
   const added=await saveNew(await makeCard(q.entry,q.pair,meta.snapshot));
   setStatus(added?'saved':'exists');
   onSaved();
  }catch{setStatus('error')}
 }
 if(status==='saved'||status==='exists')return <small role="status">{t(status==='saved'?'已加入复习':'此卡片已存在，历史已保留')}</small>;
 return <><button className="secondary" disabled={status==='saving'} onClick={()=>void save()}>{t('加入复习')}</button>
  {status==='error'&&<span role="alert">{t('无法添加，请重试。')}</span>}</>;
}

function Explanation({q,language}:{q:Question;language:DefinitionLanguage}){
 const {t}=useUi();
 const {example,entry,pair}=q;
 const meaning=studyMeaning(example?{...entry,senses:entry.senses.filter(s=>s.id===example.sense),chineseReferences:[]}:entry,pair,language,t);
 return <div className="answer-copy">
  <div lang="ja"><strong>{pair.form}</strong>{pair.form!==pair.reading&&'　'+pair.reading}</div>
  {example&&<><p lang="ja">{example.ja}</p><p lang="en">{example.en}</p>
   <small>{t('例句来源')} · JMdict / {example.source_type} #{example.source_id} · {t('义项')} {example.sense}</small></>}
  <p>{meaning}</p>
  <small>JMdict #{entry.id}{entry.translations?.some(r=>r.review_status==='ai_revised_unreviewed'&&(!example||r.master_sense===example.sense))&&language!=='en'?' · '+t('AI复核修订，未人工审校'):''}</small>
 </div>;
}

export function Prompt({q,exam,answer,onAnswer,language,meta,onSaved,onNext,last,onRead}:{
 q:Question;exam:boolean;answer?:string;onAnswer:(value:string)=>void;onNext:()=>void;last:boolean;onRead?:()=>void;
}&Pick<Props,'language'|'meta'|'onSaved'>){
 const {t}=useUi();
 const [heard,setHeard]=useState(false),[revealed,setRevealed]=useState(false);
 const answered=answer!==undefined;
 const sentence=q.example?.ja.split(q.answer);
 const weak=q.kind==='weak';
 const heading=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{heading.current?.focus()},[]);
 return <div className="question-body">
  <h3 ref={heading} tabIndex={-1}>{t(modes[q.kind][1])}</h3>
  {q.kind==='listening'?(!answered&&<Listen reading={q.pair.reading} onAttempt={()=>setHeard(false)} onPlayed={()=>setHeard(true)}/>):
   sentence?<div className="gap-sentence" lang="ja">{sentence[0]}<b>{answered&&!exam?q.answer:'（　　）'}</b>{sentence[1]}</div>:
   <div lang="ja" className="practice-word">{q.pair.form}</div>}
  {q.kind==='listening'&&!answered&&!heard&&onRead&&
   <button type="button" className="secondary" onClick={onRead}>{t('改做读音选择')}</button>}
  {weak?!revealed&&<button onClick={()=>setRevealed(true)}>{t('显示读音与释义')}</button>:
   <div className="answer-grid">{q.choices.map((option,i)=><button key={option} lang="ja"
    disabled={answered||q.kind==='listening'&&!heard} onClick={()=>onAnswer(option)}
    aria-pressed={answer===option}
    data-state={answered&&!exam?(option===q.answer?'right':option===answer?'wrong':undefined):undefined}>
    <span>{i+1}</span>{option}{answered&&!exam&&(option===q.answer?' ✓':option===answer?' ×':'')}
   </button>)}</div>}
  {answered&&!exam&&!weak&&<p className="feedback" role="status">{answer===q.answer?t('回答正确'):t('正确答案')+' · '+q.answer}</p>}
  {(revealed||answered&&!exam)&&<>
   <Explanation q={q} language={language}/>
   <Pronunciation reading={q.pair.reading}/>
  </>}
  {weak&&revealed?<div className="round-nav">
   <button className="secondary" onClick={()=>onAnswer('')}>{t('需要再练')}</button>
   <button onClick={()=>onAnswer(q.answer)}>{t('已掌握')}</button>
  </div>:answered&&<div className="round-nav">
   {!exam&&<SaveWord q={q} meta={meta} onSaved={onSaved}/>}
   <button onClick={onNext}>{t(last?(exam?'交卷':'查看结果'):'下一题')}</button>
  </div>}
 </div>;
}

export function Practice({meta,language,weak,initialWeak,initialLevel,onSaved}:Props){
 const {t}=useUi();
 const [options,setOptions]=useState<Options>({mode:initialWeak?'weak':'reading',level:meta.offlineLevel??initialLevel??'N5'});
 const {mode,level}=options;
 const [round,setRound]=useState<Round>();
 const [items,setItems]=useState<Exercise[]>();
 const [loading,setLoading]=useState(false),[error,setError]=useState('');
 const request=useRef<AbortController|undefined>(undefined);
 const voice=supportsPlayback();
 useEffect(()=>()=>request.current?.abort(),[]);
 function reset(){
  request.current?.abort();setLoading(false);setRound(undefined);setItems(undefined);setError('');
 }
 async function start(){
  request.current?.abort();
  const controller=request.current=new AbortController();
  setLoading(true);setError('');
  try{
   if(mode==='dictation'){
    const rows=await loadDictation(meta,level,controller.signal);
    if(controller.signal.aborted)return;
    if(rows.length)setItems(rows);
    else setError('当前词典无法核验这些例句，请选择其他练习。');
    return;
   }
   const questions=await createQuestions(meta,mode,level,weak,controller.signal);
   if(controller.signal.aborted)return;
   if(questions.length)setRound({questions,index:0,answers:[]});
   else setError('没有足够的可用题目，请更换练习或等级。');
  }catch{
   if(!controller.signal.aborted)setError('题目加载失败，请检查词典或网络后重试。');
  }finally{if(!controller.signal.aborted)setLoading(false)}
 }
 if(items)return <Dictation items={items} exit={reset}/>;
 const exam=mode==='exam';
 const controlsDisabled=loading||mode==='weak'&&!weak.length||mode==='listening'&&!voice;
 if(!round)return <div className="practice-setup">
  <div className="section-head">
   <h3>{t('选择练习')}</h3>
   {mode!=='weak'&&<label>{t('JLPT 等级')} <select value={level} disabled={loading} onChange={e=>{setOptions({...options,level:e.target.value});setError('')}}>
    {levels.map(l=><option key={l} disabled={!!meta.offlineLevel&&l!==meta.offlineLevel}>{l}</option>)}
   </select></label>}
  </div>
  <div className="practice-modes">
   {(Object.keys(exercises) as Options['mode'][]).map(m=><button key={m} type="button" disabled={loading} aria-pressed={mode===m}
    onClick={()=>{setOptions({...options,mode:m});setError('')}}>
    <strong>{t(exercises[m][0])}</strong><small>{t(exercises[m][1])}</small>
   </button>)}
  </div>
  {mode==='weak'&&!weak.length&&<p>{t('暂无薄弱词汇。完成复习后可在这里查看。')}</p>}
  {(mode==='listening'||mode==='dictation')&&!voice&&<p>{t('此浏览器无法播放音频。可直接查看读音或原句。')} {mode==='listening'&&<button className="secondary" onClick={()=>setOptions({level,mode:'reading'})}>{t('改做读音选择')}</button>}</p>}
  {mode!=='weak'&&<p className="muted">{t('社区分级词汇练习，非官方试题。')}</p>}
  <p className="muted">{t('练习不改变复习计划，也不计入每日目标。')}</p>
  {error&&<p className="error" role="alert">{t(error)}</p>}
  <button onClick={()=>void start()} disabled={controlsDisabled}>{t(loading?'正在准备题目…':'开始练习')}</button>
  {loading&&<button className="secondary" onClick={reset}>{t('取消')}</button>}
 </div>;
 const {questions,answers,index}=round;
 const q=questions[index];
 const missed=q?[]:mistakeSet(questions,answers);
 return <section className="practice-round">
  <div className="section-head"><b>{t(exercises[mode][0])}{mode==='weak'?'':' · '+level}</b>
   {q&&<span>{index+1} / {questions.length}</span>}
   <button className="secondary" onClick={reset}>{t(q?'结束练习':'返回练习')}</button></div>
  {q?<Prompt key={index} q={q} exam={exam} answer={answers[index]} last={index+1===questions.length}
   onAnswer={value=>setRound({...round,answers:[...answers,value],index:mode==='weak'?index+1:index})}
   onRead={()=>{reset();setOptions({mode:'reading',level})}}
   onNext={()=>setRound({...round,index:index+1})} language={language} meta={meta} onSaved={onSaved}/>:
   <div className="practice-report">
    <h3 role="status">{t('练习结果')} · {questions.length-missed.length} / {questions.length}</h3>
    {missed.length>0&&<button onClick={()=>setRound({questions:shuffled(missed),index:0,answers:[]})}>{t('重练错题')} · {missed.length}</button>}
    {questions.map((row,i)=><article key={i}>
     <b>{i+1}. {answers[i]===row.answer?'✓':'×'} {t('正确答案')} · {row.answer}</b>
     {answers[i]!==row.answer&&answers[i]&&<p>{t('你的答案')} · {answers[i]}</p>}
     <Explanation q={row} language={language}/>
     {mode!=='weak'&&<SaveWord q={row} meta={meta} onSaved={onSaved}/>}
    </article>)}
   </div>}
 </section>;
}

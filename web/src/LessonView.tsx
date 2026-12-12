import {useEffect,useMemo,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {initialCheckpoint,score} from './learning-path.ts';
import type {Course,Lesson,Checkpoint,LessonAction} from './learning-path.ts';
import {recordStep,StaleLesson} from './lesson-store.ts';
import {exampleFor,lessonQuestion,loadWords} from './lesson-content.ts';
import type {LessonWord} from './lesson-content.ts';
import {definitionLanguage,rememberDefinitionLanguage} from './japanese-definitions.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';
import {applies,studyMeaning} from './study-meaning.ts';
import {Listen} from './Pronunciation.tsx';
import {Prompt} from './Practice.tsx';
import {makeCard,saveNewCards} from './review.ts';
import type {Navigate} from './Learn.tsx';

type Props={meta:Manifest;course:Course;lesson:Lesson;saved?:Checkpoint;navigate:Navigate};

function SaveWords({words,meta,bulk=false}:{words:LessonWord[];meta:Manifest;bulk?:boolean}){
 const {t}=useUi();
 const [status,setStatus]=useState<'idle'|'saving'|'failed'|number>('idle');
 async function save(){
  setStatus('saving');
  try{
   const cards=await Promise.all(words.map(({entry,pair})=>makeCard(entry,pair,meta.snapshot)));
   setStatus(await saveNewCards(cards));
  }catch{setStatus('failed')}
 }
 if(typeof status==='number')return <span role="status">{status===0?t('已在复习列表中'):t('已加入复习')+(bulk?' · '+status:'')}</span>;
 return <>
  <button className="secondary" disabled={status==='saving'} onClick={()=>void save()}>
   {t(bulk?'将错词加入复习':'加入复习')}{bulk?' · '+words.length:''}
  </button>
  {status==='failed'&&<small role="alert">{t('无法添加，请重试。')}</small>}
 </>;
}

function WordCard({word,language,meta,navigate}:{word:LessonWord;language:DefinitionLanguage;meta:Manifest;navigate:Navigate}){
 const {t}=useUi();
 const {entry,pair}=word;
 const example=exampleFor(word,language);
 // Keep the main gloss and sentence on the same sense. Never promote
 // an unassigned reference by narrowing its entry to a single sense.
 const focused=example?{...entry,senses:entry.senses.filter(s=>s.id===example.sense),chineseReferences:[]}:entry;
 const meaning=studyMeaning(focused,pair,language,t);
 const revised=language!=='en'&&focused.translations?.some(tr=>tr.review_status==='ai_revised_unreviewed'&&
   focused.senses.some(s=>s.id===tr.master_sense&&applies(s,pair)));
 return <div className="word-card">
  <div className="word-title">
   <div lang="ja"><h3>{pair.form}</h3>{pair.form!==pair.reading&&<p>{pair.reading}</p>}</div>
   <Listen reading={pair.reading}/>
  </div>
  <div className="lesson-meaning">{meaning||t('请打开词条查看完整释义。')}</div>
  <small>JMdict #{entry.id}{revised&&' · '+t('AI复核修订，未人工审校')}</small>
  {example&&<div className="lesson-example">
   <p lang="ja">{example.ja}</p>
   {example.zh&&<p lang="zh">{example.zh}</p>}
   {example.en&&<p lang="en">{example.en}</p>}
   <small>{t('义项')} {example.sense} · {example.source?'JMdict / '+example.source:t('项目原创 · AI辅助，未审校')}</small>
  </div>}
  <div className="word-actions">
   <button className="text-button" onClick={()=>navigate({kind:'entry',id:entry.id})}>{t('查看完整词条')} →</button>
   <SaveWords words={[word]} meta={meta}/>
  </div>
 </div>;
}

function CheckWord({words,index,meta,language,onComplete}:{
 words:LessonWord[];index:number;meta:Manifest;language:DefinitionLanguage;onComplete:(right:boolean)=>void;
}){
 const [answer,setAnswer]=useState<string>();
 const q=useMemo(()=>lessonQuestion(words[index],words,index),[words,index]);
 return <Prompt q={q} answer={answer} exam={false} last={index===words.length-1}
  onAnswer={value=>q.kind==='weak'?onComplete(value===q.answer):setAnswer(value)}
  onNext={()=>onComplete(answer===q.answer)} onSaved={()=>{}} language={language} meta={meta}/>;
}

function Complete({words,row,navigate,course,meta,restart}:{
 words:LessonWord[];row:Checkpoint;restart:()=>void;
}&Pick<Props,'course'|'meta'|'navigate'>){
 const {t}=useUi();
 const missed=words.filter((_,i)=>!row.answers[i]);
 const next=row.lesson+1;
 return <div className="lesson-complete">
  <h3>{t('课程完成')}</h3>
  <strong>{score(row.answers)} / {words.length}</strong>
  <p>{t('最佳成绩')} · {row.best} / {words.length}</p>
  <p className="muted">{t('课程成绩不会改变复习计划。')}</p>
  <div className="lesson-report">{words.map(({entry,pair},i)=>
   <button key={entry.id} onClick={()=>navigate({kind:'entry',id:entry.id})}>
    <span className={row.answers[i]?'right':'miss'} aria-label={t(row.answers[i]?'回答正确':'需要再练')}>{row.answers[i]?'✓':'×'}</span>
    <b lang="ja">{pair.form}</b><span lang="ja">{pair.reading}</span>
   </button>)}</div>
  <div className="word-actions">
   {missed.length>0&&<SaveWords words={missed} meta={meta} bulk/>}
   <button className="secondary" onClick={restart}>{t('重新学习')}</button>
   <button onClick={()=>navigate(next<=course.lessons.length?{kind:'learn',level:course.level,lesson:next}:{kind:'learn',level:course.level})}>
    {t(next<=course.lessons.length?'下一课':'课程目录')} →
   </button>
  </div>
  <button className="text-button" onClick={()=>navigate({kind:'review'})}>{t('前往复习')}</button>
 </div>;
}

export function LessonView({meta,course,lesson,saved,navigate}:Props){
 const {t}=useUi();
 const [language,setLanguage]=useState(definitionLanguage);
 const [row,setRow]=useState(()=>saved??initialCheckpoint(course,lesson.number));
 const [words,setWords]=useState<LessonWord[]>();
 const [failed,setFailed]=useState(false),[retry,setRetry]=useState(0),[issue,setIssue]=useState('');
 const [writing,setWriting]=useState(false),pending=useRef(false);
 const heading=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{
  const controller=new AbortController();
  setFailed(false);
  loadWords(meta,course.level,lesson,controller.signal).then(rows=>{
   if(!controller.signal.aborted)setWords(rows);
  }).catch(()=>{if(!controller.signal.aborted)setFailed(true)});
  return ()=>controller.abort();
 },[meta,course,lesson,retry]);
 useEffect(()=>{
  if(!words||!heading.current)return;
  heading.current.focus({preventScroll:true});
  if(window.matchMedia('(max-width: 740px)').matches)heading.current.closest('.lesson-view')?.scrollIntoView({block:'start'});
 },[words,row.step]);
 async function move(action:LessonAction){
  if(pending.current)return;
  pending.current=true;setWriting(true);setIssue('');
  try{setRow(await recordStep(course,row,action))}
  catch(e){setIssue(e instanceof StaleLesson?'另一页面已更新课程，请重新加载最新进度。':'无法保存进度，请重试。')}
  finally{pending.current=false;setWriting(false)}
 }
 const n=lesson.words.length,study=row.step<n,complete=row.step===2*n;
 const index=study?row.step:row.step-n;
 return <section className="lesson-view">
  <div className="section-head">
   <button className="text-button" onClick={()=>navigate({kind:'learn',level:course.level})}>← {t('课程目录')}</button>
   <b>{course.level}　/　{t('课程')} {lesson.number}</b>
  </div>
  {failed?<p role="alert">{t('词条加载失败，进度已保留。')} <button onClick={()=>setRetry(x=>x+1)}>{t('重试')}</button></p>:
   !words?<p role="status">{t('正在加载课程…')}</p>:<>
   <div className="section-head step-head">
    <h2 ref={heading} tabIndex={-1}>{t(study?'认识新词':complete?'学习结果':'随堂测验')}{!complete&&' · '+(index+1)+' / '+n}</h2>
    {!complete&&<div className="language-buttons">{([['ja','日文优先'],['zh','中文'],['en','英文']] as const).map(([key,label])=>
     <button key={key} aria-pressed={language===key} onClick={()=>{setLanguage(key);rememberDefinitionLanguage(key)}}>{t(label)}</button>)}</div>}
   </div>
   <progress aria-label={t('课程进度')} max={2*n} value={row.step}/>
   {issue&&<p role="alert">{t(issue)} <button onClick={()=>location.reload()}>{t('刷新页面')}</button></p>}
   <fieldset disabled={writing}>
    {study?<>
     <WordCard key={index} word={words[index]} meta={meta} language={language} navigate={navigate}/>
     <div className="round-nav">
      <button className="secondary" disabled={!index} onClick={()=>void move('previous')}>← {t('上一个词')}</button>
      <button onClick={()=>void move('next')}>{t(index===n-1?'开始测验':'下一个词')} →</button>
     </div>
    </>:complete?<Complete words={words} row={row} meta={meta} navigate={navigate} course={course} restart={()=>void move('restart')}/>:
     <CheckWord key={index} words={words} index={index} meta={meta} language={language} onComplete={right=>void move(right)}/>}
   </fieldset>
  </>}
 </section>;
}

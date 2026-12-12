import {useEffect,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {levels} from './practice.ts';
import {SaveWord} from './Practice.tsx';
import {credit,license,licenseUrl,paperById,papers,sourceUrl} from './exam-content.ts';
import type {Bound} from './exam-content.ts';
import {clock,deadline,secondsLeft} from './exam-session.ts';
import type {Attempt,Command,Report} from './exam-session.ts';
import {useExam,usePaper} from './use-exam.ts';
import './exam.css';

type Props={meta:Manifest;onSaved:()=>void};
type Run=(command:Command)=>Promise<void>;
const kind={first:'首次作答',repeat:'再次作答',retry:'错题重练'};

function Label({row}:{row:Attempt}){
 const {t}=useUi();
 return <span>{row.set} · {t(kind[row.kind])} · {t(row.timed?'计时':'不限时')}</span>;
}

function History({history,show}:{history:Report[];show:(id:string)=>void}){
 const {t,lang}=useUi();
 return <section className="exam-history">
  <h3>{t('本机考试记录')}</h3>
  <small>{t('仅保存在此浏览器，不随学习备份导出。')}</small>
  {!history.length&&<p>{t('交卷后将在这里显示成绩。')}</p>}
  {history.map(row=><button key={row.id} className="secondary" data-attempt={row.kind} onClick={()=>show(row.id)}>
   <Label row={row}/>
   <small>{new Date(row.started).toLocaleString(lang)} · {clock(Math.floor(row.elapsed/1000))}</small>
   <b>{t('正确')} {row.correct} · {t('错误')} {row.incorrect} · {t('未作答')} {row.unanswered}</b>
  </button>)}
 </section>;
}

function Running({row,rows,time,run,busy}:{row:Attempt;rows?:Bound[];time:number;run:Run;busy:boolean}){
 const {t}=useUi();
 const title=useRef<HTMLHeadingElement>(null);
 const [confirm,setConfirm]=useState(false);
 const {index,answers,flags,items}=row;
 const current=rows?.[items[index]];
 const disabled=time>=deadline(row);
 const token={id:row.id,revision:row.revision,atIndex:index};
 const go=(n:number)=>void run({...token,type:'move',index:n});
 const answer=(choice:number|null)=>void run({...token,type:'answer',choice});
 const empty=answers.filter(a=>a===null).length;
 const seconds=secondsLeft(row,time);
 useEffect(()=>{title.current?.focus()},[index,confirm,current]);
 return <section data-exam-running>
  <div className="exam-meta">
   <Label row={row}/>
   <b role="timer" data-low={row.timed&&seconds<=60}>
    {t(row.timed?'剩余时间':'已用时间')} {clock(row.timed?seconds:Math.floor((Math.max(row.updated,time)-row.started)/1000))}
   </b>
  </div>
  <span role="status">{row.timed&&seconds<=60&&seconds>0?t('剩余时间不足一分钟。'):''}</span>
  <nav aria-label={t('题目导航')} className="exam-map">
   {items.map((n,i)=><button key={n} className="secondary" data-answered={answers[i]!==null}
    aria-current={i===index?'step':undefined} disabled={disabled||confirm}
    aria-label={String(i+1)+' · '+t(answers[i]===null?'未作答':'已作答')+(flags[i]?' · '+t('已标记'):'')}
    onClick={()=>go(i)}>{i+1}{flags[i]?' ⚑':answers[i]!==null?' ✓':''}</button>)}
  </nav>
  <p className="exam-tally">{t('未作答')} {empty} · {t('已标记')} {flags.filter(Boolean).length}</p>
  {confirm?<div className="exam-confirm">
   <h3 ref={title} tabIndex={-1}>{t('确认交卷？')}</h3>
   <p>{t('未答题将单独列出，提交后不能再修改。')}</p>
   <button className="secondary" onClick={()=>setConfirm(false)}>{t('继续作答')}</button>
   <button disabled={disabled||busy} onClick={()=>void run({...token,type:'submit'})}>{t('确认提交')}</button>
  </div>:<>
   {current&&<div className="exam-question">
    <h3 ref={title} tabIndex={-1}>{index+1} / {items.length} · {t('请选择正确的读音。')}</h3>
    <div lang="ja" className="practice-word">{current.item.form}</div>
    <div className="answer-grid" role="group" aria-label={t('读音选项')}>
     {current.item.choices.map((choice,i)=><button key={choice} lang="ja" aria-pressed={answers[index]===i}
      disabled={disabled} onClick={()=>answer(i)}><span>{i+1}</span>{choice}</button>)}
    </div>
    <div className="exam-tools">
     <button className="secondary" disabled={disabled} aria-pressed={flags[index]}
      onClick={()=>void run({...token,type:'flag'})}>{t(flags[index]?'取消标记':'标记本题')}</button>
     <button className="secondary" disabled={disabled||answers[index]===null} onClick={()=>answer(null)}>{t('清除选择')}</button>
    </div>
   </div>}
   <div className="round-nav">
    {current&&<button className="secondary" disabled={disabled||index===0} onClick={()=>go(index-1)}>{t('上一题')}</button>}
    <button className="secondary" disabled={disabled} onClick={()=>setConfirm(true)}>{t('提交练习')}</button>
    {current&&index<items.length-1&&<button disabled={disabled} onClick={()=>go(index+1)}>{t('下一题')}</button>}
   </div>
  </>}
 </section>;
}

function Results({row,rows,meta,onSaved,back,retry,busy}:Props&{
 row:Report;rows?:Bound[];back:()=>void;retry:()=>void;busy:boolean
}){
 const {t}=useUi();
 const title=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{title.current?.focus()},[row.id]);
 return <section data-exam-result={row.kind}>
  <div className="exam-meta"><Label row={row}/><span>{t('已用时间')} {clock(Math.floor(row.elapsed/1000))}</span></div>
  <h3 ref={title} tabIndex={-1}>{t(row.reason==='expired'?'时间到，已自动交卷。':'练习结果')}</h3>
  <div className="exam-score">
   <strong>{row.correct} / {row.items.length}</strong>
   <span>{t('正确')} <b data-count="correct">{row.correct}</b></span>
   <span>{t('错误')} <b data-count="incorrect">{row.incorrect}</b></span>
   <span>{t('未作答')} <b data-count="unanswered">{row.unanswered}</b></span>
  </div>
  <p>{t('仅显示本次答对的题数，不能换算为官方分数或预测合格。')}</p>
  <div className="exam-tools">
   <button className="secondary" onClick={back}>{t('返回选卷')}</button>
   {rows&&row.correct<row.items.length&&<button disabled={busy} onClick={retry}>{t('重练错误和未答题（不限时）')}</button>}
  </div>
  {rows&&row.items.map((n,index)=>{
   const {item,entry}=rows[n];
   const chosen=row.answers[index];
   const response=chosen===null?undefined:item.choices[chosen];
   const sense=entry.senses.find(s=>s.id===item.sense)!;
   return <article className="answer-copy" key={item.id} data-item-id={item.id}>
    <b>{index+1}. {t(response===undefined?'未作答':response===item.reading?'正确':'错误')} {row.flags[index]&&'⚑'}</b>
    <p lang="ja"><strong>{item.form} · {item.reading}</strong></p>
    {response&&response!==item.reading&&<p>{t('你的答案')} · <span lang="ja">{response}</span></p>}
    <p lang="en">{sense.glosses.map(g=>g.text).join(' · ')}</p>
    <small>{t('此表记在当前词典中仅有上述读音。')} JMdict #{entry.id} · {t('义项')} {sense.id}</small>
    <div><SaveWord meta={meta} q={{entry,pair:item}} onSaved={onSaved}/></div>
   </article>;
  })}
 </section>;
}

export default function Examination({meta,onSaved}:Props){
 const {t}=useUi();
 const {session,active,report,time,busy,failed,stale,run,show}=useExam();
 const [selected,choose]=useState((meta.offlineLevel??'N5')+'-A-v1');
 const [timed,setTimed]=useState(true);
 const record=active??report;
 const paper=paperById(record?.set??selected);
 const {rows,missing,reload}=usePaper(meta,paper);
 const verified=paper&&(!record||record.digest===paper.digest)?rows:undefined;
 function start(parent?:string){
  if(!verified||!paper)return;
  void run({type:'start',id:crypto.randomUUID(),set:paper.id,digest:paper.digest,timed,parent});
 }
 if(failed)return <p role="alert">{t('本机考试记录暂时不可用，请重试。')}
  <button onClick={()=>void run({type:'read'})}>{t('重试')}</button></p>;
 if(!session)return <p role="status">{t('正在准备题目…')}</p>;
 return <div className="exam" data-examination>
  <h2>{t('JLPT 词汇考试练习')}</h2>
  <small>{t('非官方练习。仅在本机记录，不影响课程成绩、掌握度或复习计划。')}</small>
  {stale&&<p role="alert">{t('其他页面已更改练习，已载入最新记录。')}</p>}
  {missing||record&&record.digest!==paper?.digest?<p role="alert" data-exam-missing>
   {t('当前词典无法核验此卷。请重新连接或打开相应等级的词典。')}
   <button className="secondary" onClick={reload}>{t('重试')}</button></p>:
   !rows&&<p role="status">{t('正在准备题目…')}</p>}
  {active?<Running row={active} rows={verified} time={time} run={run} busy={busy}/>:
   report?<Results row={report} rows={verified} meta={meta} onSaved={onSaved} busy={busy}
    back={()=>show(undefined)} retry={()=>start(report.id)}/>:<>
    <div className="exam-config">
     <label>{t('JLPT 等级')} <select value={selected.slice(0,2)} onChange={e=>choose(e.target.value+'-A-v1')}>
      {levels.map(l=><option key={l} disabled={!!meta.offlineLevel&&l!==meta.offlineLevel}>{l}</option>)}
     </select></label>
     <label>{t('练习卷')} <select value={selected} onChange={e=>choose(e.target.value)}>
      {papers.filter(p=>p.level===selected.slice(0,2)).map(p=><option key={p.id}>{p.id}</option>)}
     </select></label>
    </div>
    <p>{t('每级两卷，每卷十道读音题。语境题为零，尚无干扰项人工审核记录。')}</p>
    <fieldset className="exam-mode">
     <legend>{t('时间设置')}</legend>
     <label><input type="radio" name="duration" checked={timed} onChange={()=>setTimed(true)}/>{t('计时')} · 10:00</label>
     <label><input type="radio" name="duration" checked={!timed} onChange={()=>setTimed(false)}/>{t('不限时')}</label>
    </fieldset>
    {timed&&<p>{t('十分钟是练习时限。离开页面后计时继续，时间到自动交卷。')}</p>}
    <button disabled={!verified||busy} onClick={()=>start()}>{t('开始答题')}</button>
    <History history={session.history} show={show}/>
   </>}
  <p className="exam-sources"><small>{t('原创练习。读音经词典自动核对，未经人工审校。')} <a href={sourceUrl} target="_blank" rel="noreferrer">{credit}</a> · <a href={licenseUrl} target="_blank" rel="noreferrer">{license}</a></small></p>
 </div>;
}

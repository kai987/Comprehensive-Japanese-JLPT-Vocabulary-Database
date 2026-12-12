import {useEffect,useMemo,useRef,useState} from 'react';
import {useUi} from './ui-language.tsx';
import type {Navigate} from './Learn.tsx';
import type {Manifest} from './catalog.ts';
import type {Course,Checkpoint} from './learning-path.ts';
import {dailyPlan,placementResult} from './adaptive.ts';
import type {Evidence,Mastery,Plan,Reason,Suggestion} from './adaptive.ts';
import evidence from './adaptive-evidence.json' with {type:'json'};
import {appendReview,bindingStatus,preview,signature,updateCard} from './review.ts';
import type {StudySnapshot} from './review.ts';
import type {Grade} from 'ts-fsrs';
import {detail} from './catalog-client.ts';
import {studyMeaning} from './study-meaning.ts';
import {definitionLanguage} from './japanese-definitions.ts';
import './adaptive.css';

const states:Record<Mastery,string>={unseen:'未接触',learning:'学习中',weak:'需加强',established:'已巩固',unverified:'待核对'};
const reasons:Record<Reason,string>={due:'已到复习时间',difficult:'最近复习时感到困难',missed:'随堂测验中答错',resume:'继续未完成的课程',new:'尚未学习的新词'};
type Props={course:Course;meta:Manifest;checkpoints:ReadonlyMap<number,Checkpoint>;history:StudySnapshot;
 now:number;goal:number;navigate:Navigate;choose:(level:string)=>void;refresh:()=>void};

function Placement({bands,close,choose}:{bands:Evidence[];close:()=>void;choose:Props['choose']}){
 const {t}=useUi();
 const [answers,setAnswers]=useState<boolean[]>([]);
 const {band,question,index,correct}=placementResult(bands,answers);
 const title=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{title.current?.focus()},[answers]);
 return <div className="placement">
  <div className="section-head">
   <h4 ref={title} tabIndex={-1}>{t('读音自测')} · {band.level} {question?' · '+(index!+1)+' / 4':''}</h4>
   <button className="text-button" data-skip-placement onClick={close}>{t(question?'跳过自测':'返回计划')}</button>
  </div>
  <p>{t('仅供选课参考，不预测考试成绩。答案不保存，不改变复习计划。')}</p>
  {bands.length>1&&<p>{t('每组四题，答对三题可尝试下一组。可随时跳过。')}</p>}
  {bands.length===1&&<p>{t('离线自测仅使用已下载等级。')}</p>}
  {question?<div key={answers.length}>
   <p className="probe-word" lang="ja">{question.form}</p>
   <div className="answer-grid">{question.choices.map(choice=><button key={choice} lang="ja"
    onClick={()=>setAnswers([...answers,choice===question.answer])}>{choice}</button>)}</div>
   <button className="secondary" data-unknown onClick={()=>setAnswers([...answers,false])}>{t('不知道')}</button>
  </div>:<div role="status" data-placement-result={band.level}>
   <p>{t('本组正确')} · {correct} / 4</p>
   <p>{t(bands.length===1?'可继续练习当前等级':'建议起点')} · <strong>{band.level}</strong></p>
   <button onClick={()=>{close();choose(band.level)}}>{t('查看课程')} · {band.level}</button>
  </div>}
 </div>;
}

function Dashboard({plan,navigate}:{plan:Plan;navigate:Navigate}){
 const {t}=useUi();
 const [filter,setFilter]=useState<Mastery|undefined>(),[page,setPage]=useState(0);
 const groups=Object.keys(states) as Mastery[];
 const words=filter?plan.words.filter(w=>w.state===filter):plan.words;
 const pages=Math.max(1,Math.ceil(words.length/10)),current=Math.min(page,pages-1);
 return <div className="mastery">
  <div className="mastery-bar" aria-hidden="true">{groups.map(k=><span key={k} data-mastery={k} style={{flexGrow:plan.counts[k]}}/>)}</div>
  <div className="mastery-counts" role="group" aria-label={t('按掌握情况筛选')}>
   {groups.map(k=><button key={k} data-mastery={k} aria-pressed={filter===k}
    onClick={()=>{setFilter(filter===k?undefined:k);setPage(0)}}>
     <span>{t(states[k])}</span><strong>{plan.counts[k]}</strong>
   </button>)}
  </div>
  <p>{t('本级复习回忆率')} · {t('最近七天')} {plan.current.percent===undefined?'—':plan.current.percent+'%'} · {t('此前七天')} {plan.prior.percent===undefined?'—':plan.prior.percent+'%'}</p>
  <details>
   <summary>{t('如何判断掌握情况')}</summary>
   <p>{t('未接触表示没有学习记录。学过或已加入复习的词归为学习中。')}</p>
   <p>{t('最近五次复习中有忘记或困难，或最近一次随堂测验答错，表示需加强。之后连续两次记得或容易可解除。')}</p>
   <p>{t('最近三次在不同日期均评为记得或容易，且没有未解决的错题，表示已巩固。待核对的卡片不参与推荐。')}</p>
  </details>
  <table>
   <caption>{t('掌握情况')} · {filter?t(states[filter]):t('全部')} · {words.length}</caption>
   <thead><tr><th scope="col">{t('单词')}</th><th scope="col">{t('课程')}</th><th scope="col">{t('掌握情况')}</th></tr></thead>
   <tbody>{words.slice(current*10,current*10+10).map(w=><tr key={w.id}>
    <th scope="row"><button className="text-button" lang="ja" onClick={()=>navigate({kind:'entry',id:w.id})}>{w.form} · {w.reading}</button></th>
    <td>{w.lesson}</td><td>{t(states[w.state])}</td>
   </tr>)}</tbody>
  </table>
  {pages>1&&<div className="course-pages">
   <button className="secondary" disabled={!current} onClick={()=>setPage(current-1)}>{t('上一页')}</button>
   <span aria-live="polite">{current+1} / {pages}</span>
   <button className="secondary" disabled={current===pages-1} onClick={()=>setPage(current+1)}>{t('下一页')}</button>
  </div>}
 </div>;
}

function Recall({word,meta,close,navigate,rated}:{word:Suggestion;meta:Manifest;close:()=>void;navigate:Navigate;rated:()=>void}){
 const {t}=useUi();
 const [answer,setAnswer]=useState<string>(),[error,setError]=useState(false),[busy,setBusy]=useState(false);
 const writing=useRef(false);
 const {card}=word;
 useEffect(()=>{
  const controller=new AbortController();
  async function reveal(){
   const entry=await detail(meta,word.id,controller.signal,'study');
   if(entry.id!==word.id||card&&bindingStatus(card,entry,meta.snapshot,await signature(entry))!=='current')throw Error();
   const meaning=studyMeaning(entry,word,definitionLanguage(),t);
   if(!controller.signal.aborted)setAnswer(meaning);
  }
  void reveal().catch(()=>{if(!controller.signal.aborted)setError(true)});
  return ()=>controller.abort();
 },[meta,card,word,t]);
 async function rate(grade:Grade){
  if(!card||writing.current||word.reason!=='due'||answer===undefined)return;
  writing.current=true;setBusy(true);
  try{
   await updateCard(card,appendReview(card,grade));
   rated();
  }catch{setError(true)}
  finally{writing.current=false;setBusy(false)}
 }
 return <div className="plan-recall">
  {error?<p role="alert">{t('无法核对或保存这张卡片，请刷新计划。')}</p>:answer===undefined?<p role="status">{t('正在加载词条…')}</p>:<>
   <strong lang="ja">{word.form} · {word.reading}</strong>
   <p>{answer}</p>
   {word.reason==='due'&&card&&<div className="plan-grades">
    {preview(card).map(({grade})=><button key={grade} data-grade={grade} disabled={busy}
     onClick={()=>void rate(grade as Grade)}>{t(['','忘记','困难','记得','容易'][grade])}</button>)}
   </div>}
  </>}
  <div className="word-actions">
   <button disabled={busy} className="secondary" onClick={close}>{t('关闭')}</button>
   <button disabled={busy} className="text-button" onClick={()=>navigate({kind:'entry',id:word.id})}>{t('查看完整词条')} →</button>
  </div>
 </div>;
}

function Suggestions({plan,course,meta,navigate,refresh}:{plan:Plan}&Pick<Props,'course'|'meta'|'navigate'|'refresh'>){
 const {t}=useUi();
 const [open,setOpen]=useState<number>(),[notice,setNotice]=useState(false);
 const pace={lighter:'降低新词量，优先巩固',steady:'保持适中节奏',strong:'近期回忆稳定，可多学新词'};
 return <>
  <div className="plan-intro">
   <p>{t(pace[plan.pace])} · {t('本轮新词上限')} {plan.newLimit}</p>
   <button className="text-button" onClick={refresh}>{t('刷新计划')}</button>
  </div>
  <p className="plan-note">{t('每日目标按已评分的卡片计算。查看建议或做题不会增加计数。')}</p>
  {notice&&<p role="status">{t('评分已保存')}</p>}
  {!plan.items.length&&<p>{t(!plan.limit?'已达标':'本级暂无推荐，可自行选择课程。')}</p>}
  <ol className="daily-queue">
   {plan.items.map((word,i)=>{
    const lesson=word.reason==='new'||word.reason==='resume';
    if(word.reason==='new'&&plan.items[i-1]?.reason==='new'&&plan.items[i-1].lesson===word.lesson)return null;
    const batch=word.reason==='new'?plan.items.filter(w=>w.reason==='new'&&w.lesson===word.lesson):[word];
    return <li key={word.id} data-reason={word.reason}>
     <div className="queue-line">
      <span className="plan-number">{i+1}{batch.length>1?'–'+(i+batch.length):''}</span>
      <div>{word.reason==='new'?<div className="plan-new">{batch.map(item=>
       <button className="text-button" key={item.id} lang="ja" onClick={()=>navigate({kind:'entry',id:item.id})}>{item.form}</button>
      )}</div>:<b lang="ja">{word.form}</b>}<small>{t(reasons[word.reason])} · {t('课程')} {word.lesson}</small></div>
      {lesson?<button className="secondary" onClick={()=>navigate({kind:'learn',level:course.level,lesson:word.lesson})}>
       {t(word.reason==='new'?'查看课程':'继续学习')} →</button>:
       <button className="secondary" aria-expanded={open===word.id} onClick={()=>{setNotice(false);setOpen(open===word.id?undefined:word.id)}}>
        {t(word.reason==='due'?'显示答案并评分':'显示读音与释义')}</button>}
     </div>
     {open===word.id&&!lesson&&<Recall word={word} meta={meta} close={()=>setOpen(undefined)} navigate={navigate}
      rated={()=>{setOpen(undefined);setNotice(true);refresh()}}/>}
    </li>;
   })}
  </ol>
  {plan.due>0&&<button className="text-button" onClick={()=>navigate({kind:'review'})}>{t('前往复习')} →</button>}
  {plan.counts.unverified>0&&<p>{t('部分卡片需在复习页面核对，未纳入计划。')}</p>}
  <details>
   <summary>{t('如何安排今日计划')}</summary>
   <p>{t('先复习到期卡片，再练薄弱词、继续课程、学习新词。每轮最多二十个词，不超过今日剩余目标。')}</p>
   <p>{t('本级七天内至少有三次重复复习时，回忆率低于70%安排四分之一的新词额度，达到90%开放全部额度，其余情况为一半。')}</p>
  </details>
 </>;
}

export function DailyLearning(props:Props){
 const {course,checkpoints,goal,history,now,meta,choose,navigate}=props;
 const {t}=useUi();
 const [view,setView]=useState<'plan'|'mastery'|'placement'>('plan');
 const source:Evidence|undefined=evidence.find(e=>e.key===course.key);
 const plan=useMemo(()=>source&&dailyPlan(course,checkpoints,history,source,goal,now),[course,checkpoints,history,source,goal,now]);
 if(!plan||!source)return <p className="muted">{t('当前课程没有可核验的推荐数据，仍可手动学习。')}</p>;
 return <section data-daily-plan className="daily-plan" aria-label={t('个性化学习')+' '+course.level}>
  <div className="plan-head">
   <div className="plan-switch" role="group" aria-label={t('学习视图')}>
    <button aria-pressed={view==='plan'} data-plan-tab onClick={()=>setView('plan')}>{t('今日计划')} · {plan.items.length}</button>
    <button aria-pressed={view==='mastery'} data-mastery-tab onClick={()=>setView('mastery')}>{t('掌握情况')} · {course.level}</button>
   </div>
   <button className="text-button" data-placement-start onClick={()=>setView('placement')}>{t('读音自测')} →</button>
  </div>
  {view==='placement'?<Placement bands={meta.offlineLevel||meta.mode==='local'?[source]:evidence} close={()=>setView('plan')} choose={choose}/>:
   view==='mastery'?<Dashboard plan={plan} navigate={navigate}/>:<Suggestions {...props} plan={plan}/>}
 </section>;
}

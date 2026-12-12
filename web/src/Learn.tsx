import {useEffect,useState} from 'react';
import type {Manifest} from './catalog.ts';
import type {LearnRoute,ReviewRoute} from './dictionary-route.ts';
import {useUi} from './ui-language.tsx';
import {loadCourse} from './lesson-content.ts';
import {validLevel} from './learning-path.ts';
import type {Course} from './learning-path.ts';
import {loadLessons} from './lesson-store.ts';
import {levels} from './practice.ts';
import {DailyLearning} from './DailyLearning.tsx';
import type {StudySnapshot} from './review.ts';
import {createStudySession,dueCount} from './review.ts';
import {goalKey,goalValue,studyProgress} from './study-progress.ts';
import {observeStudyWrites} from './study-notifications.ts';
import {LessonView} from './LessonView.tsx';
import {LessonBackup} from './LessonBackup.tsx';
import './study.css';
import './learn.css';

export type Navigate=(route:LearnRoute|ReviewRoute|{kind:'entry';id:number})=>void;
type Props={meta:Manifest;route:LearnRoute;navigate:Navigate};
type Summary=Awaited<ReturnType<typeof loadLessons>>;
type Loaded={course:Course;summary:Summary};
const lastLevel='jlpt-learning-level-v1';
function preferredLevel(){
 try{
  const level=localStorage.getItem(lastLevel);
  if(validLevel(level))return level;
 }catch{}
 return 'N5';
}

type Choose=(level:string)=>void;
type Activity={history:StudySnapshot;now:number;goal:number;due:number;reviewed:number;weak:number;summary:Summary};
function useActivity(course:Course,summary:Summary){
 const [data,setData]=useState<Activity>();
 const [failed,setFailed]=useState(false);
 const [session]=useState(createStudySession);
 const [revision,refresh]=useState(0);
 useEffect(()=>{
  let active=true,sequence=0;
  async function read(){
   const id=++sequence;
   try{
    const [history,latest]=await Promise.all([session.read(),loadLessons(course)]);
    const now=Date.now(),stats=studyProgress(history.cards,now);
    let goal=10;
    try{goal=goalValue(localStorage.getItem(goalKey))??10}catch{}
    if(active&&id===sequence){
     setFailed(false);
     setData({summary:latest,history,now,goal,due:dueCount(history.schedule,now),reviewed:stats.today.cards,weak:stats.weak.length});
    }
   }catch{if(active&&id===sequence){setData(undefined);setFailed(true)}}
  }
  const stop=observeStudyWrites(read);
  window.addEventListener('focus',read);
  window.addEventListener('storage',read);
  const timer=window.setInterval(read,60000);
  void read();
  return ()=>{active=false;stop();window.clearInterval(timer);window.removeEventListener('focus',read);window.removeEventListener('storage',read)};
 },[course,summary,session,revision]);
 return {data,failed,refresh:()=>refresh(n=>n+1)};
}

function Today({navigate,level,summary}:{navigate:Navigate;level:string;summary?:Activity}){
 const {t}=useUi();
 return <aside className="learn-today">
  <h3>{t('今日学习')}</h3>
  <div className="today-goal">{t('每日目标')} <b>{summary?summary.reviewed+' / '+summary.goal:'—'}</b></div>
  <progress aria-label={t('每日目标')} value={summary?Math.min(summary.goal,summary.reviewed):0} max={summary?.goal??10}/>
  <button onClick={()=>navigate({kind:'review'})}><span>{t('到期复习')}</span><b>{summary?.due??'—'}　→</b></button>
  <button onClick={()=>navigate({kind:'review',panel:'progress'})}><span>{t('薄弱词汇')}</span><b>{summary?.weak??'—'}　→</b></button>
  <button onClick={()=>navigate({kind:'review',panel:'practice',level})}><span>{t('词汇练习')}</span><b>{level}　→</b></button>
 </aside>;
}

const perPage=6;
function CourseHome({course,summary,navigate,meta,choose}:{navigate:Navigate;meta:Manifest;choose:Choose}&Loaded){
 const {data,failed,refresh}=useActivity(course,summary);
 const {t,lang}=useUi();
 const {level,lessons}=course;
 const {checkpoints,next}=summary;
 const current=lessons[(next??1)-1];
 const started=checkpoints.get(current.number);
 const pages=Math.ceil(lessons.length/perPage);
 const [page,setPage]=useState(Math.floor((current.number-1)/perPage));
 const [find,setFind]=useState('');
 const open=(lesson:number)=>navigate({kind:'learn',level,lesson});
 const start=page*perPage;
 return <>
  <div className="learn-overview">
   <section className="course-feature">
    <div className="level-watermark" aria-hidden="true">{level}</div>
    <div className="course-label">{level}　/　{t('课程进度')}　{summary.completed} / {lessons.length}</div>
    <h2>{next?t('课程')+' '+String(next).padStart(2,'0'):t('本级课程已完成')}</h2>
    <p lang="ja">{current.words.slice(0,4).map(w=>w.form).join(' · ')}{current.words.length>4?' …':''}</p>
    <div className="course-total">
     <progress value={summary.words} max={course.total} aria-label={t('课程进度')}/>
     <span>{summary.words.toLocaleString(lang)} / {course.total.toLocaleString(lang)} {t('词条')}</span>
    </div>
    <button onClick={()=>open(current.number)}>{t(!next?'回顾课程':started?'继续学习':'开始学习')}　→</button>
   </section>
   <Today navigate={navigate} level={level} summary={data}/>
  </div>
  {data?<DailyLearning course={course} meta={meta} navigate={navigate} choose={choose} refresh={refresh}
   history={data.history} now={data.now} goal={data.goal} checkpoints={data.summary.checkpoints}/>:
   failed?<p role="alert">{t('无法读取课程或学习记录，请检查词典和浏览器存储。')} <button onClick={refresh}>{t('重试')}</button></p>:null}
  <div className="section-head lesson-heading">
   <h3>{t('课程目录')} <small>· {level}</small></h3>
   <form onSubmit={e=>{e.preventDefault();const n=Number(find);if(Number.isInteger(n)&&lessons[n-1])open(n)}}>
    <input type="number" inputMode="numeric" min={1} max={lessons.length} required value={find}
     aria-label={t('课程编号')} placeholder={'1–'+lessons.length} onChange={e=>setFind(e.target.value)}/>
    <button className="secondary">{t('跳转')}</button>
   </form>
  </div>
  <div className="lesson-grid">{lessons.slice(start,start+perPage).map(lesson=>{
   const row=checkpoints.get(lesson.number),n=lesson.words.length;
   const done=row?.best!=null;
   return <button key={lesson.number} onClick={()=>open(lesson.number)} data-lesson={lesson.number} aria-current={lesson.number===next?'step':undefined}>
    <div><b>{t('课程')} {String(lesson.number).padStart(2,'0')}</b>
     <small>{done?'✓ '+t('最佳成绩')+' '+row.best+'/'+n:row?t('学习中'):n+' '+t('词条')}</small></div>
    <span lang="ja">{lesson.words.slice(0,3).map(w=>w.form).join('　')}</span>
   </button>;
  })}</div>
  <nav className="course-pages" aria-label={t('课程目录')}>
   <button className="secondary" disabled={page===0} onClick={()=>setPage(page-1)}>{t('上一页')}</button>
   <span>{page+1} / {pages}</span>
   <button className="secondary" disabled={page+1===pages} onClick={()=>setPage(page+1)}>{t('下一页')}</button>
  </nav>
  <p className="muted">{t('每课最多十个词，按读音排列。课程记录仅保存在此浏览器。')}</p>
 </>;
}

function PathContent({meta,route,navigate,level,choose}:Props&{level:string;choose:Choose}){
 const {t}=useUi();
 const [loaded,setLoaded]=useState<Loaded>(),[failed,setFailed]=useState(false),[attempt,setAttempt]=useState(0);
 useEffect(()=>{
  const controller=new AbortController();
  setFailed(false);
  async function load(){
   const course=await loadCourse(meta,level,controller.signal);
   const summary=await loadLessons(course);
   if(!controller.signal.aborted)setLoaded({course,summary});
  }
  void load().catch(()=>{if(!controller.signal.aborted)setFailed(true)});
  return ()=>controller.abort();
 },[level,meta,attempt]);
 if(failed)return <div role="alert"><p>{t('无法读取课程或学习记录，请检查词典和浏览器存储。')}</p>
  <button onClick={()=>setAttempt(a=>a+1)}>{t('重试')}</button></div>;
 if(!loaded)return <p role="status">{t('正在加载课程…')}</p>;
 if(route.lesson!==undefined){
  const lesson=loaded.course.lessons[route.lesson-1];
  if(!lesson||route.level!==level)return <div role="alert"><p>{t('当前词典无法打开这节课。')}</p>
   <button onClick={()=>navigate({kind:'learn',level})}>{t('课程目录')}</button></div>;
  return <LessonView key={lesson.number} course={loaded.course} meta={meta} lesson={lesson}
   saved={loaded.summary.checkpoints.get(lesson.number)} navigate={navigate}/>;
 }
 return <>
  <CourseHome {...loaded} navigate={navigate} meta={meta} choose={choose}/>
  <LessonBackup meta={meta} course={loaded.course} onChange={async()=>{
   const summary=await loadLessons(loaded.course);
   setLoaded({course:loaded.course,summary});
  }}/>
 </>;
}

export default function Learn({meta,route,navigate}:Props){
 const {t}=useUi();
 const [initial]=useState(preferredLevel);
 const level=meta.offlineLevel??route.level??initial;
 function choose(level:string){
  if(!meta.offlineLevel)try{localStorage.setItem(lastLevel,level)}catch{}
  navigate({kind:'learn',level});
 }
 return <section className="learn" aria-label={t('分级学习')}>
  <div className="section-head path-header">
   <h2>{t('分级学习')}</h2>
   <div role="group" aria-label={t('JLPT 等级')}>{levels.map(l=><button key={l} aria-pressed={l===level}
    disabled={!!meta.offlineLevel&&l!==meta.offlineLevel} onClick={()=>choose(l)}>{l}</button>)}</div>
  </div>
  <PathContent choose={choose} key={level+'/'+(route.lesson??0)} level={level} meta={meta} route={route} navigate={navigate}/>
 </section>;
}

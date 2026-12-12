import {settingsChanged} from './progress-settings.ts';
import {useEffect,useState} from 'react';
import {goalKey,goalValue} from './study-progress.ts';
import type {Progress} from './study-progress.ts';
import {useUi} from './ui-language.tsx';

function initialGoal(){
 try{return goalValue(localStorage.getItem(goalKey))??10}catch{return 10}
}

export function DailyGoal({count}:{count:number}){
 const {t}=useUi();
 const [goal,setGoal]=useState(initialGoal),[editing,setEditing]=useState(false),[temporary,setTemporary]=useState(false);
 useEffect(()=>{
  const changed=(event:StorageEvent)=>{
   if(event.key===goalKey||event.key===null){setGoal(initialGoal());setTemporary(false)}
  };
  const restored=()=>{setGoal(initialGoal());setEditing(false);setTemporary(false)};
  window.addEventListener(settingsChanged,restored);
  window.addEventListener('storage',changed);
  return ()=>{window.removeEventListener('storage',changed);window.removeEventListener(settingsChanged,restored)};
 },[]);
 return <div className="daily-goal">
  <div className="goal-copy"><strong>{t('每日目标')}</strong> <span>{count} / {goal} {t('张不同卡片')}</span>
   {count>=goal&&<b>✓ {t('已达标')}</b>}</div>
  <progress aria-label={t('每日目标')} max={goal} value={Math.min(count,goal)}/>
  {editing?<form onSubmit={event=>{
   event.preventDefault();
   const value=goalValue(String(new FormData(event.currentTarget).get('goal')));
   if(!value)return;
   try{localStorage.setItem(goalKey,String(value));setTemporary(false)}catch{setTemporary(true)}
   setGoal(value);setEditing(false);
  }}>
   <input autoFocus type="number" name="goal" aria-label={t('每日复习卡片数')} min="1" max="999" required defaultValue={goal}/>
   <button>{t('保存目标')}</button><button type="button" className="secondary" onClick={()=>setEditing(false)}>{t('取消')}</button>
  </form>:<button className="secondary" onClick={()=>setEditing(true)}>{t('调整目标')}</button>}
  {temporary&&<small role="status">{t('无法保存设置，本次仍可使用。')}</small>}
 </div>;
}

export function StudyProgress({stats,onPractice}:{stats:Progress;onPractice:()=>void}){
 const {t,lang}=useUi();
 const {week,current,prior,weak}=stats;
 const max=Math.max(1,...week.map(d=>d.cards));
 const percent=(n?:number)=>n===undefined?'—':n+'%';
 const format=new Intl.DateTimeFormat(lang,{month:'numeric',day:'numeric'});
 return <section className="progress-view">
  <div className="trend">
   <div className="section-head"><h3>{t('最近七天')}</h3><span>{t('复习卡片数')} · {t('回忆率')}</span></div>
   <div className="day-chart">{week.map((d,i)=><div className="day" key={d.start}>
    <strong>{d.cards}</strong>
    <div className="bar-track"><span style={{height:100*d.cards/max+'%'}}/></div>
    <time dateTime={new Date(d.start).toISOString()}>{i===6?t('今天'):format.format(d.start)}</time>
    <small>{percent(d.repeat?Math.round(d.recalled*100/d.repeat):undefined)}</small>
   </div>)}</div>
   <div className="trend-comparison">{[current,prior].map((p,i)=><div key={i}>
    <span>{t(i?'此前七天':'最近七天')}</span><strong>{percent(p.percent)}</strong> <small>{p.recalled} / {p.repeat}</small>
   </div>)}</div>
   <p className="muted">{t('回忆率按再次复习时未选「忘记」的比例计算，首次评分不计。横线表示暂无数据。')}</p>
   <p className="muted">{t('按设备当地日期统计。同一张卡片每天只计入目标一次。')}</p>
  </div>
  <div className="weak-list">
   <div className="section-head"><h3>{t('薄弱词汇')} · {weak.length}</h3>
    {!!weak.length&&<button onClick={onPractice}>{t('专项练习')}</button>}</div>
   <p className="muted">{t('查看最近五次评分中的「忘记」和「困难」。连续两次选「记得」或「容易」后移出。')}</p>
   {!weak.length?<p>{t('暂无薄弱词汇。完成复习后可在这里查看。')}</p>:<>
    <p className="muted">{t('优先展示最需要练习的十张卡片。')}</p>
    <ol>{weak.slice(0,10).map(w=><li key={w.card.key}>
     <span lang="ja"><b>{w.card.form}</b> {w.card.form!==w.card.reading&&w.card.reading}</span>
     <small>{t('忘记')} {w.again} · {t('困难')} {w.hard}</small>
    </li>)}</ol>
   </>}
  </div>
 </section>;
}

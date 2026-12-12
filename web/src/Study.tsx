import {ProgressBackup} from './ProgressBackup.tsx';
import {DailyGoal,StudyProgress} from './StudyProgress.tsx';
import {studyProgress} from './study-progress.ts';
import {Practice} from './Practice.tsx';
import './study.css';
import {useUi} from './ui-language.tsx';
import {lazy,Suspense,memo,useEffect,useMemo,useRef,useState} from 'react';
import {Rating} from 'ts-fsrs';
import type {Grade} from 'ts-fsrs';
import {detail} from './catalog-client.ts';
import type {Entry,Manifest} from './catalog.ts';
import type {ReviewRoute} from './dictionary-route.ts';
import {studyMeaning} from './study-meaning.ts';
import {loadCards,createStudySession,dueCount,nextDueCard,preview,appendReview,bindingStatus,rebind,signature} from './review.ts';
import type {StudyCard,StudySnapshot} from './review.ts';
import {observeStudyWrites} from './study-notifications.ts';
import {createLatestRequest} from './request-queue.ts';
import {createBackupVolumes} from './study-backup.ts';
import {definitionLanguage,rememberDefinitionLanguage} from './japanese-definitions.ts';

const Examination=lazy(()=>import('./Examination.tsx'));
const grades:Record<number,string>={[Rating.Again]:'忘记',[Rating.Hard]:'困难',[Rating.Good]:'记得',[Rating.Easy]:'容易'};
const date=(n:number,lang:string)=>new Date(n).toLocaleString(lang,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
type Active={card:StudyCard;entry?:Entry;sig?:string;status:'ready'|'changed'|'unavailable'};
const CardList=memo(function CardList({cards}:{cards:StudySnapshot['cards']}){
 const {t}=useUi();
 const [expanded,setExpanded]=useState(false);
 return <details onToggle={event=>setExpanded(event.currentTarget.open)}>
  <summary>{t("已加入的卡片（显示前 100 张）")}</summary>
  {expanded&&cards.slice(0,100).map(c=><p key={c.key}>{c.form}（{c.reading}） · {c.reviews.length} {t("次复习")}</p>)}
 </details>;
});

export function StudyPanel({meta,destination,navigate}:{meta:Manifest;destination?:ReviewRoute;navigate:(route:ReviewRoute)=>void}){
 const {t,lang}=useUi();
 const [language,setLanguage]=useState(definitionLanguage);
 const [panel,setPanel]=useState<'review'|'practice'|'exam'|'progress'>(destination?.panel??'review');
 const [initialWeak,setInitialWeak]=useState(false);
 const [session]=useState(createStudySession),[snapshot,setSnapshot]=useState<StudySnapshot>({cards:[],schedule:[]});
 const [active,setActive]=useState<Active>(),[reveal,setReveal]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[now,setNow]=useState(Date.now());
 const {cards,schedule}=snapshot;
 const [downloads,setDownloads]=useState<{filename:string;url:string}[]>([]);
 const skipped=useRef(new Set<string>()),token=useRef(0),lock=useRef(false),foregroundPending=useRef(false),requests=useRef(createLatestRequest());
 async function refresh(){
  const current=await session.read();setSnapshot(current);setNow(Date.now());
  // Reconciliation preserves the object identity of unchanged validated cards.
  setActive(previous=>previous&&!current.cards.includes(previous.card)?undefined:previous);
  return current;
 }
 async function commit(expected:StudyCard,changed:StudyCard){
  const rows=await session.update(expected,changed);
  setSnapshot(rows);setNow(Date.now());
  const saved=rows.cards.find(card=>card.key===expected.key);
  if(!saved||JSON.stringify(saved)!==JSON.stringify(changed))throw new Error(t("另一页面已修改记录，请重新加载"));
  return {rows,saved};
 }
 function release(){
  lock.current=false;setBusy(false);
  if(foregroundPending.current){foregroundPending.current=false;void refresh().catch(e=>setMessage(String(e)))}
 }
 useEffect(()=>{
  const foreground=()=>{
   if(document.visibilityState==='hidden')return;
   if(lock.current)foregroundPending.current=true;
   else void refresh().catch(e=>setMessage(String(e)));
  };
  const unsubscribe=observeStudyWrites(foreground);
  void refresh().catch(e=>setMessage(String(e)));const timer=window.setInterval(()=>setNow(Date.now()),30000);
  window.addEventListener('focus',foreground);document.addEventListener('visibilitychange',foreground);
  return()=>{unsubscribe();window.clearInterval(timer);window.removeEventListener('focus',foreground);document.removeEventListener('visibilitychange',foreground);++token.current;requests.current.cancel()};
 },[]);
 useEffect(()=>()=>{for(const file of downloads)URL.revokeObjectURL(file.url)},[downloads]);
 const due=dueCount(schedule,now);
 const stats=useMemo(()=>studyProgress(cards,now),[cards,now]);
 async function next(current?:StudySnapshot){
  if(lock.current)return;lock.current=true;const id=++token.current;const signal=requests.current.start();setBusy(true);setReveal(false);setMessage('');setActive(undefined);
  try{
   const loaded=current??await refresh(),c=nextDueCard(loaded.schedule,skipped.current);
   if(!c){if(id===token.current)setMessage(t("当前复习队列已完成，稍后可刷新到期卡片。"));return}
   let e:Entry;try{e=await detail(meta,c.entryId,signal,'study')}catch(err){if(id===token.current){setActive({card:c,status:'unavailable'});setMessage(t("无法获取当前词条（可能已移除或网络错误），原卡片不变：")+String(err))}return}
   if(id!==token.current)return;
   const sig=await signature(e),status=bindingStatus(c,e,meta.snapshot,sig);
   if(id!==token.current)return;
   if(status==='unavailable'){if(id===token.current)setActive({card:c,entry:e,sig,status:'unavailable'});return}
   if(status==='changed'){if(id===token.current)setActive({card:c,entry:e,sig,status:'changed'});return}
   const bound=rebind(c,e,meta.snapshot,sig);
   const saved=bound===c?c:(await commit(c,bound)).saved;
   if(id===token.current)setActive({card:saved,entry:e,sig,status:'ready'});
  }catch(e){if(id===token.current)setMessage(String(e))}
  finally{if(id===token.current)release();else lock.current=false}
 }
 async function rate(grade:Grade){
  if(!active||active.status!=='ready'||!reveal||lock.current)return;
  lock.current=true;setBusy(true);
  try{const {rows}=await commit(active.card,appendReview(active.card,grade));lock.current=false;await next(rows)}
  catch(e){setMessage(String(e));setActive(undefined)}
  finally{release()}
 }
 async function approve(){
  if(!active?.entry||!active.sig||active.status!=='changed'||lock.current)return;
  lock.current=true;setBusy(true);
  try{const {saved}=await commit(active.card,rebind(active.card,active.entry,meta.snapshot,active.sig,true));setActive({...active,card:saved,status:'ready'});setReveal(false);setMessage(t("已确认同一学习词条，历史保留"))}
  catch(e){setMessage(String(e))}finally{release()}
 }
 async function download(){
  if(lock.current)return;lock.current=true;setBusy(true);
  try{
   const volumes=createBackupVolumes(await loadCards());
   const files=volumes.map(volume=>({filename:volume.filename,url:URL.createObjectURL(new Blob([volume.text],{type:'application/json'}))}));
   setDownloads(files);
   if(files.length===1){const a=document.createElement('a');a.href=files[0]!.url;a.download=files[0]!.filename;a.click();setMessage(t("备份已生成，可使用下方链接再次下载。"))}
   else setMessage(t("备份已分为 ")+files.length+t(" 卷。请保存下方全部文件；恢复时逐卷导入，每卷都会安全合并。"));
  }catch(e){setMessage(String(e))}finally{release()}
 }
 const current=active?.card,e=active?.entry;
 const showMeaning=reveal||active?.status==='changed';
 const meaning=useMemo(()=>showMeaning?studyMeaning(e,current,language,t):'',[showMeaning,e,current,language,t]);
 return <section className="study">
 {panel!=='exam'&&<div className="studyhead"><div><h2>{t("智能复习 · FSRS-6")}</h2><p className="muted">{t("学习记录仅保存在当前浏览器，不上传服务器。可导出备份。")}</p></div>{panel==='review'&&<button className="secondary" disabled={busy} onClick={()=>{skipped.current.clear();void next()}}>{t("开始 / 刷新复习")}</button>}</div>}
 <nav className="study-nav" aria-label={t('学习模式')}>
  {(['review','practice','exam','progress'] as const).map((value,i)=><button key={value} type="button" aria-pressed={panel===value}
   disabled={busy} onClick={()=>{
    if(value===panel)return;
    if(value==='exam'||panel==='exam'){
     navigate({kind:'review',panel:value==='review'?undefined:value,level:value==='practice'?meta.offlineLevel??'N5':undefined});
    }else{setPanel(value);setInitialWeak(false)}
   }}>{t(['到期复习','词汇练习','考试练习','学习进度'][i])}</button>)}
 </nav>
 <div hidden={panel==='practice'||panel==='exam'}><DailyGoal count={stats.today.cards}/></div>
 {panel==='exam'?<Suspense fallback={<p role="status">{t('正在准备题目…')}</p>}>
  <Examination meta={meta} onSaved={()=>void refresh().catch(e=>setMessage(String(e)))}/>
 </Suspense>:panel==='progress'?<StudyProgress stats={stats} onPractice={()=>{setInitialWeak(true);setPanel('practice')}}/>:
 panel==='practice'?<Practice weak={stats.weak} initialWeak={initialWeak} initialLevel={destination?.level} meta={meta} language={language}
  onSaved={()=>void refresh().catch(e=>setMessage(String(e)))}/>:<>
 <div className="metrics"><div><small>{t("卡片总数")}</small><strong>{cards.length}</strong></div><div><small>{t("已到期")}</small><strong>{due}</strong></div><div><small>{t("复习次数")}</small><strong>{stats.attempts}</strong></div></div>
 <div className="definition-toolbar" aria-label={t("复习释义语言")}><span>{t("释义语言")}</span><div className="language-buttons">{([['ja',t("日文优先")],['zh',t("中文")],['en',t("英文")]] as const).map(([value,label])=><button type="button" key={value} aria-pressed={language===value} onClick={()=>{setLanguage(value);rememberDefinitionLanguage(value)}}>{label}</button>)}</div></div>
 {message&&<p role="status" className="info">{t(message)}</p>}
 {active&&current&&<article className="flash"><small>JMdict #{current.entryId} {t("· 已复习")} {current.reviews.length} {t("次")}</small><h2 lang="ja">{current.form}</h2>
 {active.status==='changed'?<><p>{t("该词条的表记、读音或义项已变化，请核对后再复习。历史不会自动覆盖。")}</p><p>{current.reading} · {e?.forms.join('・')} · {e?.readings.join('・')}</p><p>{meaning}</p><button disabled={busy} onClick={()=>void approve()}>{t("确认仍为同一学习词条，保留历史")}</button></>:active.status==='unavailable'?<p>{t("原表记与读音无法安全绑定到当前词典，保留旧卡片与备份。")}</p>:reveal?<><p lang="ja">{current.reading}</p><p className="zh">{meaning}</p><div className="ratings">{preview(current,Date.now()).map(x=><button key={x.grade} disabled={busy} onClick={()=>void rate(x.grade as Grade)}>{t(grades[x.grade])}<small>{date(x.due,lang)}</small></button>)}</div></>:<button disabled={busy} onClick={()=>setReveal(true)}>{t("显示读音与释义")}</button>}
 <button className="secondary" disabled={busy} onClick={()=>{skipped.current.add(current.key);void next(snapshot)}}>{t("本轮跳过（不记分）")}</button></article>}
 <ProgressBackup meta={meta} disabled={busy} onChange={async()=>{
  await refresh();setLanguage(definitionLanguage());setActive(undefined);setMessage('');setDownloads([]);
 }}>
  <button className="secondary" disabled={busy} onClick={()=>void download()}>{t("导出学习备份")}</button>
  <span>{t('仅复习卡片')}</span>
 </ProgressBackup>
 {downloads.length>0&&<div aria-label={t("学习备份下载")}><p>{downloads.length>1?t("请保存全部分卷，恢复时逐卷导入："):t("备份下载：")}</p><ul>{downloads.map(file=><li key={file.url}><a href={file.url} download={file.filename}>{file.filename}</a></li>)}</ul></div>}
 <CardList cards={cards}/>
 </>}
 </section>
}

import {useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import type {Manifest} from './catalog.ts';
import type {Course,Checkpoint} from './learning-path.ts';
import {useUi} from './ui-language.tsx';
import {currentCourses} from './progress-catalog.ts';
import {encodeProgress,decodeProgress,readProgressFile} from './progress-format.ts';
import {applyProgress,prepareProgress,previewProgress,readLocal,selected} from './progress-restore.ts';
import type {Plan,Item} from './progress-restore.ts';
import type {StudyCard} from './review.ts';
import './progress-backup.css';

const statuses={new:'新增记录',migrate:'已验证迁移',same:'相同记录',conflict:'记录冲突',hold:'单独保留'};
const reasons={changed:'课程词序或内容不同',unverified:'无法验证原课程',ambiguous:'多个来源对应同一课'};
const labels={goal:'每日目标',level:'上次学习等级',language:'界面语言',definitions:'释义语言',theme:'显示主题',hints:'搜索建议'};
const pageSize=10;

function RecordRow({row,checked,toggle}:{row:Item;checked:boolean;toggle:()=>void}){
 const {t,lang}=useUi();
 const when=(v:number)=>new Date(v).toLocaleString(lang);
 const lesson=(r:Checkpoint)=>t('步骤')+' '+r.step+' · '+t('最佳成绩')+' '+(r.best??'—')+' · '+when(r.updated);
 const card=(r:StudyCard)=>t('复习次数')+' '+r.reviews.length+' · '+when(r.reviews.at(-1)?.at??r.createdAt);
 let title:string,old:string|undefined,next:string;
 if(row.kind==='list'){
  title=t('个人词集');old=row.old?.name;next=row.originalName?row.originalName+' → '+row.next.name:row.next.name;
 }else if(row.kind==='word'){
  title=row.next.form+' · '+row.next.reading+' · #'+row.next.entryId;
  const describe=(w:typeof row.next)=>[w.note,...w.senses.map(s=>'#'+s.number+' '+s.note)].join(' · ')||'—';
  old=row.old&&describe(row.old);next=describe(row.next);
 }else if(row.kind==='setting'){
  title=t(labels[row.name]);old=row.old;next=row.next;
 }else if(row.kind==='card'){
  title=row.next.form+' · '+row.next.reading+' · #'+row.next.entryId;
  old=row.old&&card(row.old);next=card(row.next);
 }else{
  const level=row.kind==='lesson'?row.level:row.next.level;
  title=(level??'—')+' · '+t('课程')+' '+row.next.lesson;
  if(row.kind==='lesson'&&row.source.key!==row.next.key)title+=' ← '+t('课程')+' '+row.source.lesson;
  old=row.old&&lesson(row.old);next=lesson(row.next);
 }
 return <li data-state={row.status}>
  <div className="progress-row"><b>{title}</b><strong>{t(statuses[row.status])}</strong></div>
  {row.kind==='held'&&<p>{t(reasons[row.reason])} · {row.next.key.slice(0,12)}</p>}
  <div className="progress-compare"><span>{t('本机记录')} · {old??'—'}</span><span>{t('传入记录')} · {next}</span></div>
  {row.status==='conflict'&&<>
   <details><summary>{t('比较完整记录')}</summary>
    <div className="progress-compare">{[row.old,row.next].map((value,i)=><pre key={i}>{JSON.stringify(value,null,2)}</pre>)}</div>
   </details>
   <label className="replace-record"><input type="checkbox" checked={checked} onChange={toggle}/>{t('使用传入记录替换此项')}</label>
  </>}
 </li>;
}

function Preview({plan,disabled,confirm,cancel}:{plan:Plan;disabled:boolean;confirm:(choices:Set<number>)=>void;cancel:()=>void}){
 const {t}=useUi();
 const title=useRef<HTMLHeadingElement>(null);
 const [choices,setChoices]=useState(new Set<number>());
 const [filter,setFilter]=useState(''),[page,setPage]=useState(0);
 const {items,before}=plan;
 const rows=items.map((row,i)=>({row,i})).filter(({row})=>!filter||row.status===filter);
 const pages=Math.max(1,Math.ceil(rows.length/pageSize));
 const count=selected(plan,choices).length;
 useEffect(()=>{title.current?.focus()},[]);
 return <fieldset className="progress-preview" disabled={disabled}>
  <h4 ref={title} tabIndex={-1}>{t('恢复预览')}</h4>
  <p>{t('本机记录')} · {t('课程数')} {before.lessons.length} · {t('卡片')} {before.cards.length} · {t('偏好设置')} {Object.keys(before.settings).length} · {t('单独保留')} {before.held.length}</p>
  <p>{t('传入记录')} · {t('课程数')} {items.filter(r=>r.kind==='lesson'||r.kind==='held').length} · {t('卡片')} {items.filter(r=>r.kind==='card').length} · {t('偏好设置')} {items.filter(r=>r.kind==='setting').length}</p>
  {before.notebook&&<p>{t('个人词汇')} · {t('本机记录')} {before.notebook.words.length} / {before.notebook.lists.length} {t('个人词集')} · {t('传入记录')} {items.filter(r=>r.kind==='word').length} / {items.filter(r=>r.kind==='list').length} {t('个人词集')} · {t('导入后需核对词条才能加入复习。')}</p>}
  <p>{t('未勾选的冲突保留本机记录。无法验证的课程单独保存，可再次导出。')}</p>
  <div className="progress-filters">
   {['',...Object.keys(statuses)].map(key=><button key={key} type="button" className="secondary"
    aria-pressed={filter===key} data-filter={key} onClick={()=>{setFilter(key);setPage(0)}}>
    {t(key?statuses[key as keyof typeof statuses]:'全部')} · {key?items.filter(row=>row.status===key).length:items.length}
   </button>)}
  </div>
  <ul>{rows.slice(page*pageSize,(page+1)*pageSize).map(({row,i})=><RecordRow key={i} row={row} checked={choices.has(i)}
   toggle={()=>{const copy=new Set(choices);if(!copy.delete(i))copy.add(i);setChoices(copy)}}/>)}</ul>
  {pages>1&&<div className="progress-row">
   <button className="secondary" disabled={!page} onClick={()=>setPage(page-1)}>{t('上一页')}</button>
   <span>{page+1} / {pages}</span>
   <button className="secondary" disabled={page===pages-1} onClick={()=>setPage(page+1)}>{t('下一页')}</button>
  </div>}
  <div className="progress-controls">
   <button className="secondary" data-cancel onClick={cancel}>{t('取消')}</button>
   <button data-confirm onClick={()=>confirm(choices)}>{t('确认恢复')} · {count}</button>
   <span>{t('替换')} · {choices.size}</span>
  </div>
 </fieldset>;
}

type Props={meta?:Manifest;course?:Course;disabled?:boolean;onChange:()=>void|Promise<void>;children:ReactNode};

export function ProgressBackup({meta,course,disabled,onChange,children}:Props){
 const {t}=useUi();
 const [plan,setPlan]=useState<Plan>(),[busy,setBusy]=useState(false),[status,setStatus]=useState('');
 const [error,setError]=useState('');
 useEffect(()=>{
  void prepareProgress().catch(()=>setError(t('无法读取课程或学习记录，请检查词典和浏览器存储。')));
 },[]);
 async function prepare(mode:'export'|'private'|'import'|'saved',file?:File){
  setBusy(true);setStatus('');setError('');setPlan(undefined);
  try{
   const active=meta?await currentCourses(meta,course):[];
   const incoming=file?await readProgressFile(file):undefined;
   const local=await readLocal(mode==='private'||!!incoming?.notebook);
   if(mode==='export'||mode==='private'){
    const text=await encodeProgress(local,active,mode==='private');
    const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
    const link=document.createElement('a');
    link.download=mode==='private'?'jlpt-private-progress.json':'jlpt-progress.json';link.href=url;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    setStatus(t('已导出全部学习进度。请妥善保管此文件。'));
   }else{
    const data=incoming??await decodeProgress(await encodeProgress(local,active));
    setPlan(await previewProgress(local,data,active));
   }
  }catch(e){
   setError((mode==='export'||mode==='private'?t('无法导出课程记录。'):t('未修改原记录：'))+
    t(e instanceof Error&&['不兼容的备份版本或算法','请重试应用偏好设置','关闭其他页面后重试','进度备份超过64 MiB'].includes(e.message)?e.message:'备份格式无效'));
  }finally{setBusy(false)}
 }
 async function confirm(choices:Set<number>){
  if(!plan||busy)return;
  setBusy(true);setError('');
  let committed=false;
  try{
   const result=await applyProgress(plan,choices);
   committed=true;
   await onChange();
   setStatus(result.pending?t('请重试应用偏好设置'):t('备份合并成功')+' · '+t('更改数')+' '+result.count);
  }catch(e){
   setError(committed?t('备份已合并，但列表刷新失败，请重新加载：'):
    t('未修改原记录：')+t(e instanceof Error&&e.message==='预览后记录已更改，请重新预览'?e.message:'无法保存进度，请重试。'));
  }finally{setBusy(false);setPlan(undefined)}
 }
 return <section className="progress-backup" aria-label={t('学习进度备份')}>
  <h3>{t('学习进度备份')}</h3>
  <p>{t('一个文件保存五个等级的课程、复习卡片和偏好设置。仅在本机处理。')}</p>
  <div className="backup">
   <button data-export-all disabled={busy||disabled} onClick={()=>void prepare('export')}>{t('导出全部进度')}</button>
   <label>{t('预览备份文件')}<input type="file" accept=".json,application/json" disabled={busy||disabled} onChange={e=>{
    const file=e.target.files?.[0];e.target.value='';if(file)void prepare('import',file);
   }}/></label>
  </div>
  <p>{t('普通导出不含个人词汇。含笔记的备份为可读明文，未加密，请妥善保管。')}</p>
  <button className="secondary" data-export-private disabled={busy||disabled} onClick={()=>void prepare('private')}>{t('导出进度和个人笔记（可读，未加密）')}</button>
  <div className="progress-controls">
   <button data-recheck className="secondary" disabled={busy||disabled} onClick={()=>void prepare('saved')}>{t('核对本机课程')}</button>
   {children}
  </div>
  <p>{t('也可导入旧版课程和卡片备份。确认前不会更改学习记录。')}</p>
  {busy&&<p role="status">{t('正在处理…')}</p>}
  {status&&<p role="status">{status}</p>}
  {error&&<p role="alert">{error}</p>}
  {plan&&<Preview plan={plan} disabled={busy||!!disabled} cancel={()=>setPlan(undefined)} confirm={choices=>void confirm(choices)}/>}
 </section>;
}

import {useEffect,useMemo,useRef,useState} from 'react';
import {useUi} from './ui-language.tsx';
import type {Checkpoint} from './learning-path.ts';
import {indexPreview} from './progress-restore.ts';
import type {Plan,Item} from './progress-restore.ts';
import type {StudyCard} from './review.ts';

const statuses={new:'新增记录',migrate:'已验证迁移',same:'相同记录',conflict:'记录冲突',hold:'单独保留'};
type Filter=Item['status']|'';
const filters:Filter[]=['',...Object.keys(statuses) as Item['status'][]];
const reasons={changed:'课程词序或内容不同',unverified:'无法验证原课程',ambiguous:'多个来源对应同一课'};
const labels={goal:'每日目标',level:'上次学习等级',language:'界面语言',definitions:'释义语言',theme:'显示主题',hints:'搜索建议'};
const pageSize=10;

function RecordRow({row,checked,toggle}:{row:Item;checked:boolean;toggle:()=>void}){
 const {t,lang}=useUi();
 const [expanded,setExpanded]=useState(false);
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
   <details onToggle={e=>setExpanded(e.currentTarget.open)}><summary>{t('比较完整记录')}</summary>
    {expanded&&<div className="progress-compare">{[row.old,row.next].map((value,i)=><pre key={i}>{JSON.stringify(value,null,2)}</pre>)}</div>}
   </details>
   <label className="replace-record"><input type="checkbox" checked={checked} onChange={toggle}/>{t('使用传入记录替换此项')}</label>
  </>}
 </li>;
}

export function Preview({plan,disabled,confirm,cancel}:{plan:Plan;disabled:boolean;confirm:(choices:Set<number>)=>void;cancel:()=>void}){
 const {t}=useUi();
 const title=useRef<HTMLHeadingElement>(null);
 const [choices,setChoices]=useState(new Set<number>());
 const [filter,setFilter]=useState<Filter>(''),[page,setPage]=useState(0);
 const {items,before}=plan;
 const {positions,counts,defaultCount}=useMemo(()=>indexPreview(items),[items]);
 const matches=filter?positions[filter]:undefined;
 const length=matches?.length??items.length;
 const pages=Math.max(1,Math.ceil(length/pageSize));
 const start=page*pageSize;
 const rows=Array.from({length:Math.min(pageSize,length-start)},(_,i)=>matches?.[start+i]??start+i);
 const count=defaultCount+choices.size;
 useEffect(()=>{title.current?.focus()},[]);
 return <fieldset className="progress-preview" disabled={disabled}>
  <h4 ref={title} tabIndex={-1}>{t('恢复预览')}</h4>
  <p>{t('本机记录')} · {t('课程数')} {before.lessons.length} · {t('卡片')} {before.cards.length} · {t('偏好设置')} {Object.keys(before.settings).length} · {t('单独保留')} {before.held.length}</p>
  <p>{t('传入记录')} · {t('课程数')} {counts.lesson+counts.held} · {t('卡片')} {counts.card} · {t('偏好设置')} {counts.setting}</p>
  {before.notebook&&<p>{t('个人词汇')} · {t('本机记录')} {before.notebook.words.length} / {before.notebook.lists.length} {t('个人词集')} · {t('传入记录')} {counts.word} / {counts.list} {t('个人词集')} · {t('导入后需核对词条才能加入复习。')}</p>}
  <p>{t('未勾选的冲突保留本机记录。无法验证的课程单独保存，可再次导出。')}</p>
  <div className="progress-filters">
   {filters.map(key=><button key={key} type="button" className="secondary"
    aria-pressed={filter===key} data-filter={key} onClick={()=>{setFilter(key);setPage(0)}}>
    {t(key?statuses[key]:'全部')} · {key?positions[key].length:items.length}
   </button>)}
  </div>
  <ul>{rows.map(i=><RecordRow key={i} row={items[i]} checked={choices.has(i)}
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

import {memo,useMemo,useState} from 'react';
import type {StudySnapshot} from './review.ts';
import {norm} from './catalog.ts';
import {useUi} from './ui-language.tsx';

export const pageSize=20;
export function Pager({page,count,change}:{page:number;count:number;change:(value:number)=>void}){
 const {t}=useUi();
 const pages=Math.max(1,Math.ceil(count/pageSize));
 return pages===1?null:<div className="book-actions book-pages">
  <button className="secondary" type="button" disabled={!page} onClick={()=>change(page-1)}>{t('上一页')}</button>
  <span>{page+1} / {pages}</span>
  <button className="secondary" type="button" disabled={page>=pages-1} onClick={()=>change(page+1)}>{t('下一页')}</button>
 </div>;
}
export const CardList=memo(function CardList({cards}:{cards:StudySnapshot['cards']}){
 const {t}=useUi();
 const [expanded,setExpanded]=useState(false),[query,setQuery]=useState(''),[index,setIndex]=useState(0);
 const found=useMemo(()=>{
  const q=norm(query).toLowerCase();
  return !expanded||!q?cards:cards.filter(c=>norm(c.form+' '+c.reading).toLowerCase().includes(q));
 },[expanded,query,cards]);
 const page=Math.min(index,Math.max(0,Math.ceil(found.length/pageSize)-1));
 return <details data-review-library onToggle={event=>setExpanded(event.currentTarget.open)}>
  <summary>{t('已加入的卡片')} · {cards.length}</summary>
  {expanded&&<>
   <input type="search" placeholder={t('搜索复习卡片')} aria-label={t('搜索复习卡片')} autoComplete="off" value={query} onChange={e=>{setQuery(e.target.value);setIndex(0)}}/>
   <p>{found.length} {t('卡片')}</p>
   {found.slice(page*pageSize,(page+1)*pageSize).map(c=><p data-saved-card key={c.key}>{c.form}（{c.reading}） · {c.reviews.length} {t('次复习')}</p>)}
   <Pager page={page} count={found.length} change={setIndex}/>
  </>}
 </details>;
});

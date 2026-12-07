import {useEffect,useRef,useState} from 'react';
import {Rating} from 'ts-fsrs';
import type {Grade} from 'ts-fsrs';
import {detail} from './catalog-client.ts';
import type {Entry,Manifest} from './catalog.ts';
import {makeCard,saveNew,loadCards,dueCards,preview,appendReview,bindingStatus,rebind,signature,updateCard,backup,importCards} from './review.ts';
import type {StudyCard} from './review.ts';

const grades:Record<number,string>={[Rating.Again]:'忘记',[Rating.Hard]:'困难',[Rating.Good]:'记得',[Rating.Easy]:'容易'};
const date=(n:number)=>new Date(n).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
export function AddCard({meta,entry,initialPair}:{meta:Manifest;entry:Entry;initialPair?:{form:string;reading:string}}){
 const pairs=entry.pairs??[],[selected,setSelected]=useState(Math.max(0,pairs.findIndex(p=>initialPair?p.form===initialPair.form&&p.reading===initialPair.reading:p.form!==p.reading))),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 async function add(){
  setBusy(true);setMessage('');
  try{const p=pairs[selected];if(!p)throw new Error('没有可验证的表记读音');const c=await makeCard(entry,p,meta.snapshot);setMessage(await saveNew(c)?'已加入复习':'此卡片已存在，历史已保留')}
  catch(e){setMessage(String(e))}finally{setBusy(false)}
 }
 return <div className="addcard"><label>复习卡片表记<select value={selected} onChange={e=>setSelected(Number(e.target.value))}>{pairs.map((p,i)=><option key={i} value={i}>{p.form}（{p.reading}）</option>)}</select></label><button type="button" disabled={busy||!pairs.length} onClick={()=>void add()}>加入复习</button><span className="muted" role="status">{message}</span></div>;
}
type Active={card:StudyCard;entry?:Entry;sig?:string;status:'ready'|'changed'|'unavailable'};
export function StudyPanel({meta}:{meta:Manifest}){
 const [cards,setCards]=useState<StudyCard[]>([]),[active,setActive]=useState<Active>(),[reveal,setReveal]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[now,setNow]=useState(Date.now());
 const skipped=useRef(new Set<string>()),token=useRef(0),lock=useRef(false);
 async function refresh(){const rows=await loadCards();setCards(rows);setNow(Date.now());return rows}
 useEffect(()=>{void refresh().catch(e=>setMessage(String(e)));const timer=window.setInterval(()=>setNow(Date.now()),30000);return()=>{window.clearInterval(timer);++token.current}},[]);
 const queue=dueCards(cards,now);
 async function next(rows?:StudyCard[]){
  if(lock.current)return;lock.current=true;const id=++token.current;setBusy(true);setReveal(false);setMessage('');setActive(undefined);
  try{
   const list=rows??await refresh(),c=dueCards(list).find(x=>!skipped.current.has(x.key));
   if(!c){if(id===token.current)setMessage('当前复习队列已完成，稍后可刷新到期卡片。');return}
   let e:Entry;try{e=await detail(meta,c.entryId)}catch(err){if(id===token.current){setActive({card:c,status:'unavailable'});setMessage('无法获取当前词条（可能已移除或网络错误），原卡片不变：'+String(err))}return}
   const sig=await signature(e),status=bindingStatus(c,e,meta.snapshot,sig);
   if(status==='unavailable'){if(id===token.current)setActive({card:c,entry:e,sig,status:'unavailable'});return}
   if(status==='changed'){if(id===token.current)setActive({card:c,entry:e,sig,status:'changed'});return}
   const bound=rebind(c,e,meta.snapshot,sig);
   if(bound!==c){await updateCard(c,bound);await refresh()}
   if(id===token.current)setActive({card:bound,entry:e,sig,status:'ready'});
  }catch(e){if(id===token.current)setMessage(String(e))}
  finally{lock.current=false;if(id===token.current)setBusy(false)}
 }
 async function rate(grade:Grade){
  if(!active||active.status!=='ready'||!reveal||lock.current)return;
  lock.current=true;setBusy(true);
  try{await updateCard(active.card,appendReview(active.card,grade));const rows=await refresh();lock.current=false;await next(rows)}
  catch(e){setMessage(String(e));setActive(undefined)}
  finally{lock.current=false;setBusy(false)}
 }
 async function approve(){
  if(!active?.entry||!active.sig||active.status!=='changed'||lock.current)return;
  lock.current=true;setBusy(true);
  try{const c=await updateCard(active.card,rebind(active.card,active.entry,meta.snapshot,active.sig,true));await refresh();setActive({...active,card:c,status:'ready'});setReveal(false);setMessage('已确认同一学习词条，历史保留')}
  catch(e){setMessage(String(e))}finally{lock.current=false;setBusy(false)}
 }
 async function download(){
  try{const data=backup(await loadCards()),url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='jlpt-study-backup.json';a.click();window.setTimeout(()=>URL.revokeObjectURL(url),5000)}
  catch(e){setMessage(String(e))}
 }
 async function restore(file?:File){
  if(!file)return;setBusy(true);
  try{if(file.size>25*1024*1024)throw new Error('备份超过25 MB');const n=await importCards(JSON.parse(await file.text()));await refresh();setActive(undefined);setMessage('备份合并成功，共 '+n+' 张卡片')}
  catch(e){setMessage('未修改原记录：'+String(e))}finally{setBusy(false)}
 }
 const current=active?.card,e=active?.entry;
 const meanings=e?.translations?.flatMap(t=>t.glosses.map(g=>g.text))??[];
 return <section className="study">
 <div className="studyhead"><div><h2>智能复习 · FSRS-6</h2><p className="muted">学习记录仅保存在当前浏览器，不上传服务器。可导出备份。</p></div><button className="secondary" disabled={busy} onClick={()=>{skipped.current.clear();void next()}}>开始 / 刷新复习</button></div>
 <div className="metrics"><div><small>卡片总数</small><strong>{cards.length}</strong></div><div><small>已到期</small><strong>{queue.length}</strong></div><div><small>复习次数</small><strong>{cards.reduce((n,c)=>n+c.reviews.length,0)}</strong></div></div>
 {message&&<p role="status" className="info">{message}</p>}
 {active&&current&&<article className="flash"><small>JMdict #{current.entryId} · 已复习 {current.reviews.length} 次</small><h2 lang="ja">{current.form}</h2>
 {active.status==='changed'?<><p>该词条的表记、读音或义项已变化，请核对后再复习。历史不会自动覆盖。</p><p>{current.reading} · {e?.forms.join('・')} · {e?.readings.join('・')}</p><p>{meanings.join('；')||e?.senses.flatMap(s=>s.glosses.map(g=>g.text)).join('；')}</p><button disabled={busy} onClick={()=>void approve()}>确认仍为同一学习词条，保留历史</button></>:active.status==='unavailable'?<p>原表记与读音无法安全绑定到当前词典，保留旧卡片与备份。</p>:reveal?<><p lang="ja">{current.reading}</p><p className="zh">{meanings.join('；')||e?.senses.flatMap(s=>s.glosses.map(g=>g.text)).join('；')}</p><div className="ratings">{preview(current,Date.now()).map(x=><button key={x.grade} disabled={busy} onClick={()=>void rate(x.grade as Grade)}>{grades[x.grade]}<small>{date(x.due)}</small></button>)}</div></>:<button disabled={busy} onClick={()=>setReveal(true)}>显示读音与释义</button>}
 <button className="secondary" disabled={busy} onClick={()=>{skipped.current.add(current.key);void next()}}>本轮跳过（不记分）</button></article>}
 <div className="backup"><button className="secondary" disabled={busy} onClick={()=>void download()}>导出学习备份</button><label>导入并安全合并<input type="file" accept=".json,application/json" disabled={busy} onChange={ev=>{void restore(ev.target.files?.[0]);ev.target.value=''}}/></label></div>
 <details><summary>已加入的卡片（显示前 100 张）</summary>{cards.slice(0,100).map(c=><p key={c.key}>{c.form}（{c.reading}） · {c.reviews.length} 次复习</p>)}</details>
 </section>
}

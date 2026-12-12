import {useEffect,useMemo,useRef,useState} from 'react';
import {norm} from './catalog.ts';
import type {Entry,Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {cardKey,loadCards,saveNew} from './review.ts';
import type {StudyCard} from './review.ts';
import {readBook,saveBook} from './notebook-store.ts';
import {availability,identity,newId,notebookCard,sameMeanings,searchable,sourceFor,suggestedBindings,verifiedWord,withoutList,wordKey} from './notebook.ts';
import type {Availability,Book,Word} from './notebook.ts';
import type {Capture} from './NotebookAccess.tsx';
import {cachedWord,notebookScope} from './notebook-source.ts';
import {NotebookEditor,collectionName} from './NotebookEditor.tsx';
import type {Draft} from './NotebookEditor.tsx';
import {Pager,pageSize} from './ReviewCardList.tsx';
import {ProgressBackup} from './ProgressBackup.tsx';
import './notebook.css';

const labels={ready:'当前词典可用',check:'待核对',outside:'不在当前离线等级',missing:'当前完整词典中不存在',changed:'表记、读音或词义已变更',unavailable:'当前无法核对'};
const privateField={autoComplete:'off',spellCheck:false,autoCorrect:'off',autoCapitalize:'off'} as const;
type Props={meta?:Manifest;current?:Entry;capture?:Capture;close:()=>void};

async function prepare(source:Capture,meta:Manifest,previous?:Word):Promise<Draft>{
 const binding=await sourceFor(source.entry,source.pair,meta.snapshot);
 const choices=previous?suggestedBindings(previous,binding):[];
 if(previous&&(choices.includes(0)||!sameMeanings(previous,binding))){
  return {word:previous,candidate:binding,issue:labels.changed};
 }
 const word=verifiedWord(binding,previous,choices);
 return {word,source:binding,selected:source.sense};
}

export default function Notebook({meta:pageMeta,current,capture,close}:Props){
 const [meta,setMeta]=useState<Manifest>();
 const {t}=useUi();
 const box=useRef<HTMLDialogElement>(null),[book,setBook]=useState<Book>(),[draft,setDraft]=useState<Draft>();
 const [backupOpen,toggleBackup]=useState(false);
 const [cards,setCards]=useState<StudyCard[]>([]),[busy,setBusy]=useState(true),[message,setMessage]=useState('');
 const [checked,setChecked]=useState<Record<string,Availability>>({});
 const [error,setError]=useState(''),[confirm,setConfirm]=useState('');
 const [name,setName]=useState(''),[renaming,rename]=useState(''),[query,search]=useState('');
 const [level,setLevel]=useState(''),[list,setList]=useState(''),[review,setReview]=useState(''),[status,setStatus]=useState('');
 const [index,setIndex]=useState(0);
 function failed(){setError('无法保存或读取。请检查存储空间并重新打开个人词汇。')}
 async function refresh(){
  const [saved,all]=await Promise.all([readBook(),loadCards()]);
  setBook(saved);setCards(all);setChecked({});setConfirm('');setIndex(0);
 }
 useEffect(()=>{
  const dialog=box.current!;dialog.showModal();
  let live=true;
  void (async()=>{
   const [saved,all,scope]=await Promise.all([readBook(),loadCards(),notebookScope(pageMeta)]);
   const selected=capture&&pageMeta?await prepare(capture,pageMeta,saved.words.find(w=>wordKey(w)===identity(capture.entry.id,capture.pair))):undefined;
   if(live){setMeta(scope);setBook(saved);setCards(all);setDraft(selected)}
  })().catch(()=>{if(live)failed()}).finally(()=>{if(live)setBusy(false)});
  return ()=>{live=false;dialog.close()};
 },[capture,pageMeta]);
 useEffect(()=>{
  let active=true,version=0;
  const changed=()=>{
   const tick=++version;
   setMeta(undefined);
   void notebookScope(pageMeta).then(scope=>{if(active&&version===tick)setMeta(scope)});
  };
  window.addEventListener('online',changed);window.addEventListener('offline',changed);window.addEventListener('focus',changed);
  return ()=>{
   active=false;
   window.removeEventListener('online',changed);window.removeEventListener('offline',changed);window.removeEventListener('focus',changed);
  };
 },[pageMeta]);
 useEffect(()=>{if(box.current)box.current.scrollTop=0},[draft,index]);
 const cardKeys=useMemo(()=>new Set(cards.map(c=>c.key)),[cards]);
 const words=useMemo(()=>book?.words.map(word=>({
  word,text:searchable(word),scheduled:cardKeys.has(cardKey(word.entryId,word.form,word.reading))
 }))??[],[book,cardKeys]);
 const matches=useMemo(()=>{
  const q=norm(query).toLowerCase();
  return words.filter(({word,text,scheduled})=>(!q||text.includes(q))&&(!list||word.lists.includes(list))&&
   (!level||word.levels.includes(level))&&(!review||scheduled===(review==='yes'))&&
   (!status||status===(checked[word.id]??availability(word,meta))));
 },[query,list,level,review,status,words,checked,meta]);
 const page=Math.min(index,Math.max(0,Math.ceil(matches.length/pageSize)-1));
 async function commit(next:Book){
  if(!book||busy)return;
  setBusy(true);setError('');
  try{
   await saveBook(book,next);await refresh();setDraft(undefined);setName('');rename('');
   if(!next.lists.some(l=>l.id===list))setList('');
   setMessage('已保存在此浏览器。');
  }catch(e){if(e instanceof Error&&e.message==='stale')setError('其他页面已修改收藏，请重新打开后再试。');else failed()}
  finally{setBusy(false)}
 }
 async function edit(word:Word){
  setBusy(true);setMessage('');setError('');setConfirm('');
  try{
   if(!meta){setDraft({word,issue:labels.unavailable});return}
   const entry=current?.id===word.entryId?current:await cachedWord(meta,word);
   if(typeof entry==='string'){
    const observed=entry==='unavailable'&&availability(word,meta)!=='check'?availability(word,meta):entry;
    setChecked(old=>({...old,[word.id]:observed}));
    setDraft({word,issue:observed==='ready'?'如需新增义项笔记，请打开原词条。':labels[observed]});
   }else if(!entry.pairs?.some(p=>p.form===word.form&&p.reading===word.reading)){
    setChecked(old=>({...old,[word.id]:'changed'}));setDraft({word,issue:labels.changed});
   }else{
    const next=await prepare({entry,pair:word},meta,word);
    if(next.candidate)setChecked(old=>({...old,[word.id]:'changed'}));
    setDraft(next);
   }
  }catch{setError('无法核对词条。')}
  finally{setBusy(false)}
 }
 async function schedule(word:Word){
  setBusy(true);setMessage('');setError('');
  try{
   const scope=await notebookScope(pageMeta);
   if(!scope){setMeta(undefined);setError('当前无法核对');return}
   const added=await saveNew(notebookCard(word,scope));
   if(added)window.dispatchEvent(new Event('jlpt-local-review-refresh'));
   setCards(await loadCards());
   setMessage(added?'已加入复习':'此卡片已存在，历史已保留');
  }catch{failed()}finally{setBusy(false)}
 }
 function remove(id:string,action:()=>void,isList=false){
  return confirm===id?<div className="book-actions book-confirm">
   <span>{t(isList?'只移除词集，保留收藏和笔记。':'将删除此收藏及其笔记，复习历史不变。')}</span>
   <button data-remove-confirm onClick={action}>{t('确认移除')}</button><button className="secondary" onClick={()=>setConfirm('')}>{t('取消')}</button>
  </div>:<button className="secondary" data-remove={isList?'list':'word'} onClick={()=>setConfirm(id)}>{t(isList?'删除词集':'移除收藏')}</button>;
 }
 function leave(){if(capture)close();else{setDraft(undefined);setError('')}}
 function filter(set:(v:string)=>void,value:string){set(value);setIndex(0);setConfirm('')}
 return <dialog ref={box} className="notebook" aria-labelledby="book-title" onCancel={event=>{event.preventDefault();if(!busy)close()}}>
  <div className="book-head"><h2 id="book-title">{t('个人词汇')}</h2>
   <button className="secondary" onClick={close} disabled={busy}>{t('关闭')}</button>
  </div>
  {message&&<p role="status" className="info">{t(message)}</p>}
  {error&&<p role="alert">{t(error)}</p>}
  {busy&&<p role="status">{t('正在处理…')}</p>}
  {book&&<fieldset className="book-main" disabled={busy}>
   {draft?<NotebookEditor draft={draft} current={meta?current??capture?.entry:undefined} snapshot={meta?.snapshot??''} book={book} cancel={leave} commit={next=>void commit(next)}/>:<>
    <p className="muted">{t('仅保存在此浏览器。收藏不会自动加入复习。')}</p>
    <input className="book-query" type="search" {...privateField} aria-label={t('搜索表记、读音或笔记')} placeholder={t('搜索表记、读音或笔记')} value={query} onChange={e=>filter(search,e.target.value)}/>
    <div className="book-filters">
     <label>{t('等级')}<select data-level-filter value={level} onChange={e=>filter(setLevel,e.target.value)}>
      <option value="">{t('全部')}</option>{['N5','N4','N3','N2','N1'].map(l=><option key={l}>{l}</option>)}
     </select></label>
     <label>{t('个人词集')}<select data-list-filter value={list} onChange={e=>filter(setList,e.target.value)}>
      <option value="">{t('全部')}</option>{book.lists.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}
     </select></label>
     <label>{t('可用状态')}<select data-available-filter value={status} onChange={e=>filter(setStatus,e.target.value)}>
      <option value="">{t('全部')}</option>{Object.entries(labels).map(([key,title])=><option key={key} value={key}>{t(title)}</option>)}
     </select></label>
     <label>{t('复习状态')}<select data-card-filter value={review} onChange={e=>filter(setReview,e.target.value)}>
      <option value="">{t('全部')}</option><option value="yes">{t('已加入复习')}</option><option value="no">{t('未加入复习')}</option>
     </select></label>
    </div>
    <details data-manage-lists><summary>{t('管理词集')} · {book.lists.length}</summary>
     <div className="book-actions">
      <input {...privateField} aria-label={t('词集名称')} maxLength={80} value={name} placeholder={t('词集名称')} onChange={e=>setName(e.target.value)}/>
      <button onClick={()=>{
       const title=collectionName(book,name,renaming);
       if(!title){setError('名称为空或已存在。');return}
       void commit({...book,lists:renaming?book.lists.map(l=>l.id===renaming?{...l,name:title}:l):[...book.lists,{id:newId(),name:title}]});
      }}>{t(renaming?'保存名称':'创建词集')}</button>
      {renaming&&<button className="secondary" onClick={()=>{setName('');rename('')}}>{t('取消')}</button>}
     </div>
     {book.lists.map(l=><div className="book-actions" key={l.id}><b>{l.name}</b>
      <button className="secondary" onClick={()=>{rename(l.id);setName(l.name)}}>{t('重命名')}</button>
      {remove(l.id,()=>void commit(withoutList(book,l.id)),true)}
     </div>)}
    </details>
    <details data-book-backup onToggle={e=>toggleBackup(e.currentTarget.open)}><summary>{t('学习进度备份')}</summary>
     {backupOpen&&<ProgressBackup meta={meta} onChange={async()=>{await refresh();window.dispatchEvent(new Event('jlpt-local-review-refresh'))}}>{null}</ProgressBackup>}
    </details>
    <div className="book-actions book-stats"><strong data-word-count>{matches.length} / {book.words.length}</strong>
     <button className="secondary" onClick={()=>{search('');setLevel('');setStatus('');setReview('');setList('');setIndex(0)}}>{t('清除筛选')}</button></div>
    {!words.length&&<p>{t('在词条或语境查询中选择“收藏词汇”。')}</p>}
    {words.some(({word})=>availability(word,meta)!=='ready')&&<p>{t('请切换到对应的离线词典，或打开原词条后编辑并保存。无法核对时保留笔记。')}</p>}
    {matches.slice(page*pageSize,(page+1)*pageSize).map(({word,scheduled})=>{
     const state=checked[word.id]??availability(word,meta);
     return <article className="book-row" key={word.id} data-availability={state}>
      <div className="book-identity"><h3 lang="ja">{word.form} <small>{word.reading}</small></h3><span>{word.levels.join(' / ')} · {t(labels[state])}</span></div>
      {word.note&&<p className="personal-note">{word.note}</p>}
      {word.senses.map(a=><p className="personal-note" key={a.id}><b>#{a.number}</b> {a.note}</p>)}
      {!!word.lists.length&&<p className="muted">{book.lists.filter(l=>word.lists.includes(l.id)).map(l=>l.name).join(' · ')}</p>}
      <div className="book-actions">
       <button data-edit-word onClick={()=>void edit(word)}>{t(state==='ready'?'编辑收藏':'核对与编辑')}</button>
       {scheduled?<small>{t('已加入复习')}</small>:<button data-notebook-review className="secondary" disabled={state!=='ready'} onClick={()=>void schedule(word)}>{t('加入复习')}</button>}
       {remove(word.id,()=>void commit({...book,words:book.words.filter(w=>w.id!==word.id)}))}
      </div>
     </article>;
    })}
    <Pager page={page} count={matches.length} change={setIndex}/>
   </>}
  </fieldset>}
 </dialog>;
}

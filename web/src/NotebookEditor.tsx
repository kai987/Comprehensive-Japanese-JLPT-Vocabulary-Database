import {useState} from 'react';
import {norm} from './catalog.ts';
import type {Entry} from './catalog.ts';
import {maxNote,newId,sourceFor,suggestedBindings,verifiedWord,wordKey} from './notebook.ts';
import type {Word,Book,Source,Target} from './notebook.ts';
import {useUi} from './ui-language.tsx';

export function collectionName(book:Book,value:string,except?:string){
 const name=value.trim();
 return name&&name.length<=80&&!book.lists.some(l=>l.id!==except&&norm(l.name).toLowerCase()===norm(name).toLowerCase())?name:'';
}

export type Draft={word:Word;source?:Source;selected?:number;candidate?:Source;issue?:string};
type Props={book:Book;draft:Draft;current?:Entry;snapshot:string;cancel:()=>void;commit:(next:Book)=>void};
const caption=(s:Target)=>'#'+s.number+'  '+s.label;

export function NotebookEditor({book,draft,current,snapshot,cancel,commit}:Props){
 const {t}=useUi();
 const [word,setWord]=useState(draft.word),[source,setSource]=useState(draft.source);
 const [lists,setLists]=useState(book.lists),[name,setName]=useState(''),[warning,setWarning]=useState('');
 const [candidate,setCandidate]=useState(draft.candidate);
 const [choices,setChoices]=useState(()=>candidate?suggestedBindings(word,candidate):[]);
 const [pair,setPair]=useState(0);
 const [number,select]=useState(draft.selected??word.senses[0]?.number??0);
 const [confirm,setConfirm]=useState(false);
 const annotation=word.senses.find(a=>a.number===number);
 const targets=source?.targets??word.senses.map(a=>({number:a.number,label:'',fingerprint:a.fingerprint}));
 const original=book.words.find(w=>w.id===word.id);
 function save(){
  if(name.trim()){setWarning('请先创建词集或清空名称。');return}
  if(book.words.some(w=>w.id!==word.id&&wordKey(w)===wordKey(word))){setWarning('该表记与读音已有收藏。');return}
  commit({lists,words:original?book.words.map(w=>w.id===word.id?word:w):[word,...book.words]});
 }
 function membership(id:string,checked:boolean){
  setWord({...word,lists:checked?[...word.lists,id]:word.lists.filter(k=>k!==id)});
 }
 function create(){
  const title=collectionName({words:[],lists},name);
  if(!title){setWarning('名称为空或已存在。');return}
  const id=newId();
  setLists([...lists,{id,name:title}]);membership(id,true);setWarning('');setName('');
 }
 function note(text:string){
  const target=targets.find(s=>s.number===number);
  if(!target)return;
  const row=annotation??{id:newId(),number,fingerprint:target.fingerprint};
  setWord({...word,senses:[...word.senses.filter(a=>a.number!==number),{...row,note:text}].sort((a,b)=>a.number-b.number)});
 }
 async function compare(){
  const p=current?.pairs?.[pair];
  if(!current||!p)return;
  try{
   const next=await sourceFor(current,p,snapshot);
   setChoices(suggestedBindings(word,next));setCandidate(next);setConfirm(false);setWarning('');
  }catch{setWarning('无法核对词条。')}
 }
 function apply(){
  if(!candidate||!confirm)return;
  try{
   const linked=verifiedWord(candidate,word,choices,true);
   setSource(candidate);setCandidate(undefined);setWord(linked);select(linked.senses[0]?.number??0);
   setWarning('');setConfirm(false);
  }catch{setWarning('请为每条笔记选择不同的有效义项。')}
 }
 return <div className="book-editor">
  <div className="book-identity"><h3 lang="ja">{word.form} <small>{word.reading}</small></h3><span>JMdict #{word.entryId} · {word.levels.join(' / ')}</span></div>
  {draft.issue&&!source&&<p role="status">{t(draft.issue)}</p>}
  {candidate?<section className="book-binding">
   <h4>{t('核对词义')} · {candidate.form}（{candidate.reading}） #{candidate.entryId}</h4>
   <p>{t('仅在确认新词义后重新关联，也可以保留原记录。')}</p>
   <details><summary>{t('查看当前义项')}</summary><ul>{candidate.targets.map(s=><li key={s.number}>{caption(s)}</li>)}</ul></details>
   {word.senses.map((a,i)=><label key={a.id}>#{a.number} · {a.note}
    <select value={choices[i]} onChange={e=>{setChoices(choices.map((v,j)=>j===i?Number(e.target.value):v));setConfirm(false)}}>
     <option value={0}>{t('选择义项')}</option>
     {candidate.targets.map(s=><option key={s.number} value={s.number}>{caption(s)}</option>)}
    </select></label>)}
   <label className="book-check"><input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/>{t('我已核对词条、表记、读音和义项。')}</label>
   <div className="book-actions">
    <button disabled={!confirm||choices.includes(0)} onClick={apply}>{t('采用新关联')}</button>
    <button className="secondary" onClick={()=>{setCandidate(undefined);setConfirm(false)}}>{t('保留原关联')}</button>
   </div>
  </section>:<>
   <label>{t('词汇笔记')}<textarea data-word-note maxLength={maxNote} rows={3} spellCheck={false} autoComplete="off" autoCorrect="off" autoCapitalize="off" value={word.note} onChange={e=>setWord({...word,note:e.target.value})}/></label>
   {!!targets.length&&<div className="book-senses">
    <label>{t('义项笔记')} · {word.senses.length}
     <select data-sense-choice value={number} onChange={e=>select(Number(e.target.value))}>
      <option value={0}>{t('选择义项')}</option>
      {targets.map(s=><option key={s.number} value={s.number}>{word.senses.some(a=>a.number===s.number)?'● ':''}{caption(s)}</option>)}
     </select>
    </label>
    {!!number&&<label>{t('义项笔记')} #{number}<textarea data-sense-note rows={3} spellCheck={false} autoComplete="off" autoCorrect="off" autoCapitalize="off" maxLength={maxNote} value={annotation?.note??''} onChange={e=>note(e.target.value)}/></label>}
   </div>}
   <fieldset><legend>{t('个人词集')}</legend>
    {lists.map(l=><label key={l.id} className="book-check"><input type="checkbox" checked={word.lists.includes(l.id)} onChange={e=>membership(l.id,e.target.checked)}/>{l.name}</label>)}
    <div className="book-actions"><input data-new-list spellCheck={false} aria-label={t('新词集名称')} maxLength={80} autoComplete="off" autoCorrect="off" autoCapitalize="off" placeholder={t('新词集名称')} value={name} onChange={e=>setName(e.target.value)}/>
     <button className="secondary" disabled={!name.trim()} onClick={create}>{t('创建并加入')}</button></div>
   </fieldset>
   {original&&current?.pairs?.length&&!source?<details>
    <summary>{t('与打开的词条重新关联')}</summary>
    <select aria-label={t('复习卡片表记')} value={pair} onChange={e=>setPair(Number(e.target.value))}>
     {current.pairs.map((p,i)=><option key={i} value={i}>{p.form}（{p.reading}） #{current.id}</option>)}
    </select>
    <button className="secondary" onClick={()=>void compare()}>{t('核对词义')}</button>
   </details>:null}
  </>}
  {warning&&<p role="alert">{t(warning)}</p>}
  <div className="book-actions book-save">
   <button data-save-word disabled={!!candidate} onClick={save}>{t('保存收藏')}</button>
   <button className="secondary" onClick={cancel}>{t('取消')}</button>
  </div>
 </div>;
}

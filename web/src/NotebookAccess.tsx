import {createContext,lazy,Suspense,useCallback,useContext,useEffect,useMemo,useState} from 'react';
import type {ReactNode} from 'react';
import type {Entry,Manifest} from './catalog.ts';
import type {Pair} from './review.ts';
import {useUi} from './ui-language.tsx';

const Notebook=lazy(()=>import('./Notebook.tsx'));
export type Capture={entry:Entry;pair:Pair;sense?:number};
const key=(c:Capture)=>JSON.stringify([c.entry.id,c.pair.form,c.pair.reading]);
const Access=createContext<{keys:Set<string>;open:(capture?:Capture)=>void}>({keys:new Set(),open:()=>{}});
export function NotebookAccess({children,meta,current}:{children:ReactNode;meta?:Manifest;current?:Entry}){
 const [opened,setOpened]=useState<Capture|true>(),[keys,setKeys]=useState(new Set<string>());
 const open=useCallback((capture?:Capture)=>setOpened(capture??true),[]);
 const value=useMemo(()=>({keys,open}),[keys,open]);
 const close=useCallback(()=>setOpened(undefined),[]);
 useEffect(()=>{
  if(!meta||meta.mode!=='public')return;
  let active=true,ticket=0;
  async function update(){
   const id=++ticket;
   try{
    // Looking up a word alone must not create or upgrade the study DB.
    if(!opened&&(!indexedDB.databases||!(await indexedDB.databases()).some(d=>d.name==='comprehensive-japanese-jlpt-study-v1'&&d.version===2)))return;
    const {readBook}=await import('./notebook-store.ts');
    const book=await readBook();
    if(active&&ticket===id)setKeys(new Set(book.words.map(w=>JSON.stringify([w.entryId,w.form,w.reading]))));
   }catch{/* Opening the notebook reports storage failures. */}
  }
  void update();
  window.addEventListener('jlpt-notebook-changed',update);
  window.addEventListener('focus',update);
  return ()=>{active=false;window.removeEventListener('jlpt-notebook-changed',update);window.removeEventListener('focus',update)};
 },[meta,opened]);
 return <Access.Provider value={value}>
  {children}
  {opened&&<Suspense fallback={null}><Notebook meta={meta} capture={opened===true?undefined:opened} current={current} close={close}/></Suspense>}
 </Access.Provider>;
}
export function NotebookButton({capture}:{capture?:Capture}){
 const {t}=useUi(),{open,keys}=useContext(Access);
 const saved=capture&&keys.has(key(capture));
 return <button type="button" className="notebook-button secondary" data-bookmark={capture?(saved?'saved':'new'):'browse'}
  onClick={()=>open(capture)}>
  <svg viewBox="0 0 20 20" width="17" height="17" aria-hidden="true" fill={saved?'currentColor':'none'} stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round"><path d="M5 2.5h10v15l-5-3.8-5 3.8z"/></svg>
  {t(!capture?'个人词汇':saved?'编辑收藏':'收藏词汇')}
 </button>;
}

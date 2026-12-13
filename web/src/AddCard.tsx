import {NotebookButton} from './NotebookAccess.tsx';
import {Listen} from './Pronunciation.tsx';
import {useUi} from './ui-language.tsx';
import {useState} from 'react';
import type {Entry,Manifest} from './catalog.ts';

export function AddCard({meta,entry,initialPair}:{meta:Manifest;entry:Entry;initialPair?:{form:string;reading:string}}){
 const {t}=useUi();
 const pairs=entry.pairs??[],[selected,setSelected]=useState(Math.max(0,pairs.findIndex(p=>initialPair?p.form===initialPair.form&&p.reading===initialPair.reading:p.form!==p.reading))),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 async function add(){
  setBusy(true);setMessage('');
  try{const {makeCard,saveNew}=await import('./review.ts');const p=pairs[selected];if(!p)throw new Error(t("没有可验证的表记读音"));const c=await makeCard(entry,p,meta.snapshot);setMessage(await saveNew(c)?'已加入复习':'此卡片已存在，历史已保留')}
  catch(e){setMessage(String(e))}finally{setBusy(false)}
 }
 return <><div className="addcard"><label>{t("复习卡片表记")}<select value={selected} onChange={e=>setSelected(Number(e.target.value))}>{pairs.map((p,i)=><option key={i} value={i}>{p.form}（{p.reading}）</option>)}</select></label><button type="button" disabled={busy||!pairs.length} onClick={()=>void add()}>{t("加入复习")}</button><span className="muted" role="status">{t(message)}</span></div>
  {pairs[selected]&&meta.mode==='public'&&<NotebookButton capture={{entry,pair:pairs[selected]}}/>}
  {pairs[selected]&&<Listen key={selected} reading={pairs[selected].reading}/>}
 </>;
}

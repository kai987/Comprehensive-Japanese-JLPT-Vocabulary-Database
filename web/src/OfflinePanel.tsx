import {useEffect,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {available,offlineState,removeOffline,saveOffline,selectDownload,validLevel} from './offline.ts';
import type {OfflineState} from './offline.ts';
import {canCompress,canInflate} from './offline-codec.ts';

const mb=(bytes:number)=>bytes<1e6?Math.ceil(bytes/1000)+' KB':(bytes/1e6).toFixed(bytes<1e8?2:1)+' MB';
type Plan=Awaited<ReturnType<typeof selectDownload>>;

export function OfflinePanel({meta}:{meta:Manifest}){
 const {t,lang}=useUi();
 const [status,setStatus]=useState<OfflineState>(),[plan,setPlan]=useState<Plan>();
 const [level,setLevel]=useState(''),[unavailable,setUnavailable]=useState(false);
 const [progress,setProgress]=useState<number>(),[confirm,setConfirm]=useState(false);
 const [notice,setNotice]=useState(''),[online,setOnline]=useState(navigator.onLine);
 const controller=useRef<AbortController|undefined>(undefined);
 const supported=available();
 useEffect(()=>{
  if(!supported)return;
  let active=true;
  const changed=()=>setOnline(navigator.onLine);
  window.addEventListener('online',changed);window.addEventListener('offline',changed);
  offlineState().then(state=>{
   if(active){
    setStatus(state);
    setLevel(validLevel(state.active?.level)?state.active.level:'');
   }
  }).catch(()=>{if(active)setNotice('此浏览器无法保存离线词典。')});
  return ()=>{
   active=false;controller.current?.abort();
   window.removeEventListener('online',changed);window.removeEventListener('offline',changed);
  };
 },[meta,supported]);
 const ready=!!status;
 useEffect(()=>{
  let current=true;
  setPlan(undefined);setUnavailable(false);
  if(ready&&online&&!meta.offlineLevel){
   selectDownload(meta,level).then(result=>{if(current)setPlan(result)})
    .catch(()=>{if(current)setUnavailable(true)});
  }
  return ()=>{current=false};
 },[ready,level,meta,online]);
 const active=status?.active;
 const selected=plan?.meta;
 const saved=!!active&&(active.hash===meta.integrityHash||active.hash===selected?.integrityHash||
  !!active.level&&active.sourceInventory===meta.integrityHash);
 const optimizing=!!active&&active.hash===selected?.integrityHash&&!active.compact&&canCompress();
 const running=progress!==undefined;
 const choose=online&&!meta.offlineLevel&&ready;
 const changed=!!active&&active.level!==(level||undefined);
 async function run(remove=false){
  if(controller.current||!remove&&(!selected||selected.offlineLevel!==(level||undefined)))return;
  const handle=new AbortController();controller.current=handle;
  setProgress(0);setConfirm(false);setNotice('');
  try{
   if(remove){await removeOffline();setNotice('离线数据已移除，学习记录不受影响。')}
   else await saveOffline(selected!,handle.signal,n=>setProgress(Math.floor(100*n)/100));
  }catch(error){
   setNotice(handle.signal.aborted?'下载已暂停，可继续。':error instanceof Error&&error.message==='busy'?
    '另一个标签页正在更新离线数据。':'保存失败，请检查网络和可用空间后重试。');
  }finally{
   try{setStatus(await offlineState())}catch{setStatus(undefined)}
   controller.current=undefined;setProgress(undefined);
  }
 }
 return <details className="offline-panel" onToggle={event=>{if(!event.currentTarget.open)setConfirm(false)}}>
  <summary>{t('离线词典')}{saved&&' · '+t(online?'已保存':'离线使用中')}{active?.level&&' · '+active.level}{running&&' '+Math.floor(progress*100)+'%'}</summary>
  <div className="offline-body">
   {!supported&&<p>{t('此浏览器无法保存离线词典。')}</p>}
   {active&&<div className="offline-current">
    <strong>{t('已保存')} · {active.level||t('完整词典')}{active.bytes?' · '+mb(active.bytes):''}</strong>
    <small>{active.version}</small>
    {active.downloaded!==undefined&&<small>{t('上次下载')} {mb(active.downloaded)} · {t('复用文件')} {active.reused?.toLocaleString(lang)}</small>}
   </div>}
   {choose&&<label className="offline-choice">{t('离线范围')}
    <select value={level} disabled={running||confirm} onChange={e=>{
     // Reselecting the same option does not rerun the effect that builds the plan.
     if(e.target.value===level)return;
     setPlan(undefined);setLevel(e.target.value);setNotice('');
    }}>
     <option value="">{t('完整词典')}</option>
     {canInflate()&&['N5','N4','N3','N2','N1'].map(l=><option key={l}>{l}</option>)}
    </select>
   </label>}
   {choose&&plan&&<p>{selected!.entries.toLocaleString(lang)} {t('词条')} · {t('完整下载量')} {mb(plan.total)}</p>}
   {choose&&unavailable&&<p role="alert">{t('此范围暂不可用，请选择其他范围。')}</p>}
   {choose&&changed&&<p>{t('新范围保存成功后才会替换当前离线词典。')}</p>}
   {choose&&level&&<p>{t('离线时仅可查询和练习该等级。其他学习记录仍会保留。')}</p>}
   {choose&&!level&&<p>{t('更新时复用已校验的文件。实际占用取决于压缩效果和浏览器。')}</p>}
   {status&&<p>{t('浏览器可能因空间不足清除离线数据。学习记录请另行备份。')}</p>}
   {((meta.offlineLevel&&online)||(!online&&active&&active.hash!==meta.integrityHash))&&
    <button onClick={()=>location.reload()}>{t(online?'重新打开在线词典':'打开已保存的词典')}</button>}
   <div className="offline-actions">
    {running?<><progress max="1" value={progress} aria-label={t('离线词典')}/><button onClick={()=>controller.current?.abort()}>{t('取消')}</button></>:
     confirm?<><button onClick={()=>void run(true)}>{t('确认移除')}</button><button className="secondary" onClick={()=>setConfirm(false)}>{t('取消')}</button></>:
     <>
      {choose&&selected&&(optimizing||selected.integrityHash!==active?.hash)&&
       <button onClick={()=>void run()}>{t(plan&&status.pending.includes(plan.id)?'继续下载':optimizing?'压缩已保存的词典':active?'更新词典':'下载词典')}</button>}
      {(active||status?.partial)&&<button className="secondary" onClick={()=>setConfirm(true)}>{t('移除离线数据')}</button>}
     </>}
   </div>
   <p role="status">{t(notice)}</p>
  </div>
 </details>;
}

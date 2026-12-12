import {useEffect,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {available,offlineState,removeOffline,saveOffline} from './offline.ts';
import type {OfflineState} from './offline.ts';
import {offlinePlan} from './public-integrity.ts';

export function OfflinePanel({meta}:{meta:Manifest}){
 const {t}=useUi();
 const [status,setStatus]=useState<OfflineState>(),[size,setSize]=useState(0);
 const [progress,setProgress]=useState<number>(),[confirm,setConfirm]=useState(false);
 const [notice,setNotice]=useState(''),[online,setOnline]=useState(navigator.onLine);
 const controller=useRef<AbortController|undefined>(undefined);
 const supported=available();
 useEffect(()=>{
  if(!supported)return;
  let active=true;
  const changed=()=>setOnline(navigator.onLine);
  window.addEventListener('online',changed);window.addEventListener('offline',changed);
  Promise.all([offlineState(),offlinePlan('./data/',meta)]).then(([state,plan])=>{
   if(active){setStatus(state);setSize(Math.ceil(plan.total/1e6))}
  }).catch(()=>{if(active)setNotice('此浏览器无法保存离线词典。')});
  return ()=>{
   active=false;controller.current?.abort();
   window.removeEventListener('online',changed);window.removeEventListener('offline',changed);
  };
 },[meta,supported]);
 const saved=status?.active?.hash===meta.integrityHash;
 async function run(remove=false){
  if(controller.current)return;
  const handle=new AbortController();controller.current=handle;
  setProgress(0);setConfirm(false);setNotice('');
  try{
   if(remove){await removeOffline();setNotice('离线数据已移除，学习记录不受影响。')}
   else await saveOffline(meta,handle.signal,n=>setProgress(Math.floor(100*n)/100));
  }catch(error){
   setNotice(handle.signal.aborted?'下载已暂停，可继续。':error instanceof Error&&error.message==='busy'?
    '另一个标签页正在更新离线数据。':'保存失败，请检查网络和可用空间后重试。');
  }finally{
   try{setStatus(await offlineState())}catch{setStatus(undefined)}
   controller.current=undefined;setProgress(undefined);
  }
 }
 return <details className="offline-panel" onToggle={event=>{if(!event.currentTarget.open)setConfirm(false)}}>
  <summary>{t('离线词典')}{saved&&' · '+t(online?'已保存':'离线使用中')}{progress!==undefined&&' '+Math.floor(progress*100)+'%'}</summary>
  <div className="offline-body">
   <p>{t(supported?'仅保存公开词典和应用文件。下载时请保持此页打开。':'此浏览器无法保存离线词典。')}</p>
   {status&&<p>{t('浏览器可能因空间不足清除离线数据。学习记录请另行备份。')}</p>}
   {status?.active&&<p>{t('已保存')} · {status.active.version}</p>}
   <div className="offline-actions">
    {progress!==undefined?<><progress max="1" value={progress} aria-label={t('离线词典')}/><button onClick={()=>controller.current?.abort()}>{t('取消')}</button></>:
     confirm?<><button onClick={()=>void run(true)}>{t('确认移除')}</button><button className="secondary" onClick={()=>setConfirm(false)}>{t('取消')}</button></>:
     <>
      {status&&!saved&&<button disabled={!online} onClick={()=>void run()}>{t(status.partial?'继续下载':status.active?'更新词典':'下载词典')} · {size} MB</button>}
      {(status?.active||status?.partial)&&<button className="secondary" onClick={()=>setConfirm(true)}>{t('移除离线数据')}</button>}
     </>}
   </div>
   <p role="status">{t(notice)}</p>
  </div>
 </details>;
}

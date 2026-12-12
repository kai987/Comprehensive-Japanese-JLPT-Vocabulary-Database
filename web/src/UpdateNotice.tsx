import {useEffect,useState} from 'react';
import {useUi} from './ui-language.tsx';
import {controller,currentShell,refreshEvent} from './shell-status.ts';
import type {UpdateReason} from './shell-status.ts';

export function UpdateNotice(){
 const {t}=useUi();
 const [reason,setReason]=useState<UpdateReason>();
 const [online,setOnline]=useState(navigator.onLine);
 const [pending,setPending]=useState(false);
 useEffect(()=>{
  let active=true;
  const check=()=>{
   setOnline(navigator.onLine);
   void currentShell().then(current=>{if(active&&!current)setReason(r=>r??'shell')});
  };
  const notice=(e:Event)=>setReason((e as CustomEvent<UpdateReason>).detail);
  const chunk=()=>setReason('asset');
  window.addEventListener(refreshEvent,notice);
  window.addEventListener('vite:preloadError',chunk);
  window.addEventListener('online',check);
  window.addEventListener('offline',check);
  navigator.serviceWorker?.addEventListener('controllerchange',check);
  check();
  return ()=>{
   active=false;
   window.removeEventListener(refreshEvent,notice);
   window.removeEventListener('vite:preloadError',chunk);
   window.removeEventListener('online',check);
   window.removeEventListener('offline',check);
   navigator.serviceWorker?.removeEventListener('controllerchange',check);
  };
 },[]);
 async function reload(){
  setPending(true);
  try{
   if(controller()&&navigator.onLine){
    const reg=await navigator.serviceWorker.getRegistration(new URL('./',document.baseURI));
    await reg?.update();
    const worker=reg?.installing??reg?.waiting;
    if(worker)await new Promise<void>(resolve=>{
     function done(){
      clearTimeout(timer);worker!.removeEventListener('statechange',changed);resolve();
     }
     function changed(){if(['activated','redundant'].includes(worker!.state))done()}
     const timer=setTimeout(done,30000);
     worker.addEventListener('statechange',changed);changed();
    });
   }
  }catch{/* A normal navigation can still get the current app. */}
  location.reload();
 }
 if(!reason)return null;
 return <aside role="alert" className="update-notice">
  <div><strong>{t(reason==='blocked'?'请关闭旧标签页后刷新':'请刷新应用版本')}</strong>
   <p>{t(online?'保持联网并刷新，待离线版本更新完成后再断网。':'请重新联网并刷新，加载最新版本。')}
    {t('请保留网站数据，学习记录和离线词典无需删除。')}</p></div>
  <button disabled={pending||!online} onClick={()=>void reload()}>{t('刷新应用')}</button>
 </aside>;
}

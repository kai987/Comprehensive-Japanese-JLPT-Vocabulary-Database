import {useEffect,useRef,useState} from 'react';
import type {Manifest} from './catalog.ts';
import {useUi} from './ui-language.tsx';
import {available,failure,freeBytes,offlineState,removeOffline,saveOffline,selectDownload} from './offline.ts';
import {cacheId,complete,preferSaved,useSaved,verifyPack} from './pack-registry.ts';
import type {Inspection,OfflineState,Saved} from './pack-registry.ts';
import {canCompress,canInflate} from './offline-codec.ts';

const mb=(bytes:number)=>bytes>=1e9?(bytes/1e9).toFixed(2)+' GB':bytes<1e6?Math.ceil(bytes/1000)+' KB':(bytes/1e6).toFixed(bytes<1e8?2:1)+' MB';
type Plan=Awaited<ReturnType<typeof selectDownload>>;
const errors={
 space:'空间不足。请先移除不需要的下载，再继续。',
 busy:'另一个标签页正在更新离线数据。',
 network:'连接中断。请检查网络后重试，已验证的文件可以复用。',
 integrity:'文件校验失败。请重新连接并修复此词典。',
 shell:'离线应用更新未完成。请联网刷新并重试。',
 changed:'其他标签页更改了下载。请重新选择。',
 storage:'浏览器无法写入数据。请检查存储权限和剩余空间。'
};
type Action={kind:'save';plan:Plan}|{kind:'repair';pack:Saved}|{kind:'verify'|'use';pack:Saved}|{kind:'remove';id:string;partial:boolean};

export function OfflinePanel({meta}:{meta?:Manifest}){
 const {t,lang}=useUi();
 const [status,setStatus]=useState<OfflineState>(),[plan,setPlan]=useState<Plan>();
 const [level,setLevel]=useState(''),[planError,setPlanError]=useState('');
 const [progress,setProgress]=useState<number>(),[confirm,setConfirm]=useState('');
 const [notice,setNotice]=useState(''),[online,setOnline]=useState(navigator.onLine);
 const [opened,setOpened]=useState(false),[space,setSpace]=useState<number>();
 const [reports,setReports]=useState<Record<string,Inspection>>({});
 const controller=useRef<AbortController|undefined>(undefined);
 const supported=available();
 const active=status?.active;
 const running=progress!==undefined;
 const choose=!!(online&&meta&&!meta.offlineLevel&&status&&!useSaved());
 const label=(key?:string)=>key||t('完整词典');
 const target=status?.packs.find(p=>p.level===(level||undefined));
 const installed=target&&plan?.meta.integrityHash===target.hash;
 const optimizing=installed&&!target.compact&&canCompress();
 const resume=plan&&status?.pending.includes(plan.id);
 useEffect(()=>{
  if(!supported)return;
  let live=true;
  const refresh=()=>{
   setOnline(navigator.onLine);
   if(controller.current)return;
   offlineState().then(s=>{if(live)setStatus(s)}).catch(()=>{if(live)setNotice(errors.storage)});
   void freeBytes().then(n=>{if(live)setSpace(n)});
  };
  refresh();
  window.addEventListener('online',refresh);window.addEventListener('offline',refresh);
  window.addEventListener('focus',refresh);
  return ()=>{
   live=false;
   window.removeEventListener('online',refresh);window.removeEventListener('offline',refresh);
   window.removeEventListener('focus',refresh);
  };
 },[opened,supported]);
 useEffect(()=>()=>controller.current?.abort(),[]);
 useEffect(()=>{
  let current=true;
  setPlan(undefined);setPlanError('');
  if(opened&&choose&&meta){
   selectDownload(meta,level).then(result=>{if(current)setPlan(result)})
    .catch(e=>{if(current)setPlanError(errors[failure(e)])});
  }
  return ()=>{current=false};
 },[opened,choose,level,meta]);
 async function run(action:Action){
  if(controller.current)return;
  const handle=new AbortController();controller.current=handle;
  setProgress(0);setConfirm('');setNotice('');
  const update=(n:number)=>setProgress(Math.floor(100*n)/100);
  try{
   if(action.kind==='remove'){
    await removeOffline(action.id,action.partial);
    if(!action.partial&&active&&cacheId(active)===action.id)preferSaved(false);
    setNotice('离线数据已移除，学习记录不受影响。');
   }else if(action.kind==='save'||action.kind==='repair'){
    const next=action.kind==='save'?action.plan:await selectDownload(meta!,action.pack.level||'');
    handle.signal.throwIfAborted();
    await saveOffline(next.meta,handle.signal,update);
    setReports({});
   }else{
    const id=cacheId(action.pack),activate=action.kind==='use';
    const report=await verifyPack(id,handle.signal,update,activate);
    setReports(old=>({...old,[id]:report}));
    if(complete(report)&&activate){preferSaved(true);location.reload();return}
    setNotice(complete(report)?'文件校验通过。':errors.integrity);
   }
  }catch(error){
   setNotice(handle.signal.aborted?(action.kind==='save'||action.kind==='repair'?'下载已暂停，可继续。':'已取消校验。'):errors[failure(error)]);
  }finally{
   try{setStatus(await offlineState())}catch{setStatus(undefined);setNotice(errors.storage)}
   setSpace(await freeBytes());
   controller.current=undefined;setProgress(undefined);
  }
 }
 function remove(id:string,partial=false){
  return confirm===id?<div className="pack-buttons">
   <button onClick={()=>void run({kind:'remove',id,partial})}>{t('确认移除')}</button>
   <button className="secondary" onClick={()=>setConfirm('')}>{t('取消')}</button>
  </div>:<button className="secondary" disabled={running||!!confirm} onClick={()=>setConfirm(id)}>
   {t(partial?'移除未完成的下载':'移除离线数据')}
  </button>;
 }
 function pick(value:string){
  if(level!==value){setPlan(undefined);setLevel(value)}
  setNotice('');
 }
 const blocked=running||!!confirm;
 return <details className="offline-panel" onToggle={event=>{
  setOpened(event.currentTarget.open);if(!event.currentTarget.open)setConfirm('');
 }}>
  <summary>{t('离线词典')}{active&&' · '+t(active.hash===meta?.integrityHash&&(!online||useSaved()||meta?.offlineLevel)?'离线使用中':'已保存')+' · '+label(active.level)}{running&&' '+Math.round(progress*100)+'%'}</summary>
  <div className="offline-body">
   {!supported&&<p>{t('此浏览器无法保存离线词典。')}</p>}
   {active&&<div className="offline-current">
    <strong>{t('已保存')} · {label(active.level)}{active.bytes?' · '+mb(active.bytes):''}</strong>
    {active.downloaded!==undefined&&<small>{t('上次下载')} {mb(active.downloaded)} · {t('复用文件')} {active.reused?.toLocaleString(lang)}</small>}
   </div>}
   {status&&<p>{t('预计可用空间')} · {space===undefined?t('无法估算'):mb(space)}</p>}
   {choose?<><label className="offline-choice">{t('离线范围')}
    <select value={level} disabled={blocked} onChange={e=>pick(e.target.value)}>
     <option value="">{t('完整词典')}</option>
     {canInflate()&&['N5','N4','N3','N2','N1'].map(l=><option key={l}>{l}</option>)}
    </select>
   </label>
   {plan&&<p>{plan.meta.entries.toLocaleString(lang)} {t('词条')} · {t('完整下载量')} {mb(plan.total)}</p>}
   {planError&&<p role="alert">{t(planError)}</p>}
   {plan&&space!==undefined&&space<plan.total&&<p role="alert">{t('剩余空间可能不足，更新期间需要临时空间。')}</p>}
   {plan&&!running&&(!installed||optimizing)&&
    <button disabled={blocked} onClick={()=>void run({kind:'save',plan})}>{t(resume?'继续下载':optimizing?'压缩已保存的词典':target?'更新词典':'下载词典')}</button>}
   </>:status&&<>
    <p>{t('可切换已保存的词典。下载或修复需重新打开在线词典。')}</p>
    <button disabled={blocked} onClick={()=>{preferSaved(false);location.reload()}}>{t('重新打开在线词典')}</button>
   </>}
   <div className="offline-feedback">
    {running&&<div className="offline-actions">
     <progress max="1" value={progress} aria-label={t('离线词典')}/>
     <button onClick={()=>controller.current?.abort()}>{t('取消')}</button>
    </div>}
    <p role="status">{t(notice)}</p>
   </div>
   {!!status?.packs.length&&<p>{t('一次使用一个范围，切换时重新加载页面。其他下载和学习记录会保留。')}</p>}
   {status?.packs.map(pack=>{
    const id=cacheId(pack),report=reports[id],stale=choose&&(pack.sourceInventory??pack.hash)!==meta?.integrityHash;
    return <section className="pack-row" data-pack={pack.level||'full'} key={id} aria-label={label(pack.level)}>
     <div><strong>{label(pack.level)}</strong>{pack===active&&' · '+t('已选用')}{pack.bytes?' · '+mb(pack.bytes):''}</div>
     <small>{pack.version}</small>
     {report&&<p data-inspection>{complete(report)?t('文件校验通过。'):
      [t('缺失')+' '+report.missing,t('截断')+' '+report.truncated,t('内容改变')+' '+report.altered].join(' · ')}</p>}
     {confirm!==id&&<div className="pack-buttons">
      <button disabled={blocked} onClick={()=>void run({kind:'use',pack})}>{t('离线打开')}</button>
      <button className="secondary" disabled={blocked} onClick={()=>void run({kind:'verify',pack})}>{t('校验文件')}</button>
      {choose&&<button className="secondary" disabled={blocked} onClick={()=>void run({kind:'repair',pack})}>
       {t(stale?'更新此范围':'修复词典')}
      </button>}
     </div>}
     <div className={pack===active&&!running?'offline-actions':'pack-buttons'}>{remove(id)}</div>
    </section>;
   })}
   {status?.drafts.map(d=><section key={d.id} className="pack-row" data-partial={d.id}>
    <strong>{t('未完成')} · {d.identified?label(d.level):d.id.slice(0,12)}</strong>
    <small>{d.bytes?t('完整下载量')+' '+mb(d.bytes):t('选择原范围可检查并继续旧下载。')}</small>
    {remove(d.id,true)}
   </section>)}
   {status&&<p>{t('浏览器可能因空间不足清除离线数据。学习记录请另行备份。')}</p>}
  </div>
 </details>;
}

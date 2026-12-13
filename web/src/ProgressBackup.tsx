import {Suspense,lazy,useEffect,useState} from 'react';
import type {ReactNode} from 'react';
import type {Manifest} from './catalog.ts';
import type {Course} from './learning-path.ts';
import {useUi} from './ui-language.tsx';
import {currentCourses} from './progress-catalog.ts';
import {encodeProgress,decodeProgress,readProgressFile} from './progress-format.ts';
import {applyProgress,prepareProgress,previewProgress,readLocal} from './progress-restore.ts';
import type {Plan} from './progress-restore.ts';
import {Preview} from './ProgressPreview.tsx';
import './progress-backup.css';

const EncryptedTransfer=lazy(()=>import('./EncryptedTransfer.tsx'));

type Props={meta?:Manifest;course?:Course;disabled?:boolean;onChange:()=>void|Promise<void>;children:ReactNode};

export function ProgressBackup({meta,course,disabled,onChange,children}:Props){
 const {t}=useUi();
 const [transfer,setTransfer]=useState(false);
 const [plan,setPlan]=useState<Plan>(),[busy,setBusy]=useState(false),[status,setStatus]=useState('');
 const [error,setError]=useState('');
 useEffect(()=>{
  void prepareProgress().catch(()=>setError(t('无法读取课程或学习记录，请检查词典和浏览器存储。')));
 },[]);
 async function prepare(mode:'export'|'private'|'import'|'saved',file?:File){
  setBusy(true);setStatus('');setError('');setPlan(undefined);
  try{
   const active=meta?await currentCourses(meta,course):[];
   const incoming=file?await readProgressFile(file):undefined;
   const local=await readLocal(mode==='private'||!!incoming?.notebook);
   if(mode==='export'||mode==='private'){
    const text=await encodeProgress(local,active,mode==='private');
    const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
    const link=document.createElement('a');
    link.download=mode==='private'?'jlpt-private-progress.json':'jlpt-progress.json';link.href=url;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    setStatus(t('已导出全部学习进度。请妥善保管此文件。'));
   }else{
    const data=incoming??await decodeProgress(await encodeProgress(local,active));
    setPlan(await previewProgress(local,data,active));
   }
  }catch(e){
   setError((mode==='export'||mode==='private'?t('无法导出课程记录。'):t('未修改原记录：'))+
    t(e instanceof Error&&['不兼容的备份版本或算法','请重试应用偏好设置','关闭其他页面后重试','进度备份超过64 MiB'].includes(e.message)?e.message:'备份格式无效'));
  }finally{setBusy(false)}
 }
 async function confirm(choices:Set<number>){
  if(!plan||busy)return;
  setBusy(true);setError('');
  let committed=false;
  try{
   const result=await applyProgress(plan,choices);
   committed=true;
   await onChange();
   setStatus(result.pending?t('请重试应用偏好设置'):t('备份合并成功')+' · '+t('更改数')+' '+result.count);
  }catch(e){
   setError(committed?t('备份已合并，但列表刷新失败，请重新加载：'):
    t('未修改原记录：')+t(e instanceof Error&&e.message==='预览后记录已更改，请重新预览'?e.message:'无法保存进度，请重试。'));
  }finally{setBusy(false);setPlan(undefined)}
 }
 return <section className="progress-backup" aria-label={t('学习进度备份')}>
  <h3>{t('学习进度备份')}</h3>
  <p>{t('一个文件保存五个等级的课程、复习卡片和偏好设置。仅在本机处理。')}</p>
  <button type="button" data-open-transfer disabled={busy||disabled} onClick={()=>{
   setPlan(undefined);setStatus('');setError('');setTransfer(true);
  }}>{t('手动加密传输')}</button>
  {transfer&&<Suspense fallback={<p role="status">{t('正在处理…')}</p>}>
   <EncryptedTransfer meta={meta} course={course} close={()=>setTransfer(false)} onChange={onChange}/>
  </Suspense>}
  <p>{t('下方的 JSON 备份未加密，请妥善保管。')}</p>
  <div className="backup">
   <button data-export-all disabled={busy||disabled} onClick={()=>void prepare('export')}>{t('导出全部进度')}</button>
   <label>{t('预览备份文件')}<input type="file" accept=".json,application/json" disabled={busy||disabled} onChange={e=>{
    const file=e.target.files?.[0];e.target.value='';if(file)void prepare('import',file);
   }}/></label>
  </div>
  <p>{t('普通导出不含个人词汇。含笔记的备份为可读明文，未加密，请妥善保管。')}</p>
  <button className="secondary" data-export-private disabled={busy||disabled} onClick={()=>void prepare('private')}>{t('导出进度和个人笔记（可读，未加密）')}</button>
  <div className="progress-controls">
   <button data-recheck className="secondary" disabled={busy||disabled} onClick={()=>void prepare('saved')}>{t('核对本机课程')}</button>
   {children}
  </div>
  <p>{t('也可导入旧版课程和卡片备份。确认前不会更改学习记录。')}</p>
  {busy&&<p role="status">{t('正在处理…')}</p>}
  {status&&<p role="status">{status}</p>}
  {error&&<p role="alert">{error}</p>}
  {plan&&<Preview plan={plan} disabled={busy||!!disabled} cancel={()=>setPlan(undefined)} confirm={choices=>void confirm(choices)}/>}
 </section>;
}

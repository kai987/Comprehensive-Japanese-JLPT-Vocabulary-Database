import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import type {Manifest} from './catalog.ts';
import type {Course} from './learning-path.ts';
import {useUi} from './ui-language.tsx';
import {currentCourses} from './progress-catalog.ts';
import {applyProgress,readLocal} from './progress-restore.ts';
import type {Plan} from './progress-restore.ts';
import {Preview} from './ProgressPreview.tsx';
import {canTransfer,validPassphrase} from './transfer-file.ts';
import {createTransfer,defaultSelection,levels,openTransfer,previewTransfer} from './transfer-records.ts';
import type {Selection} from './transfer-records.ts';
import './transfer.css';

type Props={meta?:Manifest;course?:Course;close:()=>void;onChange:()=>void|Promise<void>};
const passInput={type:'password',autoComplete:'off',autoCapitalize:'none',autoCorrect:'off',spellCheck:false,maxLength:256} as const;
const toggles={
 unassigned:'级别未知的待核对课程',review:'复习卡片及评分历史',preferences:'每日目标和偏好设置',
 notebook:'收藏和词集名称',notes:'包含词汇及义项的私人笔记'
};
function Scope({value,change}:{value:Selection;change?:(next:Selection)=>void}){
 const {t}=useUi();
 if(!change)return <p className="transfer-scope" data-included>
  {t('文件包含')} · {[...value.levels,...(Object.keys(toggles) as (keyof typeof toggles)[]).filter(k=>value[k]).map(k=>t(toggles[k]))].join(' · ')}
 </p>;
 return <fieldset className="transfer-options">
  <legend>{t('选择传输内容')}</legend>
  <div className="transfer-levels">
   {levels.map(level=><label key={level}><input type="checkbox" data-transfer-level={level} checked={value.levels.includes(level)}
    onChange={e=>change({...value,levels:e.target.checked?[...value.levels,level]:value.levels.filter(l=>l!==level)})}/>{level}</label>)}
  </div>
  {(Object.keys(toggles) as (keyof typeof toggles)[]).map(key=><label key={key}>
   <input type="checkbox" data-option={key} disabled={key==='notes'&&!value.notebook} checked={value[key]}
    onChange={e=>{
     const next={...value,[key]:e.target.checked};
     if(!next.notebook)next.notes=false;
     change(next);
    }}/>{t(toggles[key])}
  </label>)}
  <small>{t('等级选择仅适用于课程。复习卡片和收藏按类别整体传输。')}</small>
 </fieldset>;
}

function download(file:Blob){
 const link=document.createElement('a'),url=URL.createObjectURL(file);
 link.download='jlpt-transfer.jlptx';link.href=url;
 try{link.click()}finally{setTimeout(()=>URL.revokeObjectURL(url),30000)}
}

export default function EncryptedTransfer({meta,course,close,onChange}:Props){
 const {t}=useUi();
 const box=useRef<HTMLDialogElement>(null),password=useRef<HTMLInputElement>(null),again=useRef<HTMLInputElement>(null),file=useRef<HTMLInputElement>(null);
 const live=useRef(false);
 const [mode,setMode]=useState<'export'|'import'>('export');
 const [selection,setSelection]=useState(defaultSelection);
 const [preview,setPreview]=useState<{plan:Plan;scope:Selection}>();
 const [busy,setBusy]=useState(false),[message,report]=useState(''),[error,fail]=useState('');
 const output=mode==='export';
 const available=canTransfer();
 function clear(){
  for(const ref of [password,again,file])if(ref.current)ref.current.value='';
 }
 function dismiss(){
  live.current=false;clear();setPreview(undefined);close();
 }
 useEffect(()=>{
  const dialog=box.current!;
  live.current=true;dialog.showModal();
  const hide=()=>dismiss();
  window.addEventListener('pagehide',hide);
  return ()=>{live.current=false;clear();dialog.close();window.removeEventListener('pagehide',hide)};
 },[]);
 function reset(next:'import'|'export'){
  clear();setMode(next);setSelection(defaultSelection());report('');fail('');setPreview(undefined);
 }
 async function run(){
  if(!available||busy)return;
  const secret=password.current?.value??'',confirmation=again.current?.value;
  const incoming=file.current?.files?.[0];
  report('');fail('');
  if(!output&&!incoming){fail('请选择加密文件。');return}
  if(!validPassphrase(secret)||output&&secret!==confirmation){
   if(password.current)password.current.value='';
   if(again.current)again.current.value='';
   fail(!validPassphrase(secret)?'请使用至少十二个字符的口令。':'两次输入的口令不一致。');
   password.current?.focus();return;
  }
  if(output&&!selection.levels.length&&!selection.unassigned&&!selection.review&&!selection.preferences&&!selection.notebook){
   fail('请至少选择一项。');return;
  }
  clear();setBusy(true);
  try{
   if(output){
    const local=await readLocal(selection.notebook);
    const active=meta?await currentCourses(meta,course):[];
    const encrypted=await createTransfer(local,active,selection,secret);
    if(!live.current)return;
    download(encrypted);report('已生成加密文件。请自行将文件移至目标设备。');
    setSelection(defaultSelection());
   }else{
    // Authenticate the entire file and validate its records before consulting
    // the destination. An invalid file cannot trigger a preview or a write.
    const transfer=await openTransfer(incoming!,secret);
    if(!live.current)return;
    const active=meta?await currentCourses(meta,course):[];
    const before=await readLocal(true);
    const plan=await previewTransfer(before,transfer,active);
    if(live.current)setPreview({plan,scope:transfer.selection});
   }
  }catch(e){
   if(live.current)fail(!output?'无法验证文件。请核对口令、文件版本和大小。原记录未改变。':
    e instanceof Error&&e.message==='transfer-size'?'文件过大，请分开选择类别。':'加密导出失败。未生成明文备份。');
  }finally{if(live.current)setBusy(false)}
 }
 async function confirm(choices:Set<number>){
  if(!preview||busy)return;
  setBusy(true);fail('');report('');
  let committed=false;
  try{
   const result=await applyProgress(preview.plan,choices);
   committed=true;await onChange();
   report(result.pending?'请重试应用偏好设置':'已完成手动导入。');
  }catch(e){
   fail(committed?'备份已合并，但列表刷新失败，请重新加载：':
    e instanceof Error&&e.message==='预览后记录已更改，请重新预览'?'预览后记录已更改，请重新预览':'导入未完成，原记录保持不变。');
  }finally{setPreview(undefined);setBusy(false)}
 }
 return createPortal(<dialog ref={box} className="transfer-dialog" aria-labelledby="transfer-title"
  onCancel={e=>{e.preventDefault();if(!busy)dismiss()}}>
  <header><h2 id="transfer-title">{t('手动加密传输')}</h2>
   <button type="button" className="secondary" data-transfer-close disabled={busy} onClick={dismiss}>{t('关闭')}</button>
  </header>
  <p>{t('在本机创建文件，自行移至另一浏览器，再以相同口令打开。不会自动同步或上传。')}</p>
  <p className="transfer-warning">{t('请另行保管口令。忘记后无法找回，也无法解密文件。')}</p>
  <p>{t('考试记录、进行中的考试、搜索、录音和离线词典不会传输。')}</p>
  {!available?<p role="alert">{t('此环境不支持加密传输。请使用支持 Web Crypto 的安全页面。')}</p>:<>
   {preview?<>
    <Scope value={preview.scope}/>
    <p>{t('默认保留本机记录。替换卡片将采用传入的完整历史，不会拼接评分。')}</p>
    <Preview plan={preview.plan} disabled={busy} confirm={choices=>void confirm(choices)} cancel={()=>reset('import')}/>
   </>:<fieldset className="transfer-form" disabled={busy}>
    <div className="transfer-modes">
     <button type="button" data-transfer-mode="export" aria-pressed={output} onClick={()=>reset('export')}>{t('创建文件')}</button>
     <button type="button" data-transfer-mode="import" aria-pressed={!output} onClick={()=>reset('import')}>{t('打开文件')}</button>
    </div>
    {output?<Scope value={selection} change={setSelection}/>:<label>{t('加密传输文件')}
     <input type="file" ref={file} accept=".jlptx,application/octet-stream" data-transfer-input/>
    </label>}
    <label>{t('传输口令')}<input {...passInput} data-passphrase ref={password}/></label>
    {output&&<label>{t('确认口令')}<input {...passInput} data-passphrase-confirm ref={again}/></label>}
    <small>{t('建议使用长且独有的口令，至少十二个字符。传输内容上限为 16 MiB。')}</small>
    <button type="button" data-run-transfer onClick={()=>void run()}>{t(output?'下载加密文件':'解密并预览')}</button>
   </fieldset>}
   {busy&&<p role="status">{t('正在处理…')}</p>}
   {message&&<p role="status" data-transfer-result>{t(message)}</p>}
   {error&&<p role="alert">{t(error)}</p>}
  </>}
 </dialog>,document.body);
}

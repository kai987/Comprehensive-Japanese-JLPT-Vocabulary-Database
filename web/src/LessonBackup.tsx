import {useState} from 'react';
import type {Course} from './learning-path.ts';
import {exportLessons,loadLessons,restoreLessons} from './lesson-store.ts';
import {useUi} from './ui-language.tsx';

export function LessonBackup({course,onChange}:{course:Course;onChange:()=>void}){
 const {t}=useUi();
 const [busy,setBusy]=useState(false),[status,setStatus]=useState<string|number>('');
 async function download(){
  setBusy(true);setStatus('');
  try{
   const summary=await loadLessons(course);
   const text=exportLessons(course,[...summary.checkpoints.values()]);
   const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   const a=document.createElement('a');
   a.href=url;a.download='jlpt-lessons-'+course.level+'.json';a.click();
   setTimeout(()=>URL.revokeObjectURL(url),30000);
  }catch{setStatus('无法导出课程记录。')}
  finally{setBusy(false)}
 }
 async function restore(file:File){
  setBusy(true);setStatus('');
  try{
   if(file.size>1024*1024)throw Error('Too large');
   const added=await restoreLessons(course,await file.text());
   setStatus(added);onChange();
  }catch{setStatus('无法导入。请使用相同词典和等级的课程备份。')}
  finally{setBusy(false)}
 }
 return <details className="lesson-backup">
  <summary>{t('课程进度备份')} · {course.level}</summary>
  <p>{t('仅导入当前等级缺少的课程记录，保留已有进度。复习卡片请另行备份。')}</p>
  <div className="backup">
   <button className="secondary" disabled={busy} onClick={()=>void download()}>{t('导出课程记录')}</button>
   <label>{t('导入课程记录')}<input type="file" disabled={busy} accept=".json,application/json" onChange={e=>{
    const file=e.target.files?.[0];e.target.value='';if(file)void restore(file);
   }}/></label>
  </div>
  <p role="status">{typeof status==='number'?t('已恢复课程数')+' · '+status:t(status)}</p>
 </details>;
}

import {useState} from 'react';
import type {Manifest} from './catalog.ts';
import type {Course} from './learning-path.ts';
import {exportLessons,loadLessons} from './lesson-store.ts';
import {useUi} from './ui-language.tsx';
import {ProgressBackup} from './ProgressBackup.tsx';

export function LessonBackup({meta,course,onChange}:{meta:Manifest;course:Course;onChange:()=>Promise<void>}){
 const {t}=useUi();
 const [busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 async function download(){
  setBusy(true);setFailed(false);
  try{
   const summary=await loadLessons(course);
   const text=exportLessons(course,[...summary.checkpoints.values()]);
   const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   const a=document.createElement('a');
   a.href=url;a.download='jlpt-lessons-'+course.level+'.json';a.click();
   setTimeout(()=>URL.revokeObjectURL(url),30000);
  }catch{setFailed(true)}
  finally{setBusy(false)}
 }
 return <details className="lesson-backup">
  <summary>{t('学习进度备份')}</summary>
  <ProgressBackup meta={meta} course={course} disabled={busy} onChange={onChange}>
   <button className="secondary" disabled={busy} onClick={()=>void download()}>{t('导出课程记录')}</button>
   <span>{course.level}</span>
  </ProgressBackup>
  {failed&&<p role="alert">{t('无法导出课程记录。')}</p>}
 </details>;
}

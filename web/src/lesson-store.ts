import {advance,courseProof,courseSummary,initialCheckpoint,validCheckpoint} from './learning-path.ts';
import type {Course,Checkpoint,LessonAction} from './learning-path.ts';
import {progressTransaction,request} from './progress-db.ts';

export class StaleLesson extends Error {}
const range=(course:Course)=>IDBKeyRange.bound([course.key,1],[course.key,course.lessons.length]);

export async function loadLessons(course:Course){
 const rows=await progressTransaction(['lessons'],'readonly',t=>request(t.objectStore('lessons').getAll(range(course))));
 return courseSummary(course,rows);
}

async function rememberCourse(t:IDBTransaction,course:Course){
 const profiles=t.objectStore('courses');
 if(!await request(profiles.getKey(course.key)))profiles.add(courseProof(course));
}

export function recordStep(course:Course,expected:Checkpoint,action:LessonAction){
 const next=advance(course,expected,action);
 return progressTransaction(['lessons','courses'],'readwrite',async t=>{
  const store=t.objectStore('lessons');
  const current:Checkpoint=await request(store.get([course.key,expected.lesson]))??initialCheckpoint(course,expected.lesson);
  if(!validCheckpoint(course,current)||current.revision!==expected.revision||
     current.step!==expected.step||current.best!==expected.best||current.updated!==expected.updated||
     current.answers.some((answer,i)=>answer!==expected.answers[i]))throw new StaleLesson();
  await rememberCourse(t,course);
  store.put(next);
  return next;
 });
}

const format='jlpt-course-progress';
export function exportLessons(course:Course,rows:Checkpoint[]){
 courseSummary(course,rows);
 return JSON.stringify({format,schema:1,level:course.level,key:course.key,lessons:rows});
}

// Retain the schema-1 programmatic importer. UI imports always use the
// complete preview and confirmation flow, including for legacy files.
export async function restoreLessons(course:Course,text:string){
 if(text.length>1024*1024)throw Error('Backup too large');
 const data=JSON.parse(text);
 if(data?.format!==format||data.schema!==1||data.key!==course.key||data.level!==course.level||
    !Array.isArray(data.lessons)||data.lessons.length>course.lessons.length)throw Error('Wrong course');
 const rows:Checkpoint[]=data.lessons.map(({key,lesson,step,answers,best,updated}:Checkpoint)=>
  ({key,lesson,step,answers,best,updated,revision:1}));
 courseSummary(course,rows);
 return progressTransaction(['lessons','courses'],'readwrite',async t=>{
  const store=t.objectStore('lessons');
  const keys=await request(store.getAllKeys(range(course)));
  const present=new Set(keys.map(key=>(key as IDBValidKey[])[1]));
  const missing=rows.filter(row=>!present.has(row.lesson));
  if(missing.length)await rememberCourse(t,course);
  for(const row of missing)store.add(row);
  return missing.length;
 });
}

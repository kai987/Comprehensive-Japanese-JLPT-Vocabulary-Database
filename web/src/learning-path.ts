import {norm} from './catalog.ts';
import type {Entry,Hit} from './catalog.ts';
import type {Pair} from './review.ts';

export const lessonSize=10;
export const validLevel=(level:unknown):level is string=>typeof level==='string'&&/^N[1-5]$/.test(level);
export type Lesson={number:number;words:Hit[]};
export type Course={key:string;snapshot:string;level:string;lessons:Lesson[];total:number};
export type Checkpoint={key:string;lesson:number;step:number;answers:boolean[];best:number|null;revision:number;updated:number};
export type LessonAction='next'|'previous'|'restart'|boolean;

export async function courseFor(snapshot:string,level:string,rows:[number,string,string][]):Promise<Course>{
 if(!validLevel(level)||!Array.isArray(rows)||!rows.length||rows.length>10000)throw Error('Invalid course');
 const seen=new Set<number>();
 const entries=rows.map(row=>{
  if(!Array.isArray(row)||row.length!==3||!Number.isSafeInteger(row[0])||row[0]<1||seen.has(row[0])||
     typeof row[1]!=='string'||!row[1].trim()||typeof row[2]!=='string'||!row[2].trim())throw Error('Invalid level entry');
  const [id,form,reading]=row;
  seen.add(id);
  return {word:{id,form,reading},order:norm(reading)};
 });
 // Normalize once per word. Only the original spelling and reading enter
 // the course identity, in the same locale-independent order on every device.
 entries.sort((a,b)=>a.order<b.order?-1:a.order>b.order?1:a.word.id-b.word.id);
 const words=entries.map(entry=>entry.word);
 const data=new TextEncoder().encode(JSON.stringify([1,snapshot,level,lessonSize,words]));
 const digest=await crypto.subtle.digest('SHA-256',data);
 const key=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
 const lessons:Lesson[]=[];
 for(let i=0;i<words.length;i+=lessonSize)lessons.push({number:lessons.length+1,words:words.slice(i,i+lessonSize)});
 return {key,snapshot,level,lessons,total:words.length};
}

export type CourseProof={key:string;snapshot:string;level:string;rows:[number,string,string][]};
export function courseProof(course:Course):CourseProof{
 const {key,snapshot,level}=course;
 return {key,snapshot,level,rows:course.lessons.flatMap(l=>l.words.map(w=>[w.id,w.form,w.reading] as [number,string,string]))};
}

export function lessonPair(entry:Entry,word:Hit):Pair|undefined{
 if(entry.id!==word.id||!entry.pairs)return;
 const allowed=entry.pairs.filter(p=>p.form===word.form&&norm(p.reading)===norm(word.reading));
 const exact=allowed.find(p=>p.reading===word.reading);
 return exact??(allowed.length===1?allowed[0]:undefined);
}

export function initialCheckpoint(course:Course,lesson:number):Checkpoint{
 if(!Number.isInteger(lesson)||!course.lessons[lesson-1])throw Error('Unknown lesson');
 return {key:course.key,lesson,step:0,answers:[],best:null,revision:0,updated:0};
}
export const score=(answers:boolean[])=>answers.filter(Boolean).length;
export function validCheckpoint(course:Course,row:Checkpoint){
 const n=course.lessons[row?.lesson-1]?.words.length;
 return !!n&&row.key===course.key&&Number.isSafeInteger(row.lesson)&&validProgress(n,row);
}
export function validProgress(n:number,row:Checkpoint){
 return Number.isSafeInteger(row.revision)&&row.revision>=0&&
  Number.isSafeInteger(row.updated)&&row.updated>=0&&row.updated<=8.64e15&&Number.isInteger(row.step)&&row.step>=0&&row.step<=2*n&&
  Array.isArray(row.answers)&&row.answers.length===Math.max(0,row.step-n)&&row.answers.every(a=>typeof a==='boolean')&&
  (row.best===null?row.step<2*n:Number.isInteger(row.best)&&row.best>=0&&row.best<=n&&
    (row.step<2*n||row.best>=score(row.answers)));
}

export function advance(course:Course,row:Checkpoint,action:LessonAction,now=Date.now()):Checkpoint{
 if(!validCheckpoint(course,row))throw Error('Invalid progress');
 const n=course.lessons[row.lesson-1].words.length;
 const next={...row,revision:row.revision+1,updated:now};
 if(action==='restart'&&row.step===2*n)return {...next,answers:[],step:0};
 if(action==='previous'&&row.step>0&&row.step<n)return {...next,step:row.step-1};
 if(action==='next'&&row.step<n)return {...next,step:row.step+1};
 if(typeof action!=='boolean'||row.step<n||row.step>=2*n)throw Error('Invalid lesson step');
 const answers=[...row.answers,action];
 const best=answers.length===n?Math.max(score(answers),row.best??0):row.best;
 return {...next,step:row.step+1,answers,best};
}

export function courseSummary(course:Course,rows:Checkpoint[]){
 const checkpoints=new Map<number,Checkpoint>();
 let current:Checkpoint|undefined,completed=0,words=0;
 for(const row of rows){
  if(!validCheckpoint(course,row)||checkpoints.has(row.lesson))throw Error('Invalid saved progress');
  checkpoints.set(row.lesson,row);
  const n=course.lessons[row.lesson-1].words.length;
  if(row.best!==null){completed++;words+=n}
  if(row.step<2*n&&(!current||current.updated<row.updated))current=row;
 }
 const next=current?.lesson??course.lessons.find(l=>!checkpoints.has(l.number))?.number;
 return {checkpoints,completed,words,next};
}

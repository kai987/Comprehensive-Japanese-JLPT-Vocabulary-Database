import {emptyBook,portable,validateBook} from './notebook.ts';
import type {Book} from './notebook.ts';
import {backup,parseBackup} from './review.ts';
import type {StudyCard} from './review.ts';
import {courseFor,courseProof,validCheckpoint,validProgress,validLevel,lessonSize} from './learning-path.ts';
import type {Course,CourseProof,Checkpoint} from './learning-path.ts';
import {preferences,settingNames} from './progress-settings.ts';
import type {Settings} from './progress-settings.ts';
import {BACKUP_MAX_BYTES} from './study-backup.ts';

export const maxProgressBytes=64*1024*1024;
const encoder=new TextEncoder();
const hash=(s:unknown):s is string=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
function check(ok:unknown):asserts ok{if(!ok)throw Error('备份格式无效')}
export type SavedLesson=Checkpoint&{level?:string};
export type LocalData={cards:StudyCard[];lessons:Checkpoint[];held:SavedLesson[];courses:CourseProof[];settings:Settings;notebook?:Book};
export type Incoming={cards:StudyCard[];lessons:SavedLesson[];courses:Course[];settings:Settings;notebook?:Book};
export const lessonKey=(item:Checkpoint)=>item.key+'/'+item.lesson;

export async function checksum(data:unknown){
 const digest=await crypto.subtle.digest('SHA-256',encoder.encode(JSON.stringify(data)));
 return Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
}

export async function verifiedCourses(proofs:unknown){
 check(Array.isArray(proofs)&&proofs.length<=500);
 const seen=new Set<string>(),courses:Course[]=[];
 for(const proof of proofs){
  check(proof&&hash(proof.key)&&hash(proof.snapshot)&&!seen.has(proof.key));
  seen.add(proof.key);
  const course=await courseFor(proof.snapshot,proof.level,proof.rows);
  check(course.key===proof.key);
  // Bind answer positions to the original ordered list, never to a sorted
  // reinterpretation of a malformed backup.
  let i=0;
  for(const lesson of course.lessons){
   for(const word of lesson.words){
    const [id,form,reading]=proof.rows[i++];
    check(id===word.id&&form===word.form&&reading===word.reading);
   }
  }
  check(i===proof.rows.length);
  courses.push(course);
 }
 return courses;
}

function settings(input:unknown){
 check(object(input)&&Object.keys(input).every(k=>Object.hasOwn(preferences,k)));
 const result:Settings={};
 for(const name of settingNames){
  if(!Object.hasOwn(input,name))continue;
  const v=input[name];
  check(typeof v==='string'&&preferences[name].pattern.test(v));
  result[name]=v;
 }
 return result;
}

function lessons(rows:unknown,source?:{level:string;key:string}){
 check(Array.isArray(rows)&&rows.length<=(source?1000:100000));
 const seen=new Set<string>();
 return rows.map(input=>{
  check(input&&hash(input.key)&&Number.isSafeInteger(input.lesson)&&input.lesson>=1&&input.lesson<=1000);
  const {key,lesson,step,answers,best,revision,updated}=input;
  const level=source?.level??input.level;
  check(level===undefined||validLevel(level));
  check(!source||key===source.key);
  const row:SavedLesson={key,lesson,step,answers,best,revision,updated,...(level?{level}:{})};
  check(!seen.has(lessonKey(row)));
  seen.add(lessonKey(row));
  // A prior course may be unavailable. It must still be possible for this
  // checkpoint to describe a real lesson (including a short final lesson).
  check(Array.from({length:lessonSize},(_,i)=>i+1).some(n=>validProgress(n,row)));
  return row;
 });
}

export async function decodeProgress(text:string):Promise<Incoming>{
 const size=encoder.encode(text).length;
 if(size>maxProgressBytes)throw Error('进度备份超过64 MiB');
 const input:unknown=JSON.parse(text);
 check(object(input));
 if(input.format==='jlpt-progress')return decodeUnifiedProgress(input);
 if(input.schema!==1)throw Error('不兼容的备份版本或算法');
 if(input.format==='jlpt-study'){
  check(size<=BACKUP_MAX_BYTES);
  return {cards:parseBackup(input),lessons:[],courses:[],settings:{}};
 }
 if(input.format==='jlpt-course-progress'){
  check(size<=1024*1024&&validLevel(input.level)&&hash(input.key));
  return {lessons:lessons(input.lessons,{level:input.level,key:input.key}),cards:[],courses:[],settings:{}};
 }
 throw Error('不兼容的备份版本或算法');
}

// Both callers have checked the byte limit of the enclosing file. An
// authenticated transfer already has a parsed object, so validate it directly.
export async function decodeUnifiedProgress(input:unknown):Promise<Incoming>{
 check(object(input));
 if(input.format!=='jlpt-progress'||(input.schema!==1&&input.schema!==2))throw Error('不兼容的备份版本或算法');
 const data=input.data;
 check(object(data)&&hash(input.sha256)&&input.sha256===await checksum(data));
 check(input.schema===2||!Object.hasOwn(data,'notebook'));
 const notebook=input.schema===2?validateBook(data.notebook):undefined;
 const courses=await verifiedCourses(data.courses);
 const byKey=new Map(courses.map(c=>[c.key,c]));
 const records=lessons(data.lessons);
 for(const row of records){
  const course=byKey.get(row.key);
  if(course)check((!row.level||row.level===course.level)&&validCheckpoint(course,row));
 }
 return {cards:parseBackup(data.review),lessons:records,courses,settings:settings(data.settings),...(notebook?{notebook}:{})};
}

export async function readProgressFile(file:Pick<File,'size'|'text'>){
 check(Number.isSafeInteger(file.size)&&file.size>0);
 if(file.size>maxProgressBytes)throw Error('进度备份超过64 MiB');
 return decodeProgress(await file.text());
}

export async function checkedExport(local:LocalData,active:Course[],includeNotebook=false){
 const available=new Map([...await verifiedCourses(local.courses),...active].map(c=>[c.key,c]));
 const rows=[...local.lessons,...local.held];
 const keys=new Set(rows.map(r=>r.key));
 const courses=[...available.values()].filter(c=>keys.has(c.key)).map(courseProof);
 const book=includeNotebook?local.notebook??emptyBook():undefined;
 const data={review:backup(local.cards),lessons:rows,courses,settings:local.settings,
  ...(book?{notebook:{lists:book.lists,words:book.words.map(portable)}}:{})};
 const text=JSON.stringify({format:'jlpt-progress',schema:includeNotebook?2:1,data,sha256:await checksum(data)});
 // Read the exact serialized file back once. Transfer and recheck need
 // these validated records, while the JSON download needs the original text.
 return {text,records:await decodeProgress(text)};
}

export async function encodeProgress(local:LocalData,active:Course[],includeNotebook=false){
 return (await checkedExport(local,active,includeNotebook)).text;
}

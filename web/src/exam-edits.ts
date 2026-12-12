import type {Command,Change,Session} from './exam-session.ts';
import {examTransaction} from './exam-store.ts';

type Edit=Extract<Command,{revision:number}>&{nonce:string};
type StoragePort=Pick<Storage,'getItem'|'setItem'|'removeItem'>;
const key='jlpt-pending-exam-edits-v1';

// Same-tab reload can interrupt even the initial asynchronous database open.
// Journal just the pending numeric controls and opaque IDs synchronously.
// The IDB transaction still checks the authoritative revision and time.
function pending(storage:StoragePort):Edit[]{
 const value=JSON.parse(storage.getItem(key)??'[]');
 if(!Array.isArray(value)||!value.every(e=>e&&typeof e.id==='string'&&typeof e.nonce==='string'&&
  Number.isSafeInteger(e.revision)&&e.revision>=0&&['answer','flag','move','submit'].includes(e.type)&&
  (e.type!=='answer'||e.choice===null||Number.isInteger(e.choice)&&e.choice>=0&&e.choice<4)&&
  (e.type!=='move'||Number.isInteger(e.index)&&e.index>=0&&e.index<10)))throw Error('Invalid pending exam edits');
 return value;
}
export function createExamWriter(storage:StoragePort,commit=examTransaction){
 let running:Promise<Session&Change>|undefined;
 async function drain(first:Command,clock:()=>number){
  for(;;){
   const edit=pending(storage)[0];
   const result=await commit(edit??first,clock);
   const queue=pending(storage);
   if(edit&&queue[0]?.nonce===edit.nonce){
    // A conflicting tab wins. Never apply the rest to a different question.
    if(result.stale||!result.active||queue.length===1)storage.removeItem(key);
    else storage.setItem(key,JSON.stringify(queue.slice(1)));
   }
   if(!pending(storage).length)return result;
  }
 }
 return (command:Command,clock:()=>number)=>{
  if('revision' in command){
   const queue=pending(storage),tail=queue.at(-1);
   if(!tail||tail.id===command.id&&tail.type!=='submit'){
    const revision=tail?tail.revision+1:command.revision;
    const edit={...command,revision,nonce:crypto.randomUUID()};
    storage.setItem(key,JSON.stringify([...queue,edit]));
   }
  }
  if(!running)running=drain(command,clock).finally(()=>{running=undefined});
  return running;
 };
}
let writer:ReturnType<typeof createExamWriter>|undefined;
export function writeExam(command:Command,clock:()=>number){
 writer??=createExamWriter(sessionStorage);
 return writer(command,clock);
}

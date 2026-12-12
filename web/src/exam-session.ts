import {paperById} from './exam-content.ts';
import type {Paper} from './exam-content.ts';

export const duration=600000;
export type Attempt={
 lastEdit?:string;id:string;set:string;digest:string;kind:'first'|'repeat'|'retry';parent?:string;
 timed:boolean;started:number;updated:number;revision:number;
 items:number[];answers:(number|null)[];flags:boolean[];index:number;
};
export type Report=Attempt&{
 reason:'submitted'|'expired';elapsed:number;correct:number;incorrect:number;unanswered:number;
};
export type Session={active?:Attempt;history:Report[]};
export type Command=
 | {type:'read'}
 | {type:'start';id:string;set:string;digest:string;timed:boolean;parent?:string}
 | {id:string;revision:number;nonce?:string;atIndex?:number;type:'answer';choice:number|null}
 | {id:string;revision:number;nonce?:string;atIndex?:number;type:'move';index:number}
 | {id:string;revision:number;nonce?:string;atIndex?:number;type:'flag'|'submit'};
export type Change={active?:Attempt;report?:Report;stale?:boolean};

const inRange=(v:number,length:number)=>Number.isInteger(v)&&v>=0&&v<length;
const validTime=(v:number)=>Number.isSafeInteger(v)&&v>=0&&v<=8.64e15;
export const deadline=(row:Attempt)=>row.timed?row.started+duration:Infinity;
export const secondsLeft=(row:Attempt,now:number)=>Math.max(0,Math.ceil((deadline(row)-Math.max(now,row.updated))/1000));
export function clock(seconds:number){
 return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
}

function validate(row:Attempt,set:Paper){
 const n=row.items.length;
 if(row.set!==set.id||row.digest!==set.digest||!row.id||!validTime(row.started)||!validTime(row.updated)||
   row.updated<row.started||row.updated>deadline(row)||!Number.isSafeInteger(row.revision)||row.revision<0||
   typeof row.timed!=='boolean'||!inRange(row.index,n)||row.answers.length!==n||row.flags.length!==n||
   !['first','repeat','retry'].includes(row.kind)||row.items.some((v,i)=>!inRange(v,set.questions.length)||(i>0&&v<=row.items[i-1]))||
   (row.kind==='retry'?(!row.parent||row.timed):n!==set.questions.length)||
   row.answers.some(a=>a!==null&&!inRange(a,4))||row.flags.some(v=>typeof v!=='boolean'))throw Error('Invalid practice record');
}

export function missed(row:Attempt,set:Paper){
 validate(row,set);
 return row.items.filter((n,i)=>{
  const q=set.questions[n],choice=row.answers[i];
  return choice===null||q.choices[choice]!==q.reading;
 });
}
function finish(row:Attempt,set:Paper,now:number):Change{
 const end=Math.min(deadline(row),now);
 const wrong=missed(row,set).length,unanswered=row.answers.filter(a=>a===null).length;
 return {report:{...row,updated:end,reason:now>=deadline(row)?'expired':'submitted',
  elapsed:end-row.started,correct:row.items.length-wrong,incorrect:wrong-unanswered,unanswered}};
}

// Executed against the latest persisted value inside a single write transaction.
// In particular, an overdue click cannot pass by beating the countdown callback.
export function transition(state:Session,command:Command,now:number):Change{
 if(!validTime(now))throw Error('Invalid clock');
 const row=state.active;
 if(!row){
  if(command.type!=='start')return {report:command.type==='read'?undefined:state.history.find(r=>r.id===command.id)};
  const set=paperById(command.set);
  if(!set||set.digest!==command.digest||!command.id||state.history.some(r=>r.id===command.id))throw Error('Invalid paper');
  const prior=state.history.find(r=>r.id===command.parent);
  if(command.parent&&!prior)throw Error('Unknown retry');
  const items=prior?missed(prior,set):set.questions.map((_,i)=>i);
  const active:Attempt={
   id:command.id,set:set.id,digest:set.digest,
   kind:prior?'retry':state.history.some(r=>r.set===set.id&&r.digest===set.digest)?'repeat':'first',
   parent:command.parent,started:now,updated:now,timed:!prior&&command.timed,
   revision:0,index:0,items,answers:items.map(()=>null),flags:items.map(()=>false)
  };
  validate(active,set);
  return {active};
 }
 const set=paperById(row.set);
 if(!set)throw Error('Unknown paper version');
 validate(row,set);
 const time=Math.max(row.updated,now);
 if(time>=deadline(row))return finish(row,set,time);
 if(command.type==='read')return {active:row};
 // The previous document may have committed immediately before reload,
 // without getting a chance to remove the pending edit.
 if('nonce' in command&&command.nonce&&command.nonce===row.lastEdit&&command.id===row.id&&
    command.revision+1===row.revision)return {active:row};
 if(command.type==='start'||command.id!==row.id||command.revision!==row.revision)return {active:row,stale:true};
 if(command.atIndex!==undefined&&command.atIndex!==row.index)return {active:row,stale:true};
 if(command.type==='submit')return finish(row,set,time);
 const next={...row,updated:time,revision:row.revision+1,lastEdit:command.nonce};
 if(command.type==='move')next.index=command.index;
 if(command.type==='answer')next.answers=row.answers.map((a,n)=>n===row.index?command.choice:a);
 if(command.type==='flag')next.flags=row.flags.map((v,n)=>n===row.index?!v:v);
 validate(next,set);
 return {active:next};
}

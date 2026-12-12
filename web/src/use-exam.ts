import {useCallback,useEffect,useRef,useState} from 'react';
import {detail} from './catalog-client.ts';
import type {Manifest} from './catalog.ts';
import {bindPaper} from './exam-content.ts';
import type {Bound,Paper} from './exam-content.ts';
import {deadline} from './exam-session.ts';
import type {Session,Command} from './exam-session.ts';
import {writeExam} from './exam-edits.ts';

// Observe elapsed foreground time as a floor if the system clock moves back.
// Absolute timestamps, including the original deadline, survive a reload.
function makeClock(){
 let wall=Date.now(),tick=performance.now();
 return ()=>{
  const current=performance.now();
  const elapsed=Math.floor(current-tick);
  wall=Math.max(Date.now(),wall+elapsed);
  tick+=elapsed;
  return wall;
 };
}
export function useExam(){
 const [now]=useState(makeClock);
 const [time,setTime]=useState(now);
 const [session,setSession]=useState<Session>();
 const [selected,show]=useState<string>();
 const [busy,setBusy]=useState(false),[failed,setFailed]=useState(false),[stale,setStale]=useState(false);
 const latest=useRef(0);
 const run=useCallback(async(command:Command)=>{
  const sequence=++latest.current;
  setBusy(true);
  try{
   const result=await writeExam(command,now);
   if(sequence!==latest.current)return;
   setSession(result);
   setTime(now());
   setFailed(false);setStale(!!result.stale);
   if(result.report)show(result.report.id);
   else if(result.active)show(undefined);
  }catch{setFailed(true)}
  finally{if(sequence===latest.current)setBusy(false)}
 },[now]);
 const active=session?.active;
 useEffect(()=>{
  const sync=()=>void run({type:'read'});
  sync();
  window.addEventListener('focus',sync);
  window.addEventListener('pageshow',sync);
  document.addEventListener('visibilitychange',sync);
  return ()=>{
   window.removeEventListener('focus',sync);
   window.removeEventListener('pageshow',sync);
   document.removeEventListener('visibilitychange',sync);
  };
 },[run]);
 useEffect(()=>{
  if(!active||failed)return;
  const update=()=>{
   const current=now();
   setTime(current);
   if(current>=deadline(active))void run({type:'read'});
  };
  update();
  const handle=window.setInterval(update,500);
  return ()=>window.clearInterval(handle);
 },[active,failed,now,run]);
 return {session,active,report:session?.history.find(row=>row.id===selected),time,busy,failed,stale,run,show};
}

export function usePaper(meta:Manifest,paper?:Paper){
 const [retry,setRetry]=useState(0);
 const [bound,setBound]=useState<{meta:Manifest;paper:Paper;rows?:Bound[]}>();
 useEffect(()=>{
  if(!paper)return;
  const controller=new AbortController();
  const {signal}=controller;
  bindPaper(meta,paper,id=>detail(meta,id,signal,'practice')).then(
   rows=>{if(!signal.aborted)setBound({meta,paper,rows})},
   ()=>{if(!signal.aborted)setBound({meta,paper})}
  );
  return ()=>controller.abort();
 },[meta,paper,retry]);
 const current=paper&&bound?.paper===paper&&bound.meta===meta?bound:undefined;
 return {rows:current?.rows,missing:!paper||!!current&&!current.rows,
  reload:()=>{setBound(undefined);setRetry(n=>n+1)}};
}

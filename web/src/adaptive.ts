import {cardKey,lastBinding} from './review.ts';
import type {StudyCard,StudySnapshot} from './review.ts';
import {validCheckpoint} from './learning-path.ts';
import type {Course,Checkpoint} from './learning-path.ts';
import {difficulty,studyProgress} from './study-progress.ts';

export type Probe={form:string;answer:string;choices:string[]};
export type Evidence={level:string;key:string;aliases:Partial<Record<string,string>>;proofs:string[][];questions:Probe[]};
export type Mastery='unseen'|'learning'|'weak'|'established'|'unverified';
export type Reason='due'|'difficult'|'missed'|'resume'|'new';
export type Word={
 id:number;form:string;reading:string;lesson:number;state:Mastery;
 card?:StudyCard;due?:number;missed:boolean;updated:number;
};
export type Suggestion=Word&{reason:Reason};
export type Plan=ReturnType<typeof dailyPlan>;

// The published index was built from exact permitted course pairs. Compare
// all 256 signature bits locally, without sending the review list to a server.
function verified(card:StudyCard,form:string,reading:string,proof:string,snapshot:string,now:number){
 const binding=lastBinding(card);
 if(card.form!==form||card.reading!==reading||binding.snapshot!==snapshot||binding.at>now||
    (card.reviews.at(-1)?.at??card.createdAt)>now)return false;
 const bytes=binding.signature.match(/../g);
 return !!bytes&&btoa(String.fromCharCode(...bytes.map(s=>parseInt(s,16))))===proof;
}

function mastery(card:StudyCard|undefined,missed:boolean,seen:boolean):Mastery{
 if(missed||card&&difficulty(card))return 'weak';
 const last=card?.reviews.slice(-3)??[];
 if(last.length===3&&last.every(r=>r.grade>=3)&&new Set(last.map(r=>new Date(r.at).toDateString())).size===3)return 'established';
 return seen||card?'learning':'unseen';
}

// Callers supply an immutable, replay-validated FSRS snapshot and a single
// local clock value. No random sampling, lookups or writes occur here.
export function dailyPlan(course:Course,checkpoints:ReadonlyMap<number,Checkpoint>,history:StudySnapshot,
 evidence:Evidence,goal:number,now:number){
 if(course.key!==evidence.key||course.level!==evidence.level||!Number.isInteger(goal)||goal<1||goal>999||
    !Number.isFinite(now)||evidence.proofs.length!==course.lessons.length)throw Error('Incompatible course');
 const byKey=new Map(history.schedule.map(s=>[s.card.key,s]));
 const words:Word[]=[],valid:StudyCard[]=[];
 const counts:Record<Mastery,number>={unseen:0,learning:0,weak:0,established:0,unverified:0};
 const due:Word[]=[],weak:Word[]=[],unfinished:Word[]=[],fresh:Word[]=[];
 const day=new Date(now);day.setHours(0,0,0,0);
 for(const lesson of course.lessons){
  const n=lesson.words.length,row=checkpoints.get(lesson.number),proofs=evidence.proofs[lesson.number-1];
  if(proofs?.length!==n||row&&(row.lesson!==lesson.number||!validCheckpoint(course,row)))throw Error('Invalid course records');
  const next=row&&row.step<2*n?row.step%n:-1;
  for(const [i,hit] of lesson.words.entries()){
   const reading=evidence.aliases[hit.id]??hit.reading;
   const scheduled=byKey.get(cardKey(hit.id,hit.form,reading)),candidate=scheduled?.card;
   const card=candidate&&verified(candidate,hit.form,reading,proofs[i],course.snapshot,now)?candidate:undefined;
   if(card)valid.push(card);
   // An unanswered position provides no evidence of a mistake. A best score
   // belongs to the whole lesson and cannot prove individual recall.
   const lastTwo=card?.reviews.slice(-2)??[];
   const missed=row?.answers[i]===false&&!(lastTwo.length===2&&lastTwo.every(r=>r.at>row.updated&&r.grade>=3));
   const seen=!!row&&(row.step>i||row.best!==null);
   const state=candidate&&!card?'unverified':mastery(card,missed,seen);
   const word:Word={id:hit.id,form:hit.form,reading,lesson:lesson.number,state,card,due:card?scheduled?.due:undefined,
    missed,updated:row?.updated??0};
   counts[state]++;words.push(word);
   if(state==='unverified')continue;
   if(word.due!==undefined&&word.due<=now)due.push(word);
   else if(state==='weak'&&(card?.reviews.at(-1)?.at??-1)<day.getTime())weak.push(word);
   else if(i===next)unfinished.push(word);
   else if(!row&&state==='unseen')fresh.push(word);
  }
 }
 const {current,prior}=studyProgress(valid,now);
 // The daily card target is shared across levels, like the Today panel.
 const reviewed=studyProgress(history.cards,now).today.cards;
 const limit=Math.min(20,Math.max(0,goal-reviewed));
 const pace:'steady'|'lighter'|'strong'=current.repeat<3?'steady':current.percent!<70?'lighter':current.percent!>=90?'strong':'steady';
 const newLimit=Math.ceil(limit*(pace==='lighter'?0.25:pace==='strong'?1:0.5));
 due.sort((a,b)=>a.due!-b.due!||a.id-b.id);
 const priority=(w:Word)=>w.card?difficulty(w.card):undefined;
 weak.sort((a,b)=>(priority(b)?.again??0)-(priority(a)?.again??0)||
  (priority(b)?.hard??0)-(priority(a)?.hard??0)||b.updated-a.updated||a.id-b.id);
 unfinished.sort((a,b)=>b.updated-a.updated||a.lesson-b.lesson);
 const items:Suggestion[]=[];
 function add(group:Word[],reason:Reason){
  for(const word of group){
   if(items.length>=limit)break;
   items.push({...word,reason:reason==='difficult'&&word.missed?'missed':reason});
  }
 }
 add(due,'due');add(weak,'difficult');add(unfinished,'resume');add(fresh.slice(0,newLimit),'new');
 return {items,counts,words,current,prior,reviewed,goal,pace,limit,newLimit,due:due.length};
}

export function placementResult(bands:readonly Evidence[],answers:readonly boolean[]){
 if(!bands.length||bands.some(b=>b.questions.length!==4)||answers.length>bands.length*4)throw Error('Invalid level check');
 for(let i=0;i<bands.length;i++){
  const band=bands[i],round=answers.slice(4*i,4*i+4);
  if(round.length<4)return {band,question:band.questions[round.length],index:round.length};
  const correct=round.filter(Boolean).length;
  if(correct<3||i===bands.length-1)return {band,correct};
 }
 throw Error('Invalid level check');
}

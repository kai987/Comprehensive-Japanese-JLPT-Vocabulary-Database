import {Rating} from 'ts-fsrs';
import type {StudyCard} from './review.ts';

export const goalKey='jlpt-study-goal-v1';
export function goalValue(value:string|null){
 if(!value||!/^\d{1,3}$/.test(value))return;
 const n=Number(value);
 if(n>0)return n;
}

export type Day={start:number;cards:number;attempts:number;repeat:number;recalled:number};
export type WeakWord={card:StudyCard;again:number;hard:number;count:number;last:number};

// A difficult rating can be recent even when an older card is not due.
// Two consecutive Good/Easy answers retire the extra practice suggestion.
export function difficulty(card:StudyCard):WeakWord|undefined{
 const rows=card.reviews,n=rows.length;
 if(!n||n>=2&&rows[n-1].grade>=Rating.Good&&rows[n-2].grade>=Rating.Good)return;
 let again=0,hard=0;
 const count=Math.min(n,5);
 for(let i=n-count;i<n;i++){
  if(rows[i].grade===Rating.Again)again++;
  if(rows[i].grade===Rating.Hard)hard++;
 }
 if(again||hard)return {card,again,hard,count,last:rows[n-1].at};
}

function period(days:Day[]){
 const repeat=days.reduce((sum,d)=>sum+d.repeat,0);
 const recalled=days.reduce((sum,d)=>sum+d.recalled,0);
 return {repeat,recalled,percent:repeat?Math.round(100*recalled/repeat):undefined};
}

export function studyProgress(cards:readonly StudyCard[],now:number){
 const today=new Date(now);
 // Build calendar boundaries in local time, including 23- and 25-hour days.
 const days:Day[]=Array.from({length:14},(_,i)=>({
  start:new Date(today.getFullYear(),today.getMonth(),today.getDate()-13+i).getTime(),
  cards:0,attempts:0,repeat:0,recalled:0
 }));
 const weak:WeakWord[]=[];
 let attempts=0;
 for(const card of cards){
  const rows=card.reviews;
  attempts+=rows.length;
  const word=difficulty(card);
  if(word)weak.push(word);
  // Validated histories are chronological. Count a card only once each day.
  let day=13,previous=-1;
  for(let i=rows.length-1;i>=0;i--){
   const row=rows[i];
   if(row.at>now)continue;
   if(row.at<days[0].start)break;
   while(day>0&&row.at<days[day].start)day--;
   const d=days[day];
   if(day!==previous)d.cards++;
   previous=day;
   d.attempts++;
   if(i>0){
    d.repeat++;
    if(row.grade!==Rating.Again)d.recalled++;
   }
  }
 }
 weak.sort((a,b)=>b.again-a.again||b.hard-a.hard||b.last-a.last||a.card.key.localeCompare(b.card.key));
 const week=days.slice(7);
 return {today:days[13],week,current:period(week),prior:period(days.slice(0,7)),attempts,weak};
}
export type Progress=ReturnType<typeof studyProgress>;

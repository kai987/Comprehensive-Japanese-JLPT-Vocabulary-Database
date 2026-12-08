import assert from 'node:assert/strict';
import {performance} from 'node:perf_hooks';
import {mkdirSync,writeFileSync} from 'node:fs';
import {dirname,resolve} from 'node:path';
import {arch,platform,release} from 'node:os';
import {backup,parseBackup,scheduleCards,dueCards,dueFromSchedule,createStudySession,appendReview,replay,cardKey} from '../web/src/review.ts';
const [output,...extra]=process.argv.slice(2);
if(!output||extra.length)throw new Error('Usage: node --experimental-strip-types benchmarks/study-scheduling.mjs OUTPUT_JSON');
const created=Date.parse('2025-01-01T00:00:00Z'),hash='a'.repeat(64),now=Date.parse('2035-01-01T00:00:00Z');
const base={key:cardKey(1,'甲','こう'),entryId:1,form:'甲',reading:'こう',createdAt:created,bindings:[{snapshot:hash,signature:hash,at:created,reason:'created'}],reviews:[]};
let history=base;for(let i=0;i<8;i++)history=appendReview(history,1+i%4,replay(history).due.getTime());
const median=values=>[...values].sort((a,b)=>a-b)[Math.floor(values.length/2)],rounded=ms=>Math.round(ms*100)/100;
const measurements=[];
for(const count of [250,1000,2000]){
 let cards=Array.from({length:count},(_,i)=>({...history,key:cardKey(i+1,'甲','こう'),entryId:i+1}));
 const session=createStudySession(async()=>cards),start=performance.now();await session.read();const coldLoadMs=performance.now()-start,samples=[];
 for(let run=0;run<5;run++){
  const index=run%cards.length;cards=[...cards];cards[index]=appendReview(cards[index],3,replay(cards[index]).due.getTime());
  let legacy,updated,oldMs,newMs;
  const oldPath=()=>{const t=performance.now();const validated=parseBackup(backup(cards));const due=dueCards(validated,now),schedule=scheduleCards(validated);oldMs=performance.now()-t;legacy={due,schedule}};
  const newPath=async()=>{const t=performance.now();updated=await session.read();dueFromSchedule(updated.schedule,now);newMs=performance.now()-t};
  if(run%2){await newPath();oldPath()}else{oldPath();await newPath()}
  assert.deepEqual(updated.schedule,legacy.schedule);assert.deepEqual(dueFromSchedule(updated.schedule,now),legacy.due);
  samples.push({run:run+1,order:run%2?'incremental-first':'legacy-first',legacyMs:oldMs,incrementalMs:newMs});
 }
 const oldMedian=median(samples.map(x=>x.legacyMs)),newMedian=median(samples.map(x=>x.incrementalMs));
 measurements.push({cards:count,initialEventsPerCard:8,singleCardChanges:5,coldLoadMs:rounded(coldLoadMs),samples,median:{legacyMs:rounded(oldMedian),incrementalMs:rounded(newMedian),reductionPercent:rounded((oldMedian-newMedian)/oldMedian*100)},schedulesAndDueOrderEqual:true});
}
const report={environment:{node:process.version,platform:platform(),architecture:arch(),osRelease:release()},scope:'Same-process Node function elapsed-time comparison of CPU-bound computation (performance.now, not process CPU accounting) with synthetic valid histories. Existing loadCards validation is represented by parseBackup (same record/replay, plus duplicate-key validation); old next and render replay complete schedules. The new panel-local session rereads injected raw records and reuses validated unchanged schedules. IndexedDB I/O, structured-clone transfer, DOM, and network are excluded. Browser correctness is separately checked by benchmarks/study-reliability.mjs.',measurements};
mkdirSync(dirname(resolve(output)),{recursive:true});
writeFileSync(output,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));

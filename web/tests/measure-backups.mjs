// Local benchmark. Use only generated records and report aggregates. No files
// are saved and timing variation cannot fail a correctness test.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import profiles from '../src/progress-courses.json' with {type:'json'};
import legacy from './fixtures/progress-v201.json' with {type:'json'};
import {initialCheckpoint} from '../src/learning-path.ts';
import {validateBook} from '../src/notebook.ts';
import {verifiedCourses,encodeProgress} from '../src/progress-format.ts';
import {createTransfer,defaultSelection,openTransfer} from '../src/transfer-records.ts';

const uid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const courses=await verifiedCourses(profiles);
const notebook={
 lists:[{name:'Sample',id:uid(0)}],
 words:Array.from({length:5000},(_,i)=>({
  id:uid(i+1),entryId:i+1,form:'例'+i,reading:'れい',levels:['N5'],
  snapshot:courses[0].snapshot,signature:'a'.repeat(64),lists:[uid(0)],
  note:'Sample '+i,senses:[{id:uid(10001+i),number:1,fingerprint:'b'.repeat(64),note:'Example'}]
 }))
};
const local={
 cards:legacy.review.cards,held:[],settings:{goal:'12'},notebook,courses:profiles,
 lessons:courses.flatMap(c=>c.lessons.map(l=>initialCheckpoint(c,l.number)))
};
const selection={...defaultSelection(),notebook:true,notes:true};
const password=randomUUID();
const samples={validateBook:[],verifyCourses:[],exportJSON:[],encrypt:[],decrypt:[]};
async function measure(name,run){
 const start=performance.now();
 const result=await run();
 samples[name].push(performance.now()-start);
 return result;
}
const warmups=2,runs=9;
for(let i=0;i<warmups+runs;i++){
 await measure('validateBook',()=>validateBook(notebook));
 await measure('verifyCourses',()=>verifiedCourses(profiles));
 await measure('exportJSON',()=>encodeProgress(local,courses,true));
 const file=await measure('encrypt',()=>createTransfer(local,courses,selection,password));
 const {records}=await measure('decrypt',()=>openTransfer(file,password));
 assert.equal(records.notebook.words.length,notebook.words.length);
 assert.equal(records.lessons.length,local.lessons.length);
 assert.deepEqual(records.cards,local.cards);
}
const medianMs=Object.fromEntries(Object.entries(samples).map(([name,times])=>{
 const sorted=times.slice(warmups).sort((a,b)=>a-b);
 return [name,Number(sorted[Math.floor(runs/2)].toFixed(2))];
}));
console.log(JSON.stringify({node:process.version,words:notebook.words.length,
 lessons:local.lessons.length,levels:courses.length,warmups,runs,medianMs},null,2));

import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';
import {itOccurrences,n1Occurrences,localClient,buildRegistry} from './registry.mjs';
const args=process.argv.slice(2),opts={};
for(let i=0;i<args.length;i+=2){if(!['--it-root','--n1-root','--catalog-dir','--output','--sources'].includes(args[i])||!args[i+1])throw Error('Invalid options');opts[args[i]]=resolve(args[i+1])}
for(const k of ['--it-root','--n1-root','--catalog-dir','--output','--sources'])if(!opts[k])throw Error('Missing '+k);
const lock=JSON.parse(await readFile(opts['--sources'],'utf8'));
const it=opts['--it-root'],n1=opts['--n1-root'];
const commit=root=>execFileSync('git',['-C',root,'rev-parse','HEAD'],{encoding:'utf8'}).trim();
const itCommit=commit(it),n1Commit=commit(n1);
if(itCommit!==lock.itCommit||n1Commit!==lock.n1Commit)throw Error('Source commit mismatch');
const initial=process.cwd();
let itRows,n1Rows,studySnapshotCommit;
try{
 process.chdir(it);
 const {buildStudyArchive}=await import(pathToFileURL(join(it,'scripts/learning-review.mjs')).href);
 itRows=itOccurrences(buildStudyArchive(it),true);
 process.chdir(n1);
 const {validateContent}=await import(pathToFileURL(join(n1,'scripts/validate-content.ts')).href);
 const {validateStudySnapshot,withItStudy}=await import(pathToFileURL(join(n1,'src/lib/itStudy.ts')).href);
 const study=validateStudySnapshot(JSON.parse(await readFile(join(n1,'src/data/it-study-snapshot.json'),'utf8')));
 studySnapshotCommit=study.sourceCommit;
 n1Rows=n1Occurrences(validateContent().lessons.map(x=>withItStudy(x,study)),true);
}finally{process.chdir(initial)}
if(!itRows.length||!n1Rows.length)throw Error('Empty project occurrence set');
const snapshot=await localClient(opts['--catalog-dir']).openSnapshot();
if(lock.dictionarySnapshot&&snapshot.metadata.snapshot!==lock.dictionarySnapshot)throw Error('Catalog snapshot mismatch');
const contexts=new Map(),records=[...itRows,...n1Rows].map(({context,...row})=>{
 const key=JSON.stringify([row.project,row.scope,row.date,row.id]);
 contexts.set(key,context);return row;
});
const r=await buildRegistry(records,snapshot,{itCommit,n1Commit,n1StudySnapshotCommit:studySnapshotCommit});
const out=opts['--output'];await mkdir(out,{recursive:true});
await writeFile(join(out,'registry.json'),JSON.stringify(r)+'\n',{flag:'wx'});
await writeFile(join(out,'summary.json'),JSON.stringify(r.summary,null,2)+'\n',{flag:'wx'});
const ambiguous=r.occurrences.filter(x=>x.status==='ambiguous').map(x=>({occurrenceKey:x.occurrenceKey,context:contexts.get(x.occurrenceKey)}));
await writeFile(join(out,'ambiguous-context.json'),JSON.stringify(ambiguous,null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify(r.summary,null,2));

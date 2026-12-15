// For standalone renderers only. The daily coordinator and N1 worker already
// own a verified IT tree and perform their own source-bound publication.
import {execFileSync} from 'node:child_process';
import {readFileSync, writeFileSync, mkdtempSync, rmSync} from 'node:fs';
import {homedir,tmpdir} from 'node:os';
import {join} from 'node:path';
import {library,dailyHistory} from './speech-library.mjs';
function publishedDaily(){
  const temp=mkdtempSync(join(tmpdir(),'morioki-sources-'));
  const repo='https://github.com/kai987/japan-it-ai-daily.git';
  const cache=join(homedir(),'.local/share/kai-daily/cache/japan-it-ai-daily');
  const run=(...args)=>execFileSync('git',args,{timeout:150000,cwd:temp,env:{...process.env,GIT_TERMINAL_PROMPT:'0'},stdio:['ignore','pipe','pipe']});
  try {
    run('clone','--quiet','--no-tags','--reference-if-able',cache,'--filter=blob:none','--no-checkout','--single-branch','--branch','main',repo,'.');
    run('restore','--source=HEAD','--worktree','--',':(glob)public/audio/japanese/*/*manifest.json');
    return dailyHistory(join(temp,'public/audio/japanese'));
  }finally{rmSync(temp,{recursive:true,force:true})}
}
const get=library({daily:publishedDaily});
const entries=JSON.parse(readFileSync(0,'utf8'));
const receipts={};
for(const [id,text] of entries){
  if(!/^(?:[a-f0-9]{16}|[a-f0-9]{64})$/.test(id)||typeof text!=='string') throw Error('Bad identity');
  const match=await get(text);
  if(!match)continue;
  const {bytes,...proof}=match;
  writeFileSync(join(process.argv[2],id+'.mp3'),bytes,{flag:'wx'});
  receipts[id]={...proof,text,bytes:bytes.length};
}
process.stdout.write(JSON.stringify(receipts));

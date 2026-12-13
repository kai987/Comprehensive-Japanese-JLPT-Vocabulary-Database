import {defineConfig} from 'vite';
import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';

// Emit the exact shell, including lazy chunks and the dictionary worker.
// The catalog is downloaded separately, only after explicit user action.
export default defineConfig({base:'./',worker:{format:'es'},plugins:[{
 name:'offline-shell',apply:'build',enforce:'post',
 // Vite rewrites preloads after generateBundle. Hash the final on-disk files.
 writeBundle(options,bundle){
  if(!options.dir)return;
  const directory=options.dir;
  const paths=['index.html','favicon.ico','favicon.svg','opencc-notices.txt','morioki.py',...Object.keys(bundle).filter(k=>k.startsWith('assets/')).sort()];
  const worker=readFileSync(new URL('./offline-worker.js',import.meta.url),'utf8');
  const hashes=Object.fromEntries(paths.map(path=>{
   const content=readFileSync(resolve(directory,path));
   return [path,createHash('sha256').update(content).digest('hex')];
  }));
  const revision=createHash('sha256').update(worker).update(JSON.stringify(hashes)).digest('hex').slice(0,20);
  writeFileSync(resolve(directory,'offline.js'),
   'const revision='+JSON.stringify(revision)+',shell='+JSON.stringify(paths)+';\nconst hashes='+JSON.stringify(hashes)+';\n'+worker);
 // Pages assembles the data separately. A local build with a sealed current
 // catalog should provide the same offline choices as the published site.

  const data=resolve(options.dir,'data');
  if(!existsSync(resolve(data,'catalog-integrity.json')))return;
  const meta=JSON.parse(readFileSync(resolve(data,'manifest.json'),'utf8'));
  if(meta.mode!=='public'||!meta.chineseSearchRevisions||!meta.englishSearch)return;
  execFileSync(process.env.PYTHON||(process.platform==='win32'?'python':'python3'),
   [resolve('../ci/offline_levels.py'),data,resolve(options.dir,'offline-levels')],{stdio:'inherit'});
 }
}]});

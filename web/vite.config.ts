import {defineConfig} from 'vite';
import {existsSync,readFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';

// Emit the exact shell, including lazy chunks and the dictionary worker.
// The catalog is downloaded separately, only after explicit user action.
export default defineConfig({base:'./',worker:{format:'es'},plugins:[{
 name:'offline-shell',apply:'build',enforce:'post',
 generateBundle(_,bundle){
  const paths=['index.html','favicon.ico','favicon.svg','opencc-notices.txt',...Object.keys(bundle).filter(k=>k.startsWith('assets/')).sort()];
  const worker=readFileSync(new URL('./offline-worker.js',import.meta.url),'utf8');
  const revision=createHash('sha256').update(worker).update(JSON.stringify(paths)).digest('hex').slice(0,20);
  this.emitFile({type:'asset',fileName:'offline.js',source:
   'const revision='+JSON.stringify(revision)+',shell='+JSON.stringify(paths)+';\n'+worker});
 },
 // Pages assembles the data separately. A local build with a sealed current
 // catalog should provide the same offline choices as the published site.
 writeBundle(options){
  if(!options.dir)return;
  const data=resolve(options.dir,'data');
  if(!existsSync(resolve(data,'catalog-integrity.json')))return;
  const meta=JSON.parse(readFileSync(resolve(data,'manifest.json'),'utf8'));
  if(meta.mode!=='public'||!meta.chineseSearchRevisions||!meta.englishSearch)return;
  execFileSync(process.env.PYTHON||(process.platform==='win32'?'python':'python3'),
   [resolve('../ci/offline_levels.py'),data,resolve(options.dir,'offline-levels')],{stdio:'inherit'});
 }
}]});

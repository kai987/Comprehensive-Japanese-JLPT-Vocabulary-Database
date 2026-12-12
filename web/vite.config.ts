import {defineConfig} from 'vite';
import {readFileSync} from 'node:fs';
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
 }
}]});

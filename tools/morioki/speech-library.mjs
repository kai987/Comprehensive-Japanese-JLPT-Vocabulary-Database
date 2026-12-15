import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { digest, download, findJlpt, validJlptPath } from './jlpt-catalog.mjs';

const dailyBase = 'https://pub-7561025e67be4103ac4bafb331864381.r2.dev/';
const n1Base = 'https://n1-audio-r2.kai987.workers.dev/';
const speaker = '396a746d-742f-4e43-b722-1182a7fab9af';
export const compatible = (voice, model) => voice?.name === 'morioki' && voice.style === 'ノーマル'
  && voice.styleId === 497929760 && voice.speakerUuid === speaker && model === '1.0.0';
const hash = /^[a-f0-9]{64}$/;
const names = ['manifest.json','interview-manifest.json'];
function pinned(name, paths) {
  const repo = 'https://github.com/kai987/' + name + '.git';
  const run = (...args) => execFileSync('git', args, {encoding:'utf8',timeout:60000,maxBuffer:128*1024*1024,env:{...process.env,GIT_TERMINAL_PROMPT:'0'}});
  const ref = run('ls-remote',repo,'refs/heads/main').split(/\s/)[0];
  if (!/^[a-f0-9]{40}$/.test(ref)) throw Error('Unresolved speech history');
  const local = join(process.env.HOME,'.local/share/kai-daily/cache',name);
  const has = existsSync(join(local,'.git')) && run('-C',local,'rev-parse','--verify','HEAD').trim()===ref;
  return Promise.all(paths.map(async p => JSON.parse(has ? run('-C',local,'show',ref+':'+p)
    : (await download('https://raw.githubusercontent.com/kai987/'+name+'/'+ref+'/'+p, 64*1024*1024)).toString())));
}
export function n1History(sources, manifest) {
  if (!sources.complete || !manifest.complete || !compatible(sources.voice,sources.modelVersion) ||
      sources.voice.speed!==1 || sources.voice.sampleRate!==44100 || sources.voice.codec!=='mp3-96k' ||
      !compatible(manifest.voice,manifest.modelVersion)) throw Error('Incompatible N1 recording catalogue');
  const out=new Map();
  for(const [id,c] of Object.entries(sources.clips)) {
    const m=manifest.clips[id];
    if (!m || c.sha256!==m.sha256 || c.bytes!==m.bytes || !hash.test(c.sha256) || !m.text) throw Error('Unbound N1 clip '+id);
    if(c.provider==='daily') continue;
    if(c.provider==='jlpt' && validJlptPath(m.text,c.path,c.sha256)) continue;
    if(c.provider!=='r2' || !/^[a-f0-9]{16}$/.test(id) || c.path!=='morioki-normal/'+id+'--'+c.sha256+'.mp3')
      throw Error('Invalid N1 path '+id);
    out.set(m.text,{provider:'n1',url:n1Base+c.path,sha256:c.sha256,bytes:c.bytes});
  }
  return out;
}
export async function publishedN1() {
  const [sources,manifest]=await pinned('Japanese-N1-Immersive-Sparring-Partner',['src/data/audio-sources.json','public/audio/manifest.json']);
  return n1History(sources,manifest);
}
export function dailyHistory(root, before='9999-12-31') {
  const out=new Map();
  for(const date of readdirSync(root).filter(d=>/^\d{4}-\d\d-\d\d$/.test(d)&&d<before).sort()) {
    for(const name of names) {
      const path=join(root,date,name);
      if (!existsSync(path)) continue;
      const m=JSON.parse(readFileSync(path));
      if (m.date!==date || !compatible(m.voice,m.voice.modelVersion) || m.format?.sampleRate!==44100 ||
        m.format?.channels!==1 || m.format?.bitrate!=='96k' || m.format?.container!=='mp3' || m.settings?.intonationScale!==1) continue;
      for(const row of [...m.items??[],...m.grammar??[],...m.interview??[],...m.review??[]]) {
        if(row.audioDate || row.studyKind==='review' || row.playback==='browser-tts')continue;
        for(const [field,text,speed] of [['word',row.reading||row.term,m.settings.wordSpeed],['example',row.exampleJa,m.settings.exampleSpeed],['audio',row.text,m.settings.speed]]) {
          const f=row[field], h=row[field+'Sha256'];
          if(!text||!f||speed!==1||out.has(text)||m.reuse?.[date+'/'+f])continue;
          if(!/^[\w-]+\.mp3$/.test(f)||!hash.test(h))throw Error('Invalid historical audio binding: '+date);
          out.set(text,{provider:'daily',sha256:h,url:dailyBase+'japanese/'+date+'/'+f.slice(0,-4)+'--'+h+'.mp3'});
        }
      }
    }
  }
  return out;
}
export function library({daily, n1=publishedN1, lookup=findJlpt, get=download}) {
  let history, independent;
  return async text=>{
    if(!text)throw Error('Empty utterance');
    const source=await lookup(text) || (history??=daily()).get(text) || (await (independent??=n1())).get(text);
    if(!source)return;
    const bytes=await get(source.url,8*1024*1024);
    if(digest(bytes)!==source.sha256 || (source.bytes && source.bytes!==bytes.length))throw Error('Reused audio integrity mismatch');
    const pcm=execFileSync('ffmpeg',['-v','error','-nostdin','-xerror','-f','mp3','-i','pipe:0','-f','s16le','-ac','1','-ar','44100','pipe:1'],
      {input:bytes,maxBuffer:64*1024*1024,timeout:30000});
    let sum=0;
    for(let i=0;i<pcm.length;i+=2)sum+=pcm.readInt16LE(i)**2;
    const rms=Math.sqrt(sum/(pcm.length/2))/32768;
    if(!(pcm.length/88200>=.12 && rms>=.0005))throw Error('Invalid reused audio');
    return {...source,bytes,duration:pcm.length/88200,rms};
  };
}

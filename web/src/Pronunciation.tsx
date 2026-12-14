import {useCallback,useEffect,useRef,useState} from 'react';
import './pronunciation.css';
import {useUi} from './ui-language.tsx';
import {requestAudio,supportsPlayback,type Rate} from './morioki.ts';
import {hostedAudio} from './hosted-audio.ts';

let activePlayer:(()=>void)|undefined;

type PlayState=
 | {phase:'loading'|'playing'|'pause';rate:Rate}
 | {phase:'error';rate:Rate;message:string};

const feedback={
 loading:{icon:'loading',label:'加载中'},
 playing:{icon:'stop',label:'正在播放'},
 pause:{icon:'stop',label:'跟读'},
 error:{icon:'retry',label:'重试'}
} as const;

const icons={
 play:<path fill="currentColor" stroke="none" d="M6 4.9a1.5 1.5 0 0 1 2.3-1.3l12 7.1a1.5 1.5 0 0 1 0 2.6l-12 7.1A1.5 1.5 0 0 1 6 19.1Z"/>,
 slow:<><path d="M3 15a8 8 0 0 1 16 0H3Zm15-4 2-2a2 2 0 0 1 2 2v2h-3M5 15v3h3l1-3m4 0 1 3h3v-3M3 15H1"/><path d="m7 8 4 4 4-4m-4 4v3"/></>,
 setup:<><path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/></>,
 loading:<path d="M21 12a9 9 0 1 1-9-9"/>,
 stop:<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" stroke="none"/>,
 retry:<path d="M3 4v6h6M4 10a8.5 8.5 0 1 1 1 7"/>
};
function ListenIcon({name}:{name:keyof typeof icons}){
 return <span className="listen-icon" aria-hidden="true">
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{icons[name]}</svg>
 </span>;
}

function Setup({local,toggle}:{local:boolean;toggle:()=>void}){
 const {t}=useUi();
 const origin=location.origin;
 const localSite=/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin);
 return <details className="voice-setup">
  <summary className="listen-control secondary" aria-label={t('设置本地语音')} title={t('设置本地语音')}>
   <ListenIcon name="setup"/><span className="setup-caption">{t('设置本地语音')}</span>
  </summary>
  <div className="voice-panel">
   <label><input type="checkbox" checked={local} onChange={toggle}/> {t('使用本机 AivisSpeech 播放')}</label>
   <ol>
    <li>{t('在此设备上启动 AivisSpeech，并安装以下语音模型。')} <a href="https://hub.aivis-project.com/aivm-models/baaae3c0-7b22-4605-8ba5-80c959b41a48" target="_blank" rel="noreferrer">morioki</a></li>
    <li><a href="./morioki.py" download="morioki.py">{t('下载本地播放助手')}</a> {t('在下载目录中运行以下命令（Python 3.10 以上）。')}
     <code dir="ltr">python3 morioki.py{localSite?' --origin '+origin:''}</code></li>
    <li>{t('保持终端开启，点击播放。若浏览器询问，请允许访问本地网络。按 Ctrl+C 可关闭助手。')}</li>
   </ol>
   <small>{t('本地模式或没有在线读音时，点击播放会连接本机助手。无需音频也可学习。')}</small>
  </div>
 </details>;
}

type Playback={reading:string;onPlayed?:()=>void;onAttempt?:()=>void;shadow?:boolean;record?:boolean;sentence?:boolean};
export function Listen({reading,onPlayed,onAttempt,shadow,record,sentence=false}:Playback){
 const {t}=useUi();
 const available=supportsPlayback();
 const current=useRef<AbortController|undefined>(undefined);
 const [state,setState]=useState<PlayState>();
 const [local,setLocal]=useState(()=>!sentence&&!navigator.onLine);
 const [mic,setMic]=useState(false);
 const [repeat,setRepeat]=useState(1),[pause,setPause]=useState(3);
 const status=state?.phase==='loading'?t(local?'正在合成…':'正在加载音频…'):
  state?.phase==='pause'?t('请跟读'):state?.phase==='playing'?t('正在播放'):'';

 const stop=useCallback(()=>{
  if(activePlayer===stop)activePlayer=undefined;
  current.current?.abort();
  current.current=undefined;
  setState(undefined);
 },[]);
 useEffect(()=>{
  stop();
  const hide=()=>{if(document.hidden)stop()};
  document.addEventListener('visibilitychange',hide);
  window.addEventListener('pagehide',stop);
  return ()=>{
   document.removeEventListener('visibilitychange',hide);
   window.removeEventListener('pagehide',stop);
   stop();
  };
 },[reading,stop]);

 async function play(rate:Rate){
  activePlayer?.();
  stop();
  activePlayer=stop;
  onAttempt?.();
  const controller=current.current=new AbortController();
  const {signal}=controller;
  const usingLocal=local&&!sentence;
  function fail(reason?:unknown){
   if(signal.aborted)return;
   stop();
   const code=reason instanceof Error?reason.message:'';
   setState({rate,phase:'error',message:code==='missing-model'?'请在 AivisSpeech 中安装 morioki 后重试。':
    code==='engine-offline'?'请启动 AivisSpeech 后重试。':sentence?'例句音频暂不可用，请重试或阅读原句。':
    '无法播放。请检查本地语音设置，或查看读音或原句。'});
  }
  setState({phase:'loading',rate});
  let timer=window.setTimeout(fail,30000);
  signal.addEventListener('abort',()=>window.clearTimeout(timer),{once:true});
  try{
   if(document.hidden){fail();return}
   const bytes=usingLocal?undefined:await hostedAudio(sentence?'sentence':'reading',reading,signal);
   if(signal.aborted)return;
   // An absent key differs from damaged media. Never send an example or a failed
   // integrity check to the helper. Only uncovered kana have a local fallback.
   if(!bytes&&sentence)throw Error('missing-example');
   let startClip:(ended:()=>void)=>void;
   if(bytes){
    const url=URL.createObjectURL(new Blob([bytes],{type:'audio/mpeg'}));
    const media=new Audio();
    signal.addEventListener('abort',()=>{
     media.onended=media.onerror=media.onplaying=null;
     media.pause();
     media.removeAttribute('src');
     media.load();
     URL.revokeObjectURL(url);
    },{once:true});
    media.onerror=()=>fail();
    media.onplaying=()=>{if(!signal.aborted)setState({phase:'playing',rate})};
    media.src=url;
    media.preservesPitch=true;
    media.defaultPlaybackRate=rate;
    media.playbackRate=rate;
    startClip=ended=>{
     media.onended=ended;
     media.currentTime=0;
     void media.play().catch(fail);
    };
   }else{
    setLocal(true);
    const audio=new AudioContext();
    signal.addEventListener('abort',()=>{void audio.close().catch(()=>{})},{once:true});
    const [,wav]=await Promise.all([audio.resume(),requestAudio(reading,rate,signal)]);
    if(signal.aborted)return;
    const clip=await audio.decodeAudioData(wav);
    startClip=ended=>{
     const source=audio.createBufferSource();
     source.buffer=clip;
     source.connect(audio.destination);
     source.onended=ended;
     source.start();
     setState({phase:'playing',rate});
    };
   }
   function start(left:number){
    if(signal.aborted)return;
    window.clearTimeout(timer);
    try{
     timer=window.setTimeout(fail,55000);
     startClip(()=>{
      if(signal.aborted)return;
      window.clearTimeout(timer);
      if(left>1){
       setState({phase:'pause',rate});
       timer=window.setTimeout(()=>start(left-1),pause*1000);
      }else{stop();onPlayed?.()}
     });
    }catch{fail()}
   }
   start(repeat);
  }catch(reason){fail(reason)}
 }
 return <div className="playback" data-delivery={local?'local':sentence?'r2':'pages'} data-audio-source={available?'morioki':'unavailable'}>
  {available?<div className="listen">
   <small className="speech-label">morioki · {t(local?'AivisSpeech 本地合成':'AivisSpeech 合成语音')}</small>
   {([1,.65] as const).map(rate=>{
    const base=t(rate!==1?'慢速播放':shadow||sentence?'播放整句':'播放读音');
    const selected=state?.rate===rate?state:undefined;
    const display=selected&&feedback[selected.phase];
    const busy=selected&&selected.phase!=='error';
    const action=busy?t('停止播放'):selected?t('重试')+' · '+base:base;
    return <button key={rate} type="button" className="listen-control secondary" disabled={mic}
     data-state={selected?.phase??'idle'} data-rate={rate} aria-label={action}
     title={selected?.phase==='error'?t(selected.message):busy?action:undefined}
     onClick={()=>busy?stop():void play(rate)}>
     <ListenIcon name={display?.icon??(rate===1?'play':'slow')}/>
     <span className="listen-caption" data-idle={base}>{display?t(display.label):base}</span>
    </button>;
   })}
   {!sentence&&<Setup local={local} toggle={()=>{stop();setLocal(!local)}}/>}
   {shadow&&<div className="repeat-controls">
    <label>{t('播放次数')} <select value={repeat} onChange={e=>{stop();setRepeat(Number(e.target.value))}}>
     {[1,2,3].map(n=><option key={n} value={n}>{n}×</option>)}
    </select></label>
    <label>{t('间隔秒数')} <select value={pause} disabled={repeat===1} onChange={e=>{stop();setPause(Number(e.target.value))}}>
     {[1,2,3,5,8].map(n=><option key={n}>{n}</option>)}
    </select></label>
   </div>}
   <span className="listen-announcement" role="status">{status}</span>
   {state?.phase==='error'&&<span className="listen-announcement" role="alert">{t(state.message)}</span>}
  </div>:<small>{t('此浏览器无法播放音频。可直接查看读音或原句。')}</small>}
  {record&&<Recorder key={reading} onMic={value=>{if(value)stop();setMic(value)}}/>}
 </div>;
}

function Recorder({onMic}:{onMic:(active:boolean)=>void}){
 const {t}=useUi();
 const [state,setState]=useState<'idle'|'waiting'|'recording'|'failed'>('idle');
 const [url,setUrl]=useState('');
 const active=useRef<MediaRecorder|undefined>(undefined),request=useRef(0);
 const timer=useRef<number|undefined>(undefined);
 const supported=typeof MediaRecorder!=='undefined'&&!!navigator.mediaDevices?.getUserMedia;
 function stop(){
  window.clearTimeout(timer.current);
  const recorder=active.current;
  if(!recorder)return;
  try{if(recorder.state!=='inactive')recorder.stop()}catch{/* Tracks are still released below. */}
  recorder.stream.getTracks().forEach(track=>track.stop());
 }
 function discard(){
  ++request.current;stop();active.current=undefined;setState('idle');setUrl('');onMic(false);
 }
 useEffect(()=>{
  const hide=()=>{if(document.hidden)discard()};
  window.addEventListener('pagehide',discard);
  document.addEventListener('visibilitychange',hide);
  return ()=>{
   window.removeEventListener('pagehide',discard);
   document.removeEventListener('visibilitychange',hide);
   ++request.current;stop();active.current=undefined;
  };
 },[]);
 useEffect(()=>()=>{if(url)URL.revokeObjectURL(url)},[url]);
 async function record(){
  const id=++request.current;
  onMic(true);setUrl('');setState('waiting');
  let stream:MediaStream|undefined;
  try{
   stream=await navigator.mediaDevices.getUserMedia({audio:true});
   if(id!==request.current){stream.getTracks().forEach(track=>track.stop());return}
   const recorder=new MediaRecorder(stream),parts:Blob[]=[];
   active.current=recorder;
   recorder.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};
   recorder.onerror=()=>{
    if(id===request.current){++request.current;stop();active.current=undefined;onMic(false);setState('failed')}
   };
   recorder.onstop=()=>{
    recorder.stream.getTracks().forEach(track=>track.stop());
    if(id!==request.current)return;
    window.clearTimeout(timer.current);active.current=undefined;onMic(false);
    if(!parts.length){setState('failed');return}
    setUrl(URL.createObjectURL(new Blob(parts,{type:recorder.mimeType||parts[0].type})));
    setState('idle');
   };
   recorder.start();setState('recording');
   timer.current=window.setTimeout(stop,6000);
  }catch{
   stream?.getTracks().forEach(track=>track.stop());
   if(id===request.current){active.current=undefined;onMic(false);setState('failed')}
  }
 }
 if(!supported)return <small>{t('此浏览器无法录音，可直接跟读。')}</small>;
 return <div className="recorder">
  <small>{t('最多录制六秒，仅在当前题目中回放，不上传。')}</small>
  <div className="recorder-actions">
   {state==='recording'?<button onClick={stop}>{t('停止录音')}</button>:
    <button className="secondary" disabled={state==='waiting'} onClick={()=>void record()}>{t(state==='waiting'?'等待麦克风授权…':'录制我的发音')}</button>}
   {(state==='waiting'||state==='recording')&&<button type="button" className="secondary" onClick={discard}>{t('取消录音')}</button>}
   {url&&<><audio controls controlsList="nodownload" src={url} aria-label={t('我的录音')}/><button className="secondary" onClick={()=>setUrl('')}>{t('删除录音')}</button></>}
  </div>
  {state==='failed'&&<small role="alert">{t('无法录音，请检查麦克风权限或直接跟读。')}</small>}
 </div>;
}

export function Pronunciation({reading}:{reading:string}){
 const {t}=useUi();
 return <div className="pronunciation">
  <Listen key={reading} reading={reading} record/>
  <small>{t('对照读音，自行比较发音。')}</small>
 </div>;
}

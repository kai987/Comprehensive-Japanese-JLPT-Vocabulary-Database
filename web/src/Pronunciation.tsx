import {useCallback,useEffect,useRef,useState} from 'react';
import './pronunciation.css';
import {useUi} from './ui-language.tsx';
import {requestAudio,supportsPlayback,type Rate} from './morioki.ts';
import {hostedAudio} from './hosted-audio.ts';

let activePlayer:(()=>void)|undefined;

function Setup({local,toggle}:{local:boolean;toggle:()=>void}){
 const {t}=useUi();
 const origin=location.origin;
 const localSite=/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin);
 return <details className="voice-setup">
  <summary>{t('设置本地语音')}</summary>
  <label><input type="checkbox" checked={local} onChange={toggle}/> {t('使用本机 AivisSpeech 播放')}</label>
  <ol>
   <li>{t('在此设备上启动 AivisSpeech，并安装以下语音模型。')} <a href="https://hub.aivis-project.com/aivm-models/baaae3c0-7b22-4605-8ba5-80c959b41a48" target="_blank" rel="noreferrer">morioki</a></li>
   <li><a href="./morioki.py" download="morioki.py">{t('下载本地播放助手')}</a> {t('在下载目录中运行以下命令（Python 3.10 以上）。')}
    <code dir="ltr">python3 morioki.py{localSite?' --origin '+origin:''}</code></li>
   <li>{t('保持终端开启，点击播放。若浏览器询问，请允许访问本地网络。按 Ctrl+C 可关闭助手。')}</li>
  </ol>
  <small>{t('本地模式或没有在线读音时，点击播放会连接本机助手。无需音频也可学习。')}</small>
 </details>;
}

type Playback={reading:string;onPlayed?:()=>void;onAttempt?:()=>void;shadow?:boolean;record?:boolean;sentence?:boolean};
export function Listen({reading,onPlayed,onAttempt,shadow,record,sentence=false}:Playback){
 const {t}=useUi();
 const available=supportsPlayback();
 const current=useRef<AbortController|undefined>(undefined);
 const [state,setState]=useState<'idle'|'loading'|'playing'|'pause'>('idle');
 const [error,setError]=useState('');
 const [local,setLocal]=useState(()=>!sentence&&!navigator.onLine);
 const [mic,setMic]=useState(false);
 const [repeat,setRepeat]=useState(1),[pause,setPause]=useState(3);
 const busy=state!=='idle';

 const stop=useCallback(()=>{
  if(activePlayer===stop)activePlayer=undefined;
  current.current?.abort();
  current.current=undefined;
  setState('idle');setError('');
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
   setError(code==='missing-model'?'请在 AivisSpeech 中安装 morioki 后重试。':
    code==='engine-offline'?'请启动 AivisSpeech 后重试。':sentence?'例句音频暂不可用，请重试或阅读原句。':
    '无法播放。请检查本地语音设置，或查看读音或原句。');
  }
  setState('loading');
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
     media.onended=media.onerror=null;
     media.pause();
     media.removeAttribute('src');
     media.load();
     URL.revokeObjectURL(url);
    },{once:true});
    media.onerror=()=>fail();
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
    };
   }
   function start(left:number){
    if(signal.aborted)return;
    window.clearTimeout(timer);
    try{
     setState('playing');
     timer=window.setTimeout(fail,55000);
     startClip(()=>{
      if(signal.aborted)return;
      window.clearTimeout(timer);
      if(left>1){
       setState('pause');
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
   <button type="button" disabled={mic} className="secondary" onClick={()=>void play(1)}>{t(shadow||sentence?'播放整句':'播放读音')}</button>
   <button type="button" disabled={mic} className="secondary" onClick={()=>void play(.65)}>{t('慢速播放')}</button>
   {busy&&<button type="button" className="secondary" onClick={stop}>{t('停止播放')}</button>}
   {!sentence&&<Setup local={local} toggle={()=>{stop();setLocal(!local)}}/>}
   {shadow&&<div className="repeat-controls">
    <label>{t('播放次数')} <select value={repeat} onChange={e=>{stop();setRepeat(Number(e.target.value))}}>
     {[1,2,3].map(n=><option key={n} value={n}>{n}×</option>)}
    </select></label>
    <label>{t('间隔秒数')} <select value={pause} disabled={repeat===1} onChange={e=>{stop();setPause(Number(e.target.value))}}>
     {[1,2,3,5,8].map(n=><option key={n}>{n}</option>)}
    </select></label>
   </div>}
   <span role="status">{state==='loading'?t(local?'正在合成…':'正在加载音频…'):state==='pause'?t('请跟读'):state==='playing'?t('正在播放'):''}</span>
   {error&&<span role="alert">{t(error)}</span>}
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

import {useCallback,useEffect,useRef,useState} from 'react';
import './pronunciation.css';
import {useUi} from './ui-language.tsx';

function localVoice(){
 try{
  const synth=window.speechSynthesis;
  if(!synth||!window.SpeechSynthesisUtterance)return;
  const voices=synth.getVoices().filter(v=>v.localService===true&&/^ja(?:-|_|$)/i.test(v.lang));
  return voices.find(v=>v.default)??voices[0];
 }catch{return undefined}
}
export function useJapaneseVoice(){
 const [available,setAvailable]=useState(()=>!!localVoice());
 useEffect(()=>{
  const synth=window.speechSynthesis;
  if(!synth?.addEventListener)return;
  const refresh=()=>setAvailable(!!localVoice());
  synth.addEventListener('voiceschanged',refresh);
  refresh();
  return ()=>synth.removeEventListener('voiceschanged',refresh);
 },[]);
 return available;
}

type Playback={reading:string;onPlayed?:()=>void;onAttempt?:()=>void;shadow?:boolean;record?:boolean};
export function Listen({reading,onPlayed,onAttempt,shadow,record}:Playback){
 const {t}=useUi();
 const available=useJapaneseVoice();
 const current=useRef<SpeechSynthesisUtterance|undefined>(undefined);
 const timer=useRef<number|undefined>(undefined);
 const [state,setState]=useState<'idle'|'playing'|'pause'|'failed'>('idle');
 const [mic,setMic]=useState(false);
 const [repeat,setRepeat]=useState(1),[pause,setPause]=useState(3);
 const busy=state==='playing'||state==='pause';

 // A cancelled utterance may still deliver an end event. Invalidate it before
 // cancelling so it cannot unlock an answer or start another repetition.
 const stop=useCallback(()=>{
  window.clearTimeout(timer.current);
  if(current.current){
   current.current=undefined;
   try{window.speechSynthesis.cancel()}catch{/* The engine may have disappeared. */}
  }
  setState('idle');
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
 },[reading,available,stop]);

 function play(rate:number,left:number){
  stop();
  onAttempt?.();
  function fail(){stop();setState('failed')}
  try{
   const voice=localVoice();
   if(!voice||document.hidden){fail();return}
   const sound=new SpeechSynthesisUtterance(reading);
   sound.lang=voice.lang;sound.voice=voice;sound.rate=rate;
   current.current=sound;
   sound.onend=()=>{
    if(current.current!==sound)return;
    current.current=undefined;
    window.clearTimeout(timer.current);
    if(left>1){
     setState('pause');
     timer.current=window.setTimeout(()=>play(rate,left-1),pause*1000);
    }else{setState('idle');onPlayed?.()}
   };
   sound.onerror=()=>{if(current.current===sound)fail()};
   setState('playing');
   timer.current=window.setTimeout(()=>{if(current.current===sound)fail()},30000);
   window.speechSynthesis.speak(sound);
  }catch{fail()}
 }
 return <div className="playback" data-audio-source={available?'device-tts':'unavailable'}>
  {available?<div className="listen">
   <small className="speech-label">{t('设备合成语音')}</small>
   <button type="button" disabled={mic} className="secondary" onClick={()=>play(1,repeat)}>{t(shadow?'播放整句':'播放读音')}</button>
   <button type="button" disabled={mic} className="secondary" onClick={()=>play(.65,repeat)}>{t('慢速播放')}</button>
   {busy&&<button type="button" className="secondary" onClick={stop}>{t('停止播放')}</button>}
   {shadow&&<div className="repeat-controls">
    <label>{t('播放次数')} <select value={repeat} onChange={e=>{stop();setRepeat(Number(e.target.value))}}>
     {[1,2,3].map(n=><option key={n} value={n}>{n}×</option>)}
    </select></label>
    <label>{t('间隔秒数')} <select value={pause} disabled={repeat===1} onChange={e=>{stop();setPause(Number(e.target.value))}}>
     {[1,2,3,5,8].map(n=><option key={n}>{n}</option>)}
    </select></label>
   </div>}
   <span role="status">{state==='pause'?t('请跟读'):state==='playing'?t('正在播放'):''}</span>
   {state==='failed'&&<span role="alert">{t('播放失败，请重试或改用朗读练习。')}</span>}
  </div>:<small>{t('未检测到设备上的日语语音。可安装日语语音后重试。')}</small>}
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

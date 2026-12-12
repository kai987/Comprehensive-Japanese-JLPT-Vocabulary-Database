import {useEffect,useRef,useState} from 'react';
import {useUi} from './ui-language.tsx';

function localVoice(){
 const synth=window.speechSynthesis;
 if(!synth||!window.SpeechSynthesisUtterance)return;
 const voices=synth.getVoices().filter(voice=>voice.localService&&/^ja(?:-|_|$)/i.test(voice.lang));
 return voices.find(v=>v.default)??voices[0];
}
export function useJapaneseVoice(){
 const [available,setAvailable]=useState(()=>!!localVoice());
 useEffect(()=>{
  const synth=window.speechSynthesis;
  if(!synth)return;
  const refresh=()=>setAvailable(!!localVoice());
  synth.addEventListener('voiceschanged',refresh);
  refresh();
  return ()=>synth.removeEventListener('voiceschanged',refresh);
 },[]);
 return available;
}

export function Listen({reading,onPlayed}:{reading:string;onPlayed?:()=>void}){
 const {t}=useUi();
 const available=useJapaneseVoice();
 const current=useRef<SpeechSynthesisUtterance|undefined>(undefined);
 const [failed,setFailed]=useState(false);
 function play(rate:number){
  try{
   const synth=window.speechSynthesis,voice=localVoice();
   if(!voice){setFailed(true);return}
   const sound=new SpeechSynthesisUtterance(reading);
   sound.lang=voice.lang;sound.voice=voice;sound.rate=rate;
   current.current=sound;
   synth.cancel();
   sound.onend=()=>{if(current.current===sound){current.current=undefined;onPlayed?.()}};
   sound.onerror=()=>{if(current.current===sound){current.current=undefined;setFailed(true)}};
   setFailed(false);synth.speak(sound);
  }catch{setFailed(true)}
 }
 useEffect(()=>()=>{if(current.current){current.current=undefined;window.speechSynthesis.cancel()}},[reading]);
 return available?<div className="listen">
  <button className="secondary" onClick={()=>play(1)}>{t('播放读音')}</button>
  <button className="secondary" onClick={()=>play(.65)}>{t('慢速播放')}</button>
  {failed&&<span role="alert">{t('播放失败，请重试或改用朗读练习。')}</span>}
 </div>:<small>{t('未检测到设备上的日语语音。可安装日语语音后重试。')}</small>;
}

function Recorder(){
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
  if(recorder.state!=='inactive')recorder.stop();
  recorder.stream.getTracks().forEach(track=>track.stop());
 }
 useEffect(()=>{
  const hide=()=>{
   if(document.hidden){
    ++request.current;stop();active.current=undefined;setState('idle');setUrl('');
   }
  };
  document.addEventListener('visibilitychange',hide);
  return ()=>{document.removeEventListener('visibilitychange',hide);++request.current;stop();active.current=undefined};
 },[]);
 useEffect(()=>()=>{if(url)URL.revokeObjectURL(url)},[url]);
 async function record(){
  const id=++request.current;
  setUrl('');setState('waiting');
  let stream:MediaStream|undefined;
  try{
   stream=await navigator.mediaDevices.getUserMedia({audio:true});
   if(id!==request.current){stream.getTracks().forEach(track=>track.stop());return}
   const recorder=new MediaRecorder(stream),parts:Blob[]=[];
   active.current=recorder;
   recorder.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};
   recorder.onerror=()=>{
    if(id===request.current){++request.current;stop();active.current=undefined;setState('failed')}
   };
   recorder.onstop=()=>{
    recorder.stream.getTracks().forEach(track=>track.stop());
    if(id!==request.current)return;
    window.clearTimeout(timer.current);active.current=undefined;
    if(!parts.length){setState('failed');return}
    setUrl(URL.createObjectURL(new Blob(parts,{type:recorder.mimeType||parts[0].type})));
    setState('idle');
   };
   recorder.start();setState('recording');
   timer.current=window.setTimeout(stop,6000);
  }catch{
   stream?.getTracks().forEach(track=>track.stop());
   if(id===request.current){active.current=undefined;setState('failed')}
  }
 }
 if(!supported)return <small>{t('此浏览器无法录音，可直接跟读。')}</small>;
 return <div className="recorder">
  <small>{t('最多录制六秒，仅在当前题目中回放，不上传。')}</small>
  <div className="recorder-actions">
   {state==='recording'?<button onClick={stop}>{t('停止录音')}</button>:
    <button className="secondary" disabled={state==='waiting'} onClick={()=>void record()}>{t(state==='waiting'?'等待麦克风授权…':'录制我的发音')}</button>}
   {url&&<><audio controls src={url} aria-label={t('我的录音')}/><button className="secondary" onClick={()=>setUrl('')}>{t('删除录音')}</button></>}
  </div>
  {state==='failed'&&<small role="alert">{t('无法录音，请检查麦克风权限或直接跟读。')}</small>}
 </div>;
}

export function Pronunciation({reading}:{reading:string}){
 const {t}=useUi();
 return <div className="pronunciation">
  <Listen reading={reading}/>
  <Recorder key={reading}/>
  <small>{t('对照读音，自行比较发音。')}</small>
 </div>;
}

import {useUi} from './ui-language.tsx';
import {useState} from 'react';
import type {Entry} from './catalog.ts';
import {pitchLevels,pitchInScope} from '../public/sdk/v1/client.mjs';
import {pitchForPair,pitchType} from './pitch-accent.ts';
import type {PitchPattern} from './pitch-accent.ts';

function Contour({pattern,accent,practice}:{pattern:PitchPattern;accent:number;practice:boolean}){
 const [beat,setBeat]=useState(-1);
 const {t}=useUi();
 const levels=pitchLevels(pattern.morae.length,accent),step=36,width=(levels.length-1)*step+40;
 const y=(value:string)=>value==='H'?14:42;
 const reading=pattern.morae.join(''),name=t(pitchType(accent,pattern.morae.length));
 return <div className="pitch-contour" data-pitch-accent={accent}>
  <span className="pitch-number">[{accent}] <span>{name}</span></span>
  <svg viewBox={`0 0 ${width} 76`} width={width} height="76" role="img" aria-label={`${reading}，${accent} ${t("型，")}${name}，${levels.slice(0,-1).map(v=>v==='H'?t("高"):t("低")).join('、')}${t("，后续拍")} ${levels.at(-1)==='H'?t("高"):t("低")}`}>
   <polyline points={levels.slice(0,-1).map((v,i)=>`${20+i*step},${y(v)}`).join(' ')} fill="none" className="pitch-line"/>
   <line x1={20+(levels.length-2)*step} y1={y(levels.at(-2)!)} x2={20+(levels.length-1)*step} y2={y(levels.at(-1)!)} className="pitch-follow-line"/>
   {levels.map((v,i)=><g key={i}>
    <circle cx={20+i*step} cy={y(v)} r={i===beat?7:i===levels.length-1?3:4} className={i===levels.length-1?'pitch-follow-dot':'pitch-dot'}/>
    <text x={20+i*step} y="68" textAnchor="middle" lang="ja" className={i===levels.length-1?'pitch-follow-text':''}>{i<pattern.morae.length?pattern.morae[i]:'＋'}</text>
   </g>)}
  </svg>
  {practice&&<button className="secondary" onClick={()=>setBeat((beat+1)%pattern.morae.length)}>
   {t('逐拍查看')} <span aria-live="polite">{beat>=0&&<>{beat+1} · <span lang="ja">{pattern.morae[beat]}</span> · {t(levels[beat]==='H'?'高':'低')}</>}</span>
  </button>}
 </div>;
}

export function PitchAccent({entry,practice=false}:{entry:Entry;practice?:boolean}){
 const {t}=useUi();
 const actual=new Set(entry.forms.length?entry.forms:entry.readings);
 const pairs=(entry.pairs??[]).filter(p=>actual.has(p.form));
 const patterns=entry.pitchAccents??[];
 const [chosen,setChosen]=useState(()=>{
  const p=pairs.find(p=>pitchForPair(patterns,p).length)??pairs[0];
  return p?JSON.stringify([p.form,p.reading]):'';
 });
 if(!pitchInScope(entry)||entry.pitchAccentStatus==='out_of_scope')return null;
 const pair=pairs.find(p=>JSON.stringify([p.form,p.reading])===chosen)??pairs[0];
 const shown=pair?pitchForPair(patterns,pair):[];
 const source=entry.pitchAccentSources?.[0];
 const status=entry.pitchAccentStatus;
 return <section className="pitch-section" aria-label={t("日语音调")} data-pitch-source="dictionary" data-pitch-status={status??'unsupported'}>
  <div className="pitch-heading"><h3>{t("音调")} {t('音调')!=='アクセント'&&<span lang="ja">アクセント</span>}</h3><span className="tag">{t("辞书形")} · UniDic</span></div>
  {pairs.length>1&&<label className="pitch-pair-label">{t("表记与读音")}
   <select aria-label={t("音调的表记与读音")} value={pair?JSON.stringify([pair.form,pair.reading]):''} onChange={e=>setChosen(e.target.value)}>
    {pairs.map(p=><option key={JSON.stringify([p.form,p.reading])} value={JSON.stringify([p.form,p.reading])}>{p.form} · {p.reading}{pitchForPair(patterns,p).length?'':t(" · 未收录")}</option>)}
   </select>
  </label>}
  {status==='error'?<p className="muted" role="status">{t("音调资料暂时加载失败，请刷新重试。释义与例句仍可阅读。")}</p>:
   status==='unsupported'||!status?<p className="muted">{t("当前数据快照尚未启用音调资料。")}</p>:
   !shown.length?<p className="muted" data-pitch-missing>{t("此表记与读音暂无可确认的辞书形音调。")}</p>:
   <div className="pitch-patterns">{shown.map((p,index)=><div className="pitch-pattern" key={JSON.stringify([p.lemmaId,p.pos,p.accentTypes,p.pronunciation])} data-pitch-pattern>
    <p className="pitch-context" lang="ja">{p.form}〈{p.reading}〉<span>{p.pos.filter(x=>x!=='*').join('・')}{shown.length>1?` · 候选 ${index+1}`:''}</span></p>
    {shown.length>1&&<p className="muted pitch-lemma" lang="ja">{t("UniDic 见出し：")}{p.lemma}</p>}
    <div className="pitch-variants">{p.accentTypes.map(accent=><Contour practice={practice} key={accent} pattern={p} accent={accent}/>)}</div>
   </div>)}</div>}
  {shown.length>0&&<p className="pitch-help">{t("数字表示从第几拍之后降低；0 表示无下降。小假名与前一假名合为一拍，促音、拨音和长音各占一拍。“＋”表示后续一拍的示意。")}</p>}
  {source&&<details className="pitch-source"><summary>UniDic {source.version} {t("· 来源与读法说明")}</summary>
   <p>{t("这里显示来源记录的辞书形音调。多个型按来源顺序保留；同形同音的词性候选分别显示，未人工逐义项判定。词在句中、活用后或组成复合词时，音调可能改变。")}</p>
   <p><a href={source.url} target="_blank" rel="noreferrer">{source.name} {source.version}</a> · <a href={source.licenseUrl} target="_blank" rel="noreferrer">{source.license}</a></p>
   <p>{source.attribution}</p>
   <details><summary>{t("完整许可文本")}</summary><pre>{source.licenseText}</pre></details>
  </details>}
 </section>;
}

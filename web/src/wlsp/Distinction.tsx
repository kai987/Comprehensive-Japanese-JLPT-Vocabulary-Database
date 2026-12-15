import type {Finding} from '../context-search.ts';
import {useUi} from '../ui-language.tsx';
import {partLabels} from '../jmdict-labels.ts';

// Original usage cues keyed to verified spellings, never used for ranking or grading.
const cues:[string,string,string][]=[
 ['特徴','特長','「特徴」可以是中性特征；「特長」突出值得肯定的优点。'],
 ['友達','友人','「友達」常用于日常对话；「友人」语气较正式。'],
 ['転居','引っ越し','「転居」常见于正式通知；「引っ越し」是日常说搬家的常用词。'],
 ['出発','発車','「出発」可用于人或交通工具；「発車」特指车辆开出。'],
 ['予習','復習','「予習」在课前准备；「復習」在学过之后回顾。'],
 ['練習','実習','「練習」侧重反复练习技能；「実習」侧重把所学用于实际操作。'],
 ['旅','旅行','「旅」常强调旅途体验；「旅行」也常指有计划的出行。'],
 ['長所','短所','「長所」指值得肯定的方面；「短所」指不足之处。']
];

function glosses(f:Finding){
 return [...new Set(f.sense.glosses.filter(g=>g.lang==='eng').map(g=>g.text))];
}
export function Distinction({left,right,topic}:{left:Finding;right:Finding;topic?:boolean}){
 const {t}=useUi();
 const forms=[left.pair.form,right.pair.form];
 const cue=topic&&cues.find(([a,b])=>forms.includes(a)&&forms.includes(b))?.[2];
 const l=glosses(left),r=glosses(right);
 const shared=l.filter(g=>r.includes(g));
 return <section className="distinction">
  <strong>{t('用法辨析')}</strong>
  {cue&&<p>{t(cue)} <small>{t('项目提示 · 未人工审校')}</small></p>}
  {shared.length>0&&<p>{t('共同英文释义')} · <span lang="en">{shared.join(' · ')}</span></p>}
  {[left,right].map((f,i)=>{
   const rest=(i?r:l).filter(g=>!shared.includes(g));
   return <p key={i}><b lang="ja">{f.pair.form}</b> · {f.sense.pos.map(p=>partLabels[p]?t(partLabels[p]):p).join(' / ')}
    {rest.length>0&&<> · <span lang="en">{rest.join(' · ')}</span></>}</p>;
  })}
  <small>{t('对照下方的词性、限定和例句。同类词不一定能互换。')}</small>
 </section>;
}

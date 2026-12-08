import {useState} from 'react';
import type {Entry} from './catalog.ts';
import type {JapaneseDefinition} from './japanese-definitions.ts';
import {japaneseReviewLabel} from './japanese-definitions.ts';
import {learningExampleTranslation} from './japanese-learning.ts';
import type {JapaneseLearningNote} from './japanese-learning.ts';

export function JapaneseText({definition:d,entry,learning}:{definition:JapaneseDefinition;entry:Entry;learning?:JapaneseLearningNote}){
 const source=entry.japaneseSources?.find(s=>s.id===d.source);
 return <div className="japanese-definition" data-japanese-definition data-definition-key={d.key} data-japanese-status={d.status}>
  <p lang="ja" className="ja-definition">{d.text}</p>
  <small>{japaneseReviewLabel(d)}{source&&<> · <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a></>}{d.sourceSense&&d.status!=='supplement'&&' · 来源义项 '+d.sourceSense}</small>
  {(learning?d.examples:d.examples.slice(0,2)).map((text,i)=>{
   const translation=learningExampleTranslation(learning,d,i);
   return <div className="example" key={i}><div lang="ja">{text}</div>{translation&&<p lang="zh" data-learning-example-translation>{translation}</p>}<small>{d.status==='supplement'?'项目原创例句':'来源例句'}{translation&&' · 中文译文为 AI 辅助学习补充，未审校'}</small></div>;
  })}
 </div>;
}
export function JapaneseLearning({note,entry,language}:{note:JapaneseLearningNote;entry:Entry;language:'ja'|'zh'}){
 const source=entry.japaneseSources?.find(s=>s.id==='jmdict_ja_supplement');
 return <section className="japanese-learning" data-japanese-learning data-learning-sense={note.sense}>
  <small>项目原创学习补充 · AI辅助 · 未审校{source&&<> · <a href={source.url} target="_blank" rel="noreferrer">项目署名</a> · <a href={source.licenseUrl} target="_blank" rel="noreferrer">CC BY-SA 4.0</a></>}</small>
  <p className="zh" lang="zh" data-learning-explanation>{note.explanationZh}</p>
  {language==='zh'&&note.exampleTranslations.map((example,i)=><div className="example" key={i}><div lang="ja">{example.ja}</div><p lang="zh" data-learning-example-translation>{example.zh}</p><small>项目原创例句 · 中文译文为 AI 辅助学习补充，未审校</small></div>)}
  <details data-learning-usage><summary>用法、搭配与辨析</summary>
   <p lang="zh">{note.usageZh}</p>
   <h4>搭配</h4><ul>{note.collocations.map((pair,i)=><li key={i}><span lang="ja">{pair.ja}</span> · <span lang="zh">{pair.zh}</span></li>)}</ul>
   <h4>辨析</h4><p lang="zh">{note.distinctionZh}</p>
  </details>
 </section>;
}
export function JapaneseReferences({entry}:{entry:Entry}){
 const rows=(entry.japaneseDefinitions??[]).filter(d=>d.status==='reference'||d.status==='candidate');
 if(!rows.length)return null;
 return <section className="japanese-references" aria-label="日文辞典参考">
  <h3 className="section-title">日文辞典参考</h3>
  <p className="muted">以下来源与当前词条的表记、读音及词性相符；其义项划分与 JMdict 不同，匹配结果仍待审校。</p>
  {(['reference','candidate'] as const).map(status=>{
   const group=rows.filter(row=>row.status===status);
   return group.length?<JapaneseReferenceGroup key={status} entry={entry} status={status} rows={group}/>:null;
  })}
 </section>;
}
function JapaneseReferenceGroup({entry,status,rows}:{entry:Entry;status:'reference'|'candidate';rows:JapaneseDefinition[]}){
 const [expanded,setExpanded]=useState(false);
 const label=status==='reference'?'来源参考 · 尚未对应义项':'义项候选 · 待审校';
 return <details data-japanese-group={status}>
  <summary>{label}（{rows.length} 条）</summary>
  {(expanded?rows:rows.slice(0,12)).map(d=><article className="japanese-reference" key={d.key} data-japanese-reference>
   <JapaneseText definition={d} entry={entry}/>
   <small lang="ja">{d.pairs.map(p=>p.form+'（'+p.reading+'）').join('・')}</small>
   {d.candidates?.length?<p className="source">候选对应：{d.candidates.map(c=>'JMdict 义项 '+c.sense).join('、')}。尚未确认对应关系。</p>:null}
  </article>)}
  {rows.length>12&&<button type="button" className="secondary" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?'收起其余来源':'显示其余 '+(rows.length-12)+' 条来源'}</button>}
 </details>;
}
export function JapaneseAttribution({entry}:{entry:Entry}){
 if(!entry.japaneseSources?.length)return null;
 return <details className="japanese-attribution"><summary>日文来源与使用许可</summary>
  {entry.japaneseSources.map(s=><section key={s.id}><p><a href={s.url} target="_blank" rel="noreferrer">{s.name}</a> · {s.version}</p><p>{s.attribution}</p><p><a href={s.licenseUrl} target="_blank" rel="noreferrer">{s.license}</a> · {s.modifications}</p><details><summary>许可说明</summary><pre>{s.licenseText}</pre></details></section>)}
 </details>;
}

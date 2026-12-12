import {useUi} from './ui-language.tsx';
import {useState} from 'react';
import type {ReactNode} from 'react';
import type {Entry} from './catalog.ts';
import type {JapaneseDefinition} from './japanese-definitions.ts';
import {japaneseReviewLabel} from './japanese-definitions.ts';
import {learningExampleTranslation} from './japanese-learning.ts';
import type {JapaneseLearningNote} from './japanese-learning.ts';

export function JapaneseText({definition:d,entry,learning,children}:{definition:JapaneseDefinition;entry:Entry;learning?:JapaneseLearningNote;children?:ReactNode}){
 const {t}=useUi();
 const source=entry.japaneseSources?.find(s=>s.id===d.source);
 const examples=learning?d.examples:d.examples.slice(0,2);
 const review=d.reviewStatus==='reviewed'?t("人工审校"):d.status==='supplement'?(d.method==='ai_assisted'?t("AI辅助 · 未审校"):t("原创补充 · 未审校")):d.status==='candidate'?t("义项候选 · 待审校"):t("来源参考 · 未对应义项");
 return <div className="japanese-definition" data-japanese-definition data-definition-key={d.key} data-japanese-status={d.status}>
  <p lang="ja" className="ja-definition">{d.text}</p>
  <small className="definition-status">{review}</small>
  {children}
  {examples.length>0&&<section className="sense-examples" aria-label={t("日文释义例句")}><h4 className="content-label">{t("例句")} <span>{d.status==='supplement'?t("项目原创"):t("来源例句")}{learning&&t(" · 中文译文 AI辅助，未审校")}</span></h4>{examples.map((text,i)=>{
   const translation=learningExampleTranslation(learning,d,i);
   return <div className="example" key={i}><div lang="ja">{text}</div>{translation&&<p lang="zh" data-learning-example-translation>{translation}</p>}</div>;
  })}</section>}
  {learning&&<JapaneseLearning key={learning.contentHash} note={learning} entry={entry} language="ja"/>}
  <details className="definition-source reading-disclosure" data-definition-source><summary>{t("日文释义与例句来源")}</summary>
   <p>{japaneseReviewLabel(d,t)}{source&&<> · <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a></>}{d.sourceSense&&d.status!=='supplement'&&t(" · 来源义项 ")+d.sourceSense}</p>
   {source&&<p><a href={source.licenseUrl} target="_blank" rel="noreferrer">{source.license}</a> · {source.attribution}</p>}
   {examples.length>0&&<p>{d.status==='supplement'?t("项目原创例句"):t("例句出自上述日文来源")}{learning&&t("；中文译文为项目原创 AI 辅助学习补充，未审校。学习补充的署名和许可见「学习解读与用法」。")}</p>}
  </details>
 </div>;
}
export function JapaneseLearning({note,entry,language,primary=false}:{note:JapaneseLearningNote;entry:Entry;language:'ja'|'zh';primary?:boolean}){
 const {t}=useUi();
 const source=entry.japaneseSources?.find(s=>s.id==='jmdict_ja_supplement');
 return <section className="japanese-learning" data-japanese-learning data-learning-sense={note.sense}>
  {primary&&<><p className="zh primary-learning" lang="zh" data-learning-explanation>{note.explanationZh}</p><small className="definition-status">{t("项目原创学习补充 · AI辅助 · 未审校")}</small></>}
  {language==='zh'&&note.exampleTranslations.length>0&&<section className="sense-examples" aria-label={t("学习补充例句")}><h4 className="content-label">{t("例句")} <span>{t("项目原创 · 中文译文 AI辅助，未审校")}</span></h4>{note.exampleTranslations.map((example,i)=><div className="example" key={i}><div lang="ja">{example.ja}</div><p lang="zh" data-learning-example-translation>{example.zh}</p></div>)}</section>}
  <details className="reading-disclosure learning-disclosure" data-learning-usage><summary><span>{t("学习解读与用法")}</span><small>{t("AI辅助 · 未审校")}</small></summary>
   {!primary&&<><h4>{t("中文解读")}</h4><p className="learning-explanation" lang="zh" data-learning-explanation>{note.explanationZh}</p></>}
   <h4>{t("用法")}</h4>
   <p lang="zh">{note.usageZh}</p>
   <h4>{t("搭配")}</h4><ul>{note.collocations.map((pair,i)=><li key={i}><span lang="ja">{pair.ja}</span> · <span lang="zh">{pair.zh}</span></li>)}</ul>
   <h4>{t("辨析")}</h4><p lang="zh">{note.distinctionZh}</p>
   <p className="learning-source">{t("项目原创学习补充 · AI辅助 · 未审校")}{source&&<> · <a href={source.url} target="_blank" rel="noreferrer">{t("项目署名")}</a> · <a href={source.licenseUrl} target="_blank" rel="noreferrer">CC BY-SA 4.0</a></>}</p>
  </details>
 </section>;
}
export function JapaneseReferences({entry}:{entry:Entry}){
 const {t}=useUi();
 const rows=(entry.japaneseDefinitions??[]).filter(d=>d.status==='reference'||d.status==='candidate');
 if(!rows.length)return null;
 return <section className="japanese-references" aria-label={t("日文辞典参考")}>
  <h3 className="section-title">{t("日文辞典参考")}</h3>
  <p className="muted">{t("以下来源与当前词条的表记、读音及词性相符；其义项划分与 JMdict 不同，匹配结果仍待审校。")}</p>
  {(['reference','candidate'] as const).map(status=>{
   const group=rows.filter(row=>row.status===status);
   return group.length?<JapaneseReferenceGroup key={status} entry={entry} status={status} rows={group}/>:null;
  })}
 </section>;
}
function JapaneseReferenceGroup({entry,status,rows}:{entry:Entry;status:'reference'|'candidate';rows:JapaneseDefinition[]}){
 const {t}=useUi();
 const [expanded,setExpanded]=useState(false);
 const label=status==='reference'?t("来源参考 · 尚未对应义项"):t("义项候选 · 待审校");
 return <details data-japanese-group={status}>
  <summary>{label}（{rows.length} {t("条）")}</summary>
  {(expanded?rows:rows.slice(0,12)).map(d=><article className="japanese-reference" key={d.key} data-japanese-reference>
   <JapaneseText definition={d} entry={entry}/>
   <small lang="ja">{d.pairs.map(p=>p.form+'（'+p.reading+'）').join('・')}</small>
   {d.candidates?.length?<p className="source">{t("候选对应：")}{d.candidates.map(c=>t("JMdict 义项 ")+c.sense).join('、')}{t("。尚未确认对应关系。")}</p>:null}
  </article>)}
  {rows.length>12&&<button type="button" className="secondary" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?t("收起其余来源"):t("显示其余 ")+(rows.length-12)+t(" 条来源")}</button>}
 </details>;
}
export function JapaneseAttribution({entry}:{entry:Entry}){
 const {t}=useUi();
 if(!entry.japaneseSources?.length)return null;
 return <details className="japanese-attribution"><summary>{t("日文来源与使用许可")}</summary>
  {entry.japaneseSources.map(s=><section key={s.id}><p><a href={s.url} target="_blank" rel="noreferrer">{s.name}</a> · {s.version}</p><p>{s.attribution}</p><p><a href={s.licenseUrl} target="_blank" rel="noreferrer">{s.license}</a> · {s.modifications}</p><details><summary>{t("许可说明")}</summary><pre>{s.licenseText}</pre></details></section>)}
 </details>;
}

import {SemanticPanel,useRelations} from './wlsp/SemanticPanel.tsx';
import {ExpressionExample} from './ExpressionExample.tsx';
import {partLabels as labels} from './jmdict-labels.ts';
import {RelatedWords} from './RelatedWords.tsx';
import {useUi} from './ui-language.tsx';
import {PitchAccent} from './PitchAccent.tsx';
import {useState} from 'react';
import type {DictionaryModel} from './useDictionaryModel.ts';
import {AddCard} from './AddCard.tsx';
import {displayNote,referenceReason} from './jmdict-labels.ts';
import {chineseCandidateLabel,groupChineseReferences} from './chinese-reference-layout.ts';
import {visibleSupplements,supplementLabel} from './chinese-supplement-view.ts';
import {definitionLanguage,rememberDefinitionLanguage,japaneseForSense} from './japanese-definitions.ts';
import type {DefinitionLanguage} from './japanese-definitions.ts';
import {JapaneseText,JapaneseReferences,JapaneseAttribution,JapaneseLearning} from './JapaneseDefinitions.tsx';
import {japaneseLearningForSense} from './japanese-learning.ts';
import {exampleCoverage,readableSenses} from './readable-senses.ts';
type Props=Pick<DictionaryModel,'meta'|'open'|'hits'|'entry'|'detailBusy'|'incoming'|'detailRef'|'resultsRef'|'retryLearning'|'learningBusy'>&{topics:(code:string)=>void};
const noteNames:Record<string,string>={zh_variant_note:'异写辨析',word_relations_analysis:'近义词与语体',verb_pairs_note:'自他动词',cn_contrast:'中日词汇辨析'};
function noteText(v:unknown):string[]{
 if(!v||typeof v!=='object')return [];
 if(Array.isArray(v))return v.flatMap(noteText);
 const r=v as Record<string,unknown>,out:string[]=[];
 for(const k of ['summary','common','recommend','pitfall','note','vi_display','vi_example','vt_display','vt_example','collocation'])if(typeof r[k]==='string'&&r[k])out.push(String(r[k]));
 for(const k of ['items','forms'])if(Array.isArray(r[k]))for(const i of r[k] as Record<string,unknown>[]){
  if(i&&typeof i==='object'){const head=[i.word??i.ja??i.form,i.reading,i.register??i.formality].filter(x=>typeof x==='string').join(' · ');if(head)out.push(head);out.push(...noteText(i))}
 }return out;
}
export function EntryDetail({meta,open,hits,entry,detailBusy,incoming,detailRef,resultsRef,retryLearning,learningBusy,topics}:Props){
 const {t}=useUi();
 const semantic=useRelations(meta,entry);
 const {bySense,unassigned}=groupChineseReferences(entry),supplements=visibleSupplements(entry);
 const [language,setLanguage]=useState(definitionLanguage);
 const presentation=entry?readableSenses(entry,language):{readable:[],emptyIds:[]};
 const match=entry?hits.find(h=>h.id===entry.id)?.meaningSense:undefined;
 const coverage=entry?exampleCoverage(entry,language,presentation.readable):null;
 function jumpToSense(id:number){
  const sense=detailRef.current?.querySelector<HTMLElement>('[data-sense-id="'+id+'"]');
  sense?.focus({preventScroll:true});
  sense?.scrollIntoView({block:'start'});
 }
 function chooseLanguage(value:DefinitionLanguage){setLanguage(value);rememberDefinitionLanguage(value)}
 return <>
 <section ref={detailRef} className="detail" aria-label={t("词条详情")} aria-busy={detailBusy}>{!entry?<div className="empty"><div className="empty-symbol" aria-hidden="true">語</div><h2>{detailBusy?t("正在加载词条…"):t("选择一个词汇开始")}</h2><p>{detailBusy?t("正在获取释义、例句及相关学习资料。"):t("从列表中选择词条，查看读音、分义项释义、例句，并加入智能复习。")}</p></div>:<><div className="entryhead"><button type="button" className="mobile-back text-button" onClick={()=>resultsRef.current?.scrollIntoView({block:'start',behavior:'smooth'})}>{t("‹ 返回词汇列表")}</button><span className="eyebrow">WORD DETAIL · JMdict #{entry.id}</span><h2 lang="ja">{entry.forms.join('・')||entry.readings[0]}</h2><p lang="ja">{entry.readings.join('・')}</p><div className="tags">{entry.levels?.map((x,i)=><span key={i} className="tag">{x.source} · {x.level}</span>)}</div>{incoming&&<p className="info" data-shared-review-confirmation>{t('来自')} {t(incoming.origin)} · {t(incoming.exact?'词条与原快照一致':'词典已更新，但词条语义指纹未变')}{t('。请确认表记与读音后点击加入复习；原教材学习记录不会改变。')}</p>}{meta&&<AddCard key={JSON.stringify([entry.id,incoming?.pair])} meta={meta} entry={entry} initialPair={incoming?.pair}/>}</div>
 {entry.priority&&<div className="info">{t("本地学习优先级：")}{entry.priority.tier} · {entry.priority.score.toFixed(2)}{t("（P = 待核实考点；非出题概率）")}</div>}
 <PitchAccent key={entry.id} entry={entry}/>
 <div className="definition-toolbar"><h3 className="section-title">{t("释义与例句")}</h3><div className="language-buttons" role="group" aria-label={t("释义显示语言")}>{([['ja',t("日文优先")],['zh',t("中文")],['en',t("英文")]] as const).map(([value,label])=><button type="button" key={value} aria-pressed={language===value} onClick={()=>chooseLanguage(value)}>{label}</button>)}</div></div>
 {!!match&&presentation.readable.length>1&&presentation.readable.some(s=>s.id===match)&&
  <button type="button" className="text-button" data-jump-match onClick={()=>jumpToSense(match)}>{t('查看匹配义项')} {match}</button>}
 {coverage&&<div className="example-coverage">
  <span>{t("当前显示例句的义项")} <strong>{coverage.shown}/{coverage.total}</strong></span>
  {coverage.hidden.length>0&&<button type="button" onClick={()=>chooseLanguage('ja')}>{t("切换到日文优先查看例句")} · {t("义项")}&nbsp;{coverage.hidden.join('、')}</button>}
  {coverage.missing.length>0&&<><span>{t("暂无例句")}</span>{coverage.missing.map(id=>
   <button type="button" key={id} onClick={()=>jumpToSense(id)}>{t("义项")} {id}</button>)}</>}
 </div>}
 {language==='ja'&&<>
  {entry.japaneseStatus==='error'?<p className="info" role="status">{t("日文资料加载失败，以下保留中文及原始释义。请刷新页面重试。")}</p>:entry.japaneseStatus==='missing'?<p className="muted" data-japanese-missing>{t("此词暂无日文来源释义，以下显示中文及原始释义。")}</p>:null}
  <JapaneseReferences key={entry.id} entry={entry}/>
 </>}
 {language!=='en'&&entry.japaneseLearningStatus==='error'&&<div className="info" role="status" data-japanese-learning-error><p>{t("中文学习补充暂时加载失败，")}{entry.japaneseStatus==='available'?t("日文释义与原始词条"):t("原始词条")}{t("仍可阅读。")}</p><button type="button" className="secondary" disabled={learningBusy} onClick={()=>void retryLearning()}>{learningBusy?t("正在重试…"):t("重试学习补充")}</button></div>}
 {entry.expressionError&&<p className="info" role="status">{t('暂时无法核验补充例句。')} <button className="text-button" disabled={learningBusy} onClick={()=>void retryLearning()}>{t('重试')}</button></p>}
 {!entry.translations?.length&&!entry.chineseReferences?.length&&!supplements.size&&!entry.japaneseLearningNotes?.length&&!entry.senses.some(s=>s.glosses.some(g=>g.lang==='zho'))&&<p className="muted">{t("暂无中文释义，以下保留 JMdict 原始释义。")}</p>}
 {!presentation.readable.length&&<p className="muted" data-no-readable-senses>{t("当前语言暂无可显示的释义或例句。")}</p>}
 {semantic.failed&&<p role="status" className="muted">{t('语义资料暂不可用，原释义仍可查看。')} <button type="button" className="text-button" onClick={semantic.retry}>{t('重试')}</button></p>}
 {presentation.readable.map(s=>{
  const japanese=japaneseForSense(entry,s.id),nativeJapanese=s.glosses.filter(g=>g.lang==='jpn'&&g.text.trim());
  const learning=japaneseLearningForSense(entry,s.id);
  const translations=entry.translations?.filter(t=>t.master_sense===s.id&&t.glosses.some(g=>g.text.trim()))??[],nativeChinese=s.glosses.filter(g=>g.lang==='zho'&&g.text.trim());
  const hasSourceChinese=translations.length||nativeChinese.length||supplements.has(s.id)||(bySense.get(s.id)?.length??0);
  const hasChinese=hasSourceChinese||learning.length;
  const secondaryChinese=language==='ja'&&(japanese.length>0||nativeJapanese.length>0);
  const chineseContent=language!=='en'&&hasSourceChinese?<div className={'chinese-meanings'+(secondaryChinese?' secondary-meaning':'')}>
   <h4 className="content-label">{secondaryChinese?t("中文参考"):t("中文释义")}</h4>
   {translations.map((translation,i)=><p className="zh" lang="zh" key={i}>{translation.glosses.map(g=>g.text).join('；')} <small>{translation.review_status==='ai_revised_unreviewed'?t("源译文 · AI复核修订，未人工审校"):t("源译文 · 未独立审校")}</small></p>)}
   {nativeChinese.map((g,i)=><p className="zh" lang="zh" key={'native-'+i}>{g.text} <small>{t("JMdict 中文释义")}</small></p>)}
   {supplements.get(s.id)&&<p className="zh" lang="zh" data-chinese-supplement>{supplements.get(s.id)!.glosses.join('；')} <small>{supplementLabel(supplements.get(s.id)!,t)}</small></p>}
   {bySense.get(s.id)?.map(r=><p className="zh" lang="zh" data-chinese-reference data-chinese-candidate data-candidate-method={r.candidate?.method} data-source-sense={r.sourceSense} key={r.sourceSense}>{r.glosses.join('；')} <small>{chineseCandidateLabel(r,t)}</small></p>)}
  </div>:null;
  const coreExamples=entry.examples?.filter(e=>e.sense===s.id&&e.ja.trim())??[];
  const original=s.glosses.some(g=>g.text.trim())?<p data-original-gloss>{s.glosses.map(g=>g.text).join('；')}</p>:null;
  return <article className="sense" data-sense-id={s.id} tabIndex={-1} key={s.id}>
   <div className="sense-heading"><span className="sense-number">{t("义项")} {s.id}</span><div className="sense-pos">{s.pos.map((p,i)=><span key={i}>{labels[p]?t(labels[p]):(p.startsWith('v5')?t("五段动词 · ")+p:p)}</span>)}</div></div>
   {s.restrictions.length>0&&<small data-sense-restrictions>{t("限定：")}{s.restrictions.map(x=>(x.type==='stagk'?t("表记 "):x.type==='stagr'?t("读音 "):'')+x.value).join('、')}</small>}
   {language==='ja'&&<>{japanese.map((d,i)=><JapaneseText key={d.key} definition={d} entry={entry} learning={learning.find(note=>note.definitionKey===d.key)}>{i===0?chineseContent:null}</JapaneseText>)}{nativeJapanese.map((g,i)=><p key={i} className="ja-definition" lang="ja">{g.text} <small>{t("JMdict 日文释义")}</small></p>)}</>}
   {(language!=='ja'||!japanese.length)&&chineseContent}
   {language!=='en'&&learning.filter(note=>language==='zh'||!japanese.some(d=>d.key===note.definitionKey)).map(note=><JapaneseLearning key={note.contentHash+language} note={note} entry={entry} language={language} primary={!hasSourceChinese&&!secondaryChinese}/>)}
   {original&&(language==='en'||(!hasChinese&&(language!=='ja'||(!japanese.length&&!nativeJapanese.length)))?original:<details className="original-definition reading-disclosure"><summary>{t("JMdict 原始释义")}</summary>{original}</details>)}
   {s.notes.length>0&&<small>{s.notes.map(note=>note.startsWith('&')?t(displayNote(note)):note).join('；')}</small>}
   {coreExamples.length>0&&<section className="sense-examples core-examples" aria-label={t("词库原始例句")}><h4 className="content-label">{language==='en'?t("例句"):t("词库例句")}</h4>{coreExamples.map((e,i)=><div className="example" key={i}><div lang="ja">{e.ja}</div>{language==='en'?<small>{e.en}</small>:e.en&&<details className="reading-disclosure"><summary>{t("英文译文")}</summary><small>{e.en}</small></details>}<p className="source">{e.source_type==='tat'&&/^\d+$/.test(e.source_id)?<a href={'https://tatoeba.org/en/sentences/show/'+e.source_id} target="_blank" rel="noreferrer">Tatoeba #{e.source_id}</a>:e.source_type+' '+e.source_id}</p></div>)}</section>}
   <ExpressionExample entry={entry} sense={s}/>
   {semantic.relations?.word.sense===s.id&&<SemanticPanel key={'wlsp-'+entry.id} data={semantic.relations} open={open} topics={topics}/>}
   {meta?.mode==='public'&&meta.englishSearch===1&&<RelatedWords key={entry.id} entry={entry} sense={s} meta={meta} open={open}/>}
  </article>;
 })}
 {presentation.emptyIds.length>0&&<details data-empty-senses><summary>{presentation.emptyIds.length===1?t("1 个义项在当前语言中暂无可读内容"):<>{presentation.emptyIds.length} {t("个义项在当前语言中暂无可读内容")}</>}</summary><p>{t("原始义项编号：")}{presentation.emptyIds.join('、')}{t("。这些记录保留在词库中；切换语言可能显示其他已有释义。")}</p></details>}
 {(language==='ja'||(language==='zh'&&!!entry.japaneseLearningNotes?.length))&&<JapaneseAttribution entry={entry}/>}
 {language!=='en'&&unassigned.length>0&&<article className="sense" data-unassigned-references><div className="tags"><span className="tag">{t("未对应义项的参考译文")}</span></div>{unassigned.map(r=><p className="zh" data-chinese-reference key={r.sourceSense}>{r.glosses.join('；')} <small>Tomoshi · {t(referenceReason[r.status])}，{r.reviewStatus==='ai_revised_unreviewed'?t("AI复核修订，未人工审校"):t("待审校")}</small></p>)}</article>}
 {entry.notes?.length?<><h3>{t("使用区别与搭配")}</h3>{entry.notes.map(n=><details key={n.id}><summary>{t(noteNames[n.source_table]??n.source_table)} · {n.source_key}</summary>{noteText(n.data).map((line,i)=><p key={i}>{line}</p>)}<small>{t("Tomoshi 源资料 · 未独立审校")}</small></details>)}</>:null}
 {entry.frequencies&&<><h3>{t("语料频率候选（本地）")}</h3>{Object.entries(entry.frequencies).map(([u,rows])=><details key={u}><summary>{u} · {rows.length} {t("个候选")}</summary>{rows.slice(0,30).map((r,i)=><p key={i}>{r.lemma}（{r.reading}） · {r.pos} {t("· 频次")} {r.frequency.toLocaleString()} · PMW {r.pmw.toFixed(2)}</p>)}</details>)}</>}
 {entry.examEvidence?.length?<><h3>{t("考试证据（本地）")}</h3>{entry.examEvidence.map((e,i)=><p className="evidence" key={i}>{e.session} · {e.role} · {e.evidence_class} · {e.review_status}{e.candidates>1?t(" · 歧义候选"):''}</p>)}</>:null}</>}</section>
 </>;
}

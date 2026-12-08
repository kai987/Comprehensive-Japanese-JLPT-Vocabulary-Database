import type {DictionaryModel} from './useDictionaryModel.ts';
import {AddCard} from './AddCard.tsx';
import {displayNote,referenceReason} from './jmdict-labels.ts';
import {groupChineseReferences} from './chinese-reference-layout.ts';
import {visibleSupplements,supplementLabel} from './chinese-supplement-view.ts';
import {visibleRevisions,revisionKey} from './chinese-revision-view.ts';
import {ChineseTranslation} from './ChineseTranslation.tsx';
type Props=Pick<DictionaryModel,'meta'|'entry'|'detailBusy'|'incoming'|'detailRef'|'resultsRef'>;
const noteNames:Record<string,string>={zh_variant_note:'异写辨析',word_relations_analysis:'近义词与语体',verb_pairs_note:'自他动词',cn_contrast:'中日词汇辨析'};
const labels:Record<string,string>={n:'名词','n-adv':'副词性名词','n-pr':'专有名词','n-t':'时间名词','n-pref':'名词性接头辞','n-suf':'名词性接尾辞','adj-i':'イ形容词','adj-ix':'イ形容词（特殊活用）','adj-na':'ナ形容词','adj-no':'ノ形容词','adj-pn':'连体词','adj-t':'タル形容词','adj-f':'连体修饰','adj-nari':'ナリ形容词',adv:'副词','adv-to':'副词（と）',v1:'一段动词','v1-s':'一段动词（特殊）',vs:'サ变动词','vs-i':'サ变动词（不规则）','vs-s':'サ变动词（特殊）',vt:'他动词',vi:'自动词',vk:'カ变动词',vz:'ザ变动词',exp:'惯用表达',prt:'助词',conj:'接续词',pn:'代词',int:'感叹词',aux:'助动词','aux-v':'辅助动词','aux-adj':'辅助形容词',pref:'接头辞',suf:'接尾辞',num:'数词',ctr:'量词',unc:'未分类'};
function noteText(v:unknown):string[]{
 if(!v||typeof v!=='object')return [];
 if(Array.isArray(v))return v.flatMap(noteText);
 const r=v as Record<string,unknown>,out:string[]=[];
 for(const k of ['summary','common','recommend','pitfall','note','vi_display','vi_example','vt_display','vt_example','collocation'])if(typeof r[k]==='string'&&r[k])out.push(String(r[k]));
 for(const k of ['items','forms'])if(Array.isArray(r[k]))for(const i of r[k] as Record<string,unknown>[]){
  if(i&&typeof i==='object'){const head=[i.word??i.ja??i.form,i.reading,i.register??i.formality].filter(x=>typeof x==='string').join(' · ');if(head)out.push(head);out.push(...noteText(i))}
 }return out;
}
export function EntryDetail({meta,entry,detailBusy,incoming,detailRef,resultsRef}:Props){
 const {bySense,unassigned}=groupChineseReferences(entry),supplements=visibleSupplements(entry),revisions=visibleRevisions(entry);
 return <>
 <section ref={detailRef} className="detail" aria-label="词条详情" aria-busy={detailBusy}>{!entry?<div className="empty"><div className="empty-symbol" aria-hidden="true">語</div><h2>{detailBusy?'正在加载词条…':'选择一个词汇开始'}</h2><p>{detailBusy?'正在获取释义、例句及相关学习资料。':'从列表中选择词条，查看读音、分义项释义、例句，并加入智能复习。'}</p></div>:<><div className="entryhead"><button type="button" className="mobile-back text-button" onClick={()=>resultsRef.current?.scrollIntoView({block:'start',behavior:'smooth'})}>‹ 返回词汇列表</button><span className="eyebrow">WORD DETAIL · JMdict #{entry.id}</span><h2 lang="ja">{entry.forms.join('・')||entry.readings[0]}</h2><p lang="ja">{entry.readings.join('・')}</p><div className="tags">{entry.levels?.map((x,i)=><span key={i} className="tag">{x.source} · {x.level}</span>)}</div>{incoming&&<p className="info" data-shared-review-confirmation>{incoming.notice}</p>}{meta&&<AddCard key={JSON.stringify([entry.id,incoming?.pair])} meta={meta} entry={entry} initialPair={incoming?.pair}/>}</div>
 {entry.priority&&<div className="info">本地学习优先级：{entry.priority.tier} · {entry.priority.score.toFixed(2)}（P = 待核实考点；非出题概率）</div>}
 <h3 className="section-title">释义与例句</h3>
 {!entry.translations?.length&&!entry.chineseReferences?.length&&!supplements.size&&!entry.senses.some(s=>s.glosses.some(g=>g.lang==='zho'))&&<p className="muted">暂无中文释义，以下保留 JMdict 原始释义。</p>}{entry.senses.filter(s=>s.glosses.length||entry.translations?.some(t=>t.master_sense===s.id)).map(s=><article className="sense" data-sense-id={s.id} key={s.id}><div className="tags"><span className="tag">义项 {s.id}</span>{s.pos.map((p,i)=><span key={i} className="tag">{labels[p]??(p.startsWith('v5')?'五段动词 · '+p:p)}</span>)}</div>{s.restrictions.length>0&&<small>限定：{s.restrictions.map(x=>x.value).join('、')}</small>}{entry.translations?.filter(t=>t.master_sense===s.id).map((t,i)=><ChineseTranslation key={i} glosses={t.glosses} revision={t.source_sense===undefined?undefined:revisions.get(revisionKey(s.id,t.source_sense))}/>)}{supplements.get(s.id)&&<p className="zh" data-chinese-supplement>{supplements.get(s.id)!.glosses.join('；')} <small>{supplementLabel(supplements.get(s.id)!)}</small></p>}{bySense.get(s.id)?.map(r=><p className="zh" data-chinese-reference data-chinese-candidate key={r.sourceSense}>{r.glosses.join('；')} <small>Tomoshi 参考译文 · 候选义项，待审校</small></p>)}<p data-original-gloss>{s.glosses.map(g=>g.text).join('；')}</p>{s.notes.length>0&&<small>{s.notes.map(displayNote).join('；')}</small>}{entry.examples?.filter(e=>e.sense===s.id).map((e,i)=><div className="example" key={i}><div lang="ja">{e.ja}</div><small>{e.en}</small><p className="source">{e.source_type==='tat'&&/^\d+$/.test(e.source_id)?<a href={'https://tatoeba.org/en/sentences/show/'+e.source_id} target="_blank" rel="noreferrer">Tatoeba #{e.source_id}</a>:e.source_type+' '+e.source_id}</p></div>)}</article>)}
 {unassigned.length>0&&<article className="sense" data-unassigned-references><div className="tags"><span className="tag">未对应义项的参考译文</span></div>{unassigned.map(r=><p className="zh" data-chinese-reference key={r.sourceSense}>{r.glosses.join('；')} <small>Tomoshi · {referenceReason[r.status]}，待审校</small></p>)}</article>}
 {entry.notes?.length?<><h3>使用区别与搭配</h3>{entry.notes.map(n=><details key={n.id}><summary>{noteNames[n.source_table]??n.source_table} · {n.source_key}</summary>{noteText(n.data).map((line,i)=><p key={i}>{line}</p>)}<small>Tomoshi 源资料 · 未独立审校</small></details>)}</>:null}
 {entry.frequencies&&<><h3>语料频率候选（本地）</h3>{Object.entries(entry.frequencies).map(([u,rows])=><details key={u}><summary>{u} · {rows.length} 个候选</summary>{rows.slice(0,30).map((r,i)=><p key={i}>{r.lemma}（{r.reading}） · {r.pos} · 频次 {r.frequency.toLocaleString()} · PMW {r.pmw.toFixed(2)}</p>)}</details>)}</>}
 {entry.examEvidence?.length?<><h3>考试证据（本地）</h3>{entry.examEvidence.map((e,i)=><p className="evidence" key={i}>{e.session} · {e.role} · {e.evidence_class} · {e.review_status}{e.candidates>1?' · 歧义候选':''}</p>)}</>:null}</>}</section>
 </>;
}

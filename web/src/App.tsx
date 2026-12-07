import {useEffect,useRef,useState} from 'react';
import type {FormEvent} from 'react';
import {manifest,search,detail,ranked,browse,KANA_ROWS} from './catalog.ts';
import type {Manifest,Hit,Entry,BrowsePage} from './catalog.ts';
import './style.css';
import {AddCard,StudyPanel} from './Study.tsx';
const levels=['N1','N2','N3','N4','N5'];
const noteNames:Record<string,string>={zh_variant_note:'异写辨析',word_relations_analysis:'近义词与语体',verb_pairs_note:'自他动词',cn_contrast:'中日词汇辨析'};
const labels:Record<string,string>={n:'名词','adj-i':'イ形容词','adj-na':'ナ形容词',adv:'副词',v1:'一段动词',vs:'サ变动词',vt:'他动词',vi:'自动词',exp:'表达',prt:'助词',conj:'接续词'};
function noteText(v:unknown):string[]{
 if(!v||typeof v!=='object')return [];
 if(Array.isArray(v))return v.flatMap(noteText);
 const r=v as Record<string,unknown>,out:string[]=[];
 for(const k of ['summary','common','recommend','pitfall','note','vi_display','vi_example','vt_display','vt_example','collocation'])if(typeof r[k]==='string'&&r[k])out.push(String(r[k]));
 for(const k of ['items','forms'])if(Array.isArray(r[k]))for(const i of r[k] as Record<string,unknown>[]){
  if(i&&typeof i==='object'){const head=[i.word??i.ja??i.form,i.reading,i.register??i.formality].filter(x=>typeof x==='string').join(' · ');if(head)out.push(head);out.push(...noteText(i))}
 }return out;
}
export default function App(){
 const [meta,setMeta]=useState<Manifest>(),[query,setQuery]=useState(''),[reading,setReading]=useState(''),[level,setLevel]=useState('N1');
 const [hits,setHits]=useState<Hit[]>([]),[entry,setEntry]=useState<Entry>(),[error,setError]=useState(''),[busy,setBusy]=useState(false),[heading,setHeading]=useState('N1 词汇');
 const [mode,setMode]=useState<'dictionary'|'review'>('dictionary');
 const [kana,setKana]=useState(''),[pageInfo,setPageInfo]=useState<BrowsePage>();
 const request=useRef(0),selection=useRef(0),resultsRef=useRef<HTMLElement>(null);
 async function run(m:Manifest,q:string,r:string,l:string,ranking=false){
  const token=++request.current;++selection.current;setKana('');setPageInfo(undefined);setBusy(true);setError('');setEntry(undefined);setHits([]);
  try{const list=ranking?await ranked():await search(m,q,r,l);if(token!==request.current)return;setHits(list);setHeading(ranking?'考试学习优先级（本地）':q?('检索：'+q):(l+' 词汇'))}
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 async function loadKana(m:Manifest,g:string,l:string,page=1){
  const token=++request.current;++selection.current;setKana(g);setQuery('');setReading('');setBusy(true);setError('');setEntry(undefined);setHits([]);setPageInfo(undefined);
  setHeading((g==='other'?'其他读音':'「'+g+'」から始まる語彙')+' · '+(l||'全部等级'));
  try{const result=await browse(m,g,l,page);if(token!==request.current)return;setPageInfo(result);setHits(result.items);resultsRef.current?.scrollTo({top:0})}
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 useEffect(()=>{let active=true;manifest().then(m=>{if(active){setMeta(m);const l=m.sources.includes('levels')||m.sources.includes('priority')?'N1':'';setLevel(l);if(m.kanaIndex)void loadKana(m,'あ',l);else if(l)void run(m,'','',l)}}).catch(e=>{if(active)setError('词典尚未加载：'+String(e))});return()=>{active=false;++request.current;++selection.current}},[]);
 async function open(id:number){if(!meta)return;const token=++selection.current;setEntry(undefined);setError('');try{const x=await detail(meta,id);if(token===selection.current)setEntry(x)}catch(e){if(token===selection.current)setError(String(e))}}
 function submit(e:FormEvent){e.preventDefault();if(meta)void run(meta,query,reading,level)}
 const local=meta?.mode==='local';
 return <main>
 <header><div className="eyebrow">日语学习基础设施 · JLPT VOCABULARY</div><h1>日本語 <span>词汇数据库</span></h1><p>词义、真实例句、使用辨析与考试学习线索。</p><div className="status"><span>{local?'本地研究版':'开放学习版'}</span><span>JMdict {meta?.created??'加载中'}</span>{meta&&<span>{meta.entries.toLocaleString()} 词条</span>}</div></header>
 <nav className="tabs"><button className={mode==='dictionary'?'':'secondary'} onClick={()=>setMode('dictionary')}>词汇检索</button><button className={mode==='review'?'':'secondary'} disabled={!meta} onClick={()=>setMode('review')}>智能复习</button></nav>
 {mode==='review'&&meta?<StudyPanel meta={meta}/>:<>
 <section className="searchbox"><form onSubmit={submit}><label>日语表记<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="例：曖昧、あいまい" maxLength={100}/></label><label>读音（可选）<input value={reading} onChange={e=>setReading(e.target.value)} placeholder="平假名 / 片假名" maxLength={100}/></label><label>等级（社区标签）<select value={level} onChange={e=>{const l=e.target.value;setLevel(l);if(meta&&kana)void loadKana(meta,kana,l)}}><option value="">全部</option>{levels.map(l=><option key={l}>{l}</option>)}</select></label><button disabled={!meta||busy}>检索</button></form>
 {local&&meta?.sources.includes('priority')&&<button className="secondary" onClick={()=>void run(meta,'','','',true)}>考试学习优先级</button>}
 <p className="muted">等级为第三方估计，非 JLPT 官方词表。普通检索最多 60 条，本地排行最多 100 条。</p>
 {meta?.kanaIndex&&<div className="kana-index"><div className="kana-heading"><h2>五十音索引</h2><span className="muted">按假名读音分类 · 支持等级筛选</span></div><div className="kana-grid" lang="ja" role="group" aria-label="五十音索引">{KANA_ROWS.map((line,i)=><div className="kana-line" key={i}>{line.map((g,j)=>g?<button type="button" key={g} className={'kana-key '+(g==='other'?'kana-other':'')} aria-pressed={kana===g} onClick={()=>void loadKana(meta,g,level)}>{g==='other'?'その他':g}</button>:<span key={j} aria-hidden="true"/>)}</div>)}</div><p className="muted">片假名归入对应平假名；が→か、ぱ→は、小假名归入相应清音。多读音词条可出现在多个分类中，同一分类内不重复。</p></div>}</section>
 {error&&<div role="alert" className="error">{error}</div>}
 <div className="layout"><section ref={resultsRef} className="results" aria-label="检索结果"><h2>{heading}</h2><p className="muted" aria-live="polite">{busy?'加载中…':pageInfo?'共 '+pageInfo.total.toLocaleString()+' 词 · 第 '+pageInfo.page+' / '+Math.max(1,Math.ceil(pageInfo.total/pageInfo.pageSize))+' 页':hits.length+' 条结果'}</p>{hits.map(h=><button className={'hit '+(entry?.id===h.id?'selected':'')} key={h.id} onClick={()=>void open(h.id)}><strong lang="ja">{h.form}</strong><small lang="ja">{h.reading}</small>{h.tier&&<span className="tag">{h.tier} · {h.score?.toFixed(1)}</span>}</button>)}{!busy&&!hits.length&&<p className="muted">没有结果，可尝试全部等级或缩短检索词。</p>}{pageInfo&&pageInfo.total>pageInfo.pageSize&&<div className="kana-pagination"><button type="button" disabled={busy||pageInfo.page===1} onClick={()=>meta&&void loadKana(meta,kana,level,pageInfo.page-1)}>上一页</button><span>{pageInfo.page} / {Math.ceil(pageInfo.total/pageInfo.pageSize)}</span><button type="button" disabled={busy||pageInfo.page*pageInfo.pageSize>=pageInfo.total} onClick={()=>meta&&void loadKana(meta,kana,level,pageInfo.page+1)}>下一页</button></div>}</section>
 <section className="detail" aria-label="词条详情">{!entry?<div className="empty">选择左侧词条，查看释义与学习资料。</div>:<><div className="entryhead"><small>JMdict #{entry.id}</small><h2 lang="ja">{entry.forms.join('・')||entry.readings[0]}</h2><p lang="ja">{entry.readings.join('・')}</p><div className="tags">{entry.levels?.map((x,i)=><span key={i} className="tag">{x.source} · {x.level}</span>)}</div>{meta&&<AddCard key={entry.id} meta={meta} entry={entry}/>}</div>
 {entry.priority&&<div className="info">本地学习优先级：{entry.priority.tier} · {entry.priority.score.toFixed(2)}（P = 待核实考点；非出题概率）</div>}
 <h3>释义与例句</h3>{entry.senses.filter(s=>s.glosses.length||entry.translations?.some(t=>t.master_sense===s.id)).map(s=><article className="sense" key={s.id}><div className="tags"><span className="tag">义项 {s.id}</span>{s.pos.map((p,i)=><span key={i} className="tag">{labels[p]??p}</span>)}</div>{s.restrictions.length>0&&<small>限定：{s.restrictions.map(x=>x.value).join('、')}</small>}{entry.translations?.filter(t=>t.master_sense===s.id).map((t,i)=><p className="zh" key={i}>{t.glosses.map(g=>g.text).join('；')} <small>源译文 · 未独立审校</small></p>)}<p>{s.glosses.map(g=>g.text).join('；')}</p>{s.notes.length>0&&<small>{s.notes.join('；')}</small>}{entry.examples?.filter(e=>e.sense===s.id).map((e,i)=><div className="example" key={i}><div lang="ja">{e.ja}</div><small>{e.en}</small><p className="source">{e.source_type==='tat'&&/^\d+$/.test(e.source_id)?<a href={'https://tatoeba.org/en/sentences/show/'+e.source_id} target="_blank" rel="noreferrer">Tatoeba #{e.source_id}</a>:e.source_type+' '+e.source_id}</p></div>)}</article>)}
 {entry.notes?.length?<><h3>使用区别与搭配</h3>{entry.notes.map(n=><details key={n.id}><summary>{noteNames[n.source_table]??n.source_table} · {n.source_key}</summary>{noteText(n.data).map((line,i)=><p key={i}>{line}</p>)}<small>Tomoshi 源资料 · 未独立审校</small></details>)}</>:null}
 {entry.frequencies&&<><h3>语料频率候选（本地）</h3>{Object.entries(entry.frequencies).map(([u,rows])=><details key={u}><summary>{u} · {rows.length} 个候选</summary>{rows.slice(0,30).map((r,i)=><p key={i}>{r.lemma}（{r.reading}） · {r.pos} · 频次 {r.frequency.toLocaleString()} · PMW {r.pmw.toFixed(2)}</p>)}</details>)}</>}
 {entry.examEvidence?.length?<><h3>考试证据（本地）</h3>{entry.examEvidence.map((e,i)=><p className="evidence" key={i}>{e.session} · {e.role} · {e.evidence_class} · {e.review_status}{e.candidates>1?' · 歧义候选':''}</p>)}</>:null}</>}</section></div></>}
 <footer><h3>数据来源及许可</h3>{meta&&Object.values(meta.credits).map((c,i)=><p key={i}>{c}</p>)}<p><a href="https://www.edrdg.org/">EDRDG</a> · <a href="https://github.com/tomoshi-app/tomoshi-dict-data">Tomoshi 开放数据</a> · <a href="https://github.com/stephenmk/yomitan-jlpt-vocab">社区 JLPT 标签</a> · <a href="https://www.edrdg.org/wiki/Tanaka_Corpus.html">例句来源</a> · <a href={meta?.license??'https://creativecommons.org/licenses/by-sa/4.0/'}>CC BY-SA 4.0</a></p><p>{meta?.modifications??'本地模式只面向本人研究。'} 不代表来源方认可或官方 JLPT 项目。开放版不包含受限考试、BCCWJ、JEV 数据。</p><p>JMdict 多义项独立保存；例句及中文释义仅展示已对齐候选，仍需结合语境核对。</p></footer>
 </main>
}

import {useEffect,useRef,useState} from 'react';
import type {FormEvent,ComponentType} from 'react';
import {manifest,ranked,KANA_ROWS,POS_OPTIONS,posLabel} from './catalog.ts';
import {search,detail,browse} from './catalog-client.ts';
import type {Manifest,Hit,Entry,BrowsePage} from './catalog.ts';
import './style.css';
import {AddCard} from './AddCard.tsx';
import {ReviewBoundary} from './ReviewBoundary.tsx';
import {applyTheme,readTheme,parseTheme} from './theme.ts';
import type {Theme} from './theme.ts';
import {readDictionaryRoute,verifyReviewTarget} from './handoff.mjs';
import type {ReviewTarget,Pair} from './handoff.mjs';
import {signature} from './entry-signature.ts';
import {createLatestRequest} from './request-queue.ts';
type StudyView=ComponentType<{meta:Manifest}>;
let studyModule:Promise<StudyView>|undefined;
function loadStudy(){
 if(!studyModule)studyModule=import('./Study.tsx').then(m=>m.StudyPanel).catch(e=>{studyModule=undefined;throw e});
 return studyModule;
}
function preloadStudy(){void loadStudy().catch(()=>{})}
const levels=['N1','N2','N3','N4','N5'];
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
export default function App(){
 const [meta,setMeta]=useState<Manifest>(),[query,setQuery]=useState(''),[reading,setReading]=useState(''),[level,setLevel]=useState('N1');
 const [hits,setHits]=useState<Hit[]>([]),[entry,setEntry]=useState<Entry>(),[error,setError]=useState(''),[busy,setBusy]=useState(false),[detailBusy,setDetailBusy]=useState(false),[heading,setHeading]=useState('词汇浏览');
 const [mode,setMode]=useState<'dictionary'|'review'>('dictionary'),[view,setView]=useState<'browse'|'search'|'ranked'>('browse');
 const [StudyView,setStudyView]=useState<StudyView>(),[studyError,setStudyError]=useState('');
 const [kana,setKana]=useState('あ'),[pos,setPos]=useState(''),[pageInfo,setPageInfo]=useState<BrowsePage>();
 const [theme,setTheme]=useState<Theme>(readTheme);
 const [incoming,setIncoming]=useState<{pair:Pair;notice:string}>();
 const requests=useRef(createLatestRequest()),selections=useRef(createLatestRequest());
 const request=useRef(0),selection=useRef(0),resultsRef=useRef<HTMLElement>(null),detailRef=useRef<HTMLElement>(null);
 useEffect(()=>applyTheme(theme),[theme]);
 // Load asynchronously without a Suspense reveal delay; hover/focus may start it
 // earlier, but normal dictionary visits do not fetch FSRS.
 useEffect(()=>{
  if(mode!=='review'||StudyView)return;
  let active=true;setStudyError('');
  loadStudy().then(component=>{if(active)setStudyView(()=>component)}).catch(e=>{if(active)setStudyError(String(e))});
  return()=>{active=false};
 },[mode,StudyView]);
 function begin(){
  const token=++request.current;++selection.current;selections.current.cancel();const signal=requests.current.start();setBusy(true);setError('');setIncoming(undefined);setEntry(undefined);setDetailBusy(false);setHits([]);setPageInfo(undefined);return {token,signal};
 }
 async function run(m:Manifest,q:string,r:string,l:string,p:string,ranking=false){
  const {token,signal}=begin();setView(ranking?'ranked':'search');
  setHeading(ranking?'考试学习优先级':('检索：'+(q.trim()||r.trim()||'全部')));
  try{const list=ranking?await ranked(signal):await search(m,q,r,l,p,signal);if(token!==request.current)return;setHits(list);resultsRef.current?.scrollTo({top:0})}
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 async function loadBrowse(m:Manifest,g:string,l:string,p:string,page=1){
  const {token,signal}=begin();setView('browse');setKana(g);setQuery('');setReading('');
  setHeading(g==='all'?(p?posLabel(p):'全部词汇'):g==='other'?'其他读音':'「'+g+'」行词汇');
  try{const result=await browse(m,g,l,page,p,signal);if(token!==request.current)return;setPageInfo(result);setHits(result.items);resultsRef.current?.scrollTo({top:0})}
  catch(e){if(token===request.current)setError(String(e))}finally{if(token===request.current)setBusy(false)}
 }
 async function openIncoming(m:Manifest,id:number,target?:ReviewTarget){
  const {token,signal}=begin();setMode('dictionary');setView('search');setLevel('');setPos('');setKana(m.posIndex?'all':'あ');setHeading(target?'共通词库 · 复习确认':'词条详情');
  if(target){setQuery(target.form);setReading(target.reading)}
  try{
   const x=await detail(m,id,signal);if(token!==request.current)return;
   if(x.id!==id)throw Error('词条身份不一致');
   if(target){
    const checked=verifyReviewTarget(target,x,m,await signature(x));if(token!==request.current)return;
    if(checked.status==='changed'||checked.status==='unavailable'){
     setError('共享链接的词条已变化或表记读音不再适用。未写入任何复习记录，请使用上方检索重新核对。');return
    }
    if(!('pair' in checked))throw Error('无法确认词条');
    const origin=target.source==='it-daily'?'IT / AI 日报':'N1 沉浸式陪练';
    setIncoming({pair:checked.pair,notice:'来自 '+origin+' · '+(checked.status==='exact'?'词条与原快照一致':'词典已更新，但词条语义指纹未变')+'。请确认表记与读音后点击加入复习；原教材学习记录不会改变。'});
    setHits([{id,form:checked.pair.form,reading:checked.pair.reading}]);
   }else{
    const form=x.forms[0]??x.readings[0]??'',reading=x.readings[0]??'';
    setQuery(form);setReading('');setHits([{id,form,reading}]);
   }
   setEntry(x);
  }catch(e){if(token===request.current)setError('无法打开词条：'+String(e))}
  finally{if(token===request.current)setBusy(false)}
 }
 useEffect(()=>{let active=true;manifest().then(m=>{
  if(!active)return;setMeta(m);
  const route=readDictionaryRoute(new URL(window.location.href));
  if(route.kind==='review'){setMode('review');return}
  if(route.kind==='add'){void openIncoming(m,route.target.ent_seq,route.target);return}
  if(route.kind==='entry'){void openIncoming(m,route.id);return}
  if(route.kind==='search'){setLevel('');setQuery(route.word);setReading(route.reading);void run(m,route.word,route.reading,'','');return}
  if(route.kind==='invalid'){setLevel('');setError('共享链接无效，请直接检索词汇。');return}
  const l=m.sources.includes('levels')||m.sources.includes('priority')?'N1':'';setLevel(l);if(m.kanaIndex)void loadBrowse(m,'あ',l,'');else if(l)void run(m,'','',l,'')
 }).catch(e=>{if(active)setError('词典尚未加载：'+String(e))});return()=>{active=false;++request.current;++selection.current;requests.current.cancel();selections.current.cancel()}},[]);
 async function open(id:number){
  if(!meta)return;const token=++selection.current;const signal=selections.current.start();setIncoming(undefined);setEntry(undefined);setDetailBusy(true);setError('');
  try{const x=await detail(meta,id,signal);if(token===selection.current){setEntry(x);if(window.matchMedia('(max-width: 760px)').matches)requestAnimationFrame(()=>detailRef.current?.scrollIntoView({block:'start',behavior:'smooth'}))}}
  catch(e){if(token===selection.current)setError(String(e))}
  finally{if(token===selection.current)setDetailBusy(false)}
 }
 function applyFilters(l:string,p:string){
  setLevel(l);setPos(p);
  if(!meta)return;
  if(view==='search'&&(query.trim()||reading.trim()))void run(meta,query,reading,l,p);
  else if(meta.kanaIndex)void loadBrowse(meta,view==='ranked'?(meta.posIndex?'all':'あ'):kana,l,p);
  else void run(meta,query,reading,l,p);
 }
 function submit(e:FormEvent){
  e.preventDefault();if(!meta)return;
  if(!query.trim()&&!reading.trim()&&meta.kanaIndex)void loadBrowse(meta,kana,level,pos);
  else void run(meta,query,reading,level,pos);
 }
 function reset(){
  if(!meta)return;setPos('');setLevel('');setQuery('');setReading('');
  if(meta.kanaIndex)void loadBrowse(meta,meta.posIndex?'all':'あ','','');else void run(meta,'','','','');
 }
 const local=meta?.mode==='local';
 const totalPages=pageInfo?Math.max(1,Math.ceil(pageInfo.total/pageInfo.pageSize)):1;
 return <main>
 <header className="masthead"><div className="brand"><div className="brand-mark" aria-hidden="true">語</div><div><div className="eyebrow">JLPT VOCABULARY LAB</div><h1>日本語 <span>词汇数据库</span></h1><p>从读音、词性到语境，系统学习日语。</p></div></div>
 <div className="header-tools"><label className="theme-switch">显示主题<select aria-label="显示主题" value={theme} onChange={e=>setTheme(parseTheme(e.target.value))}><option value="system">跟随系统</option><option value="light">☀ 浅色模式</option><option value="dark">☾ 深色模式</option></select></label><div className="status"><span>{local?'本地研究版':'开放学习版'}</span><span>JMdict {meta?.created??'加载中'}</span></div></div></header>
 <div className="overview"><nav className="tabs" aria-label="学习功能"><button type="button" aria-pressed={mode==='dictionary'} onClick={()=>setMode('dictionary')}>词汇浏览</button><button type="button" aria-pressed={mode==='review'} disabled={!meta} onPointerEnter={preloadStudy} onFocus={preloadStudy} onClick={()=>setMode('review')}>智能复习</button></nav><div className="summary-stats">{meta&&<><span><strong>{meta.entries.toLocaleString()}</strong> 词条</span>{meta.levelCount!==undefined&&<span><strong>{meta.levelCount.toLocaleString()}</strong> 等级标签</span>}{meta.exampleCount!==undefined&&<span><strong>{meta.exampleCount.toLocaleString()}</strong> 例句词条</span>}</>}</div></div>
 {mode==='review'&&meta?<ReviewBoundary>{StudyView?<StudyView meta={meta}/>:studyError?<section className="study" role="alert"><p>智能复习加载失败，学习记录未被清除。</p><button type="button" onClick={()=>location.reload()}>刷新页面</button></section>:<section className="study" role="status">正在加载智能复习…</section>}</ReviewBoundary>:<>
 <section className="searchbox" aria-label="词汇检索"><form onSubmit={submit}><label>日语表记<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="输入汉字或假名，如 曖昧" maxLength={100}/></label><label>读音（可选）<input value={reading} onChange={e=>setReading(e.target.value)} placeholder="あいまい" maxLength={100}/></label><button disabled={!meta||busy}>检索词汇</button></form><p className="muted">按表记或读音前缀检索；可与等级、词性组合。普通检索最多显示 60 条，分类浏览可翻页查看全部。</p></section>
 {error&&<div role="alert" className="error">{error}</div>}
 <div className="layout">
 <aside className="filters" aria-label="词汇分类"><div className="panel-title"><h2>分类筛选</h2><button type="button" className="text-button" disabled={!meta} onClick={reset}>重置</button></div>
 <div className="filter-body"><section className="filter-group"><div className="filter-title"><h3>JLPT 等级</h3></div><div className="level-grid">{['',...levels].map(l=><button type="button" className="filter-chip" key={l} disabled={!meta||!!l&&!(meta.sources.includes('levels')||meta.sources.includes('priority'))} aria-pressed={level===l} onClick={()=>applyFilters(l,pos)}>{l||'全部'}</button>)}</div><p className="muted">社区等级标签，非官方词表</p></section>
 {meta?.posIndex&&<details className="filter-group" open><summary>词性分类</summary><div className="pos-grid">{POS_OPTIONS.map(p=><button type="button" className="filter-chip pos-chip" key={p.id} aria-pressed={pos===p.id} onClick={()=>applyFilters(level,p.id)}>{p.label}{meta.posCounts&&<small>{meta.posCounts[p.id||'all']?.toLocaleString()}</small>}</button>)}</div><p className="muted">数字为全库条目数；兼类词可属于多类。</p></details>}
 {meta?.kanaIndex&&<details className="filter-group kana-index" open><summary>五十音索引</summary>{meta.posIndex&&<button type="button" className="filter-chip full-width" aria-pressed={view==='browse'&&kana==='all'} onClick={()=>void loadBrowse(meta,'all',level,pos)}>全部读音</button>}<div className="kana-grid" lang="ja" role="group" aria-label="五十音索引">{KANA_ROWS.map((line,i)=><div className="kana-line" key={i}>{line.map((g,j)=>g?<button type="button" key={g} className={'kana-key '+(g==='other'?'kana-other':'')} aria-pressed={view==='browse'&&kana===g} onClick={()=>void loadBrowse(meta,g,level,pos)}>{g==='other'?'その他':g}</button>:<span key={j} aria-hidden="true"/>)}</div>)}</div><p className="muted">按读音排序；浊音、小假名归入对应清音。</p></details>}
 {local&&meta?.sources.includes('priority')&&<button type="button" className="secondary full-width" onClick={()=>{setLevel('');setPos('');setQuery('');setReading('');void run(meta,'','','','',true)}}>考试学习优先级</button>}
 </div></aside>
 <section ref={resultsRef} className="results" aria-label="检索结果"><div className="result-heading"><span className="eyebrow">VOCABULARY</span><h2>{heading}</h2><div className="tags"><span className="tag">{level||'全部等级'}</span><span className="tag">{posLabel(pos)}</span>{view==='search'&&<span className="tag">全部读音</span>}</div><p className="muted" aria-live="polite">{busy?'正在加载…':pageInfo?'共 '+pageInfo.total.toLocaleString()+' 个词条 · 第 '+pageInfo.page+' / '+totalPages+' 页':hits.length+' 条结果'}</p></div><div className="hit-list">{hits.map(h=><button className={'hit '+(entry?.id===h.id?'selected':'')} key={h.id} onClick={()=>void open(h.id)}><span><strong lang="ja">{h.form}</strong><small lang="ja">{h.reading}</small></span>{h.tier?<span className="tag">{h.tier} · {h.score?.toFixed(1)}</span>:<span className="hit-arrow" aria-hidden="true">›</span>}</button>)}{!busy&&!hits.length&&<p className="empty-small">当前筛选没有结果。可尝试切换读音、等级或词性。</p>}</div>{pageInfo&&pageInfo.total>pageInfo.pageSize&&<div className="kana-pagination"><button type="button" disabled={busy||pageInfo.page===1} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page-1)}>上一页</button><span>{pageInfo.page} / {totalPages}</span><button type="button" disabled={busy||pageInfo.page>=totalPages} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page+1)}>下一页</button></div>}</section>
 <section ref={detailRef} className="detail" aria-label="词条详情" aria-busy={detailBusy}>{!entry?<div className="empty"><div className="empty-symbol" aria-hidden="true">語</div><h2>{detailBusy?'正在加载词条…':'选择一个词汇开始'}</h2><p>{detailBusy?'正在获取释义、例句及相关学习资料。':'从列表中选择词条，查看读音、分义项释义、例句，并加入智能复习。'}</p></div>:<><div className="entryhead"><button type="button" className="mobile-back text-button" onClick={()=>resultsRef.current?.scrollIntoView({block:'start',behavior:'smooth'})}>‹ 返回词汇列表</button><span className="eyebrow">WORD DETAIL · JMdict #{entry.id}</span><h2 lang="ja">{entry.forms.join('・')||entry.readings[0]}</h2><p lang="ja">{entry.readings.join('・')}</p><div className="tags">{entry.levels?.map((x,i)=><span key={i} className="tag">{x.source} · {x.level}</span>)}</div>{incoming&&<p className="info" data-shared-review-confirmation>{incoming.notice}</p>}{meta&&<AddCard key={JSON.stringify([entry.id,incoming?.pair])} meta={meta} entry={entry} initialPair={incoming?.pair}/>}</div>
 {entry.priority&&<div className="info">本地学习优先级：{entry.priority.tier} · {entry.priority.score.toFixed(2)}（P = 待核实考点；非出题概率）</div>}
 <h3 className="section-title">释义与例句</h3>{entry.senses.filter(s=>s.glosses.length||entry.translations?.some(t=>t.master_sense===s.id)).map(s=><article className="sense" key={s.id}><div className="tags"><span className="tag">义项 {s.id}</span>{s.pos.map((p,i)=><span key={i} className="tag">{labels[p]??(p.startsWith('v5')?'五段动词 · '+p:p)}</span>)}</div>{s.restrictions.length>0&&<small>限定：{s.restrictions.map(x=>x.value).join('、')}</small>}{entry.translations?.filter(t=>t.master_sense===s.id).map((t,i)=><p className="zh" key={i}>{t.glosses.map(g=>g.text).join('；')} <small>源译文 · 未独立审校</small></p>)}<p>{s.glosses.map(g=>g.text).join('；')}</p>{s.notes.length>0&&<small>{s.notes.join('；')}</small>}{entry.examples?.filter(e=>e.sense===s.id).map((e,i)=><div className="example" key={i}><div lang="ja">{e.ja}</div><small>{e.en}</small><p className="source">{e.source_type==='tat'&&/^\d+$/.test(e.source_id)?<a href={'https://tatoeba.org/en/sentences/show/'+e.source_id} target="_blank" rel="noreferrer">Tatoeba #{e.source_id}</a>:e.source_type+' '+e.source_id}</p></div>)}</article>)}
 {entry.notes?.length?<><h3>使用区别与搭配</h3>{entry.notes.map(n=><details key={n.id}><summary>{noteNames[n.source_table]??n.source_table} · {n.source_key}</summary>{noteText(n.data).map((line,i)=><p key={i}>{line}</p>)}<small>Tomoshi 源资料 · 未独立审校</small></details>)}</>:null}
 {entry.frequencies&&<><h3>语料频率候选（本地）</h3>{Object.entries(entry.frequencies).map(([u,rows])=><details key={u}><summary>{u} · {rows.length} 个候选</summary>{rows.slice(0,30).map((r,i)=><p key={i}>{r.lemma}（{r.reading}） · {r.pos} · 频次 {r.frequency.toLocaleString()} · PMW {r.pmw.toFixed(2)}</p>)}</details>)}</>}
 {entry.examEvidence?.length?<><h3>考试证据（本地）</h3>{entry.examEvidence.map((e,i)=><p className="evidence" key={i}>{e.session} · {e.role} · {e.evidence_class} · {e.review_status}{e.candidates>1?' · 歧义候选':''}</p>)}</>:null}</>}</section></div></>}
 <footer><h3>数据来源及许可</h3>{meta&&Object.values(meta.credits).map((c,i)=><p key={i}>{c}</p>)}<p><a href="https://www.edrdg.org/">EDRDG</a> · <a href="https://github.com/tomoshi-app/tomoshi-dict-data">Tomoshi 开放数据</a> · <a href="https://github.com/stephenmk/yomitan-jlpt-vocab">社区 JLPT 标签</a> · <a href="https://www.edrdg.org/wiki/Tanaka_Corpus.html">例句来源</a> · <a href={meta?.license??'https://creativecommons.org/licenses/by-sa/4.0/'}>CC BY-SA 4.0</a></p><p>{meta?.modifications??'本地模式只面向本人研究。'} 不代表来源方认可或官方 JLPT 项目。开放版不包含受限考试、BCCWJ、JEV 数据。</p><p>词性分类取自 JMdict 各义项的词性并集，不代表每种读音都具有该词性。例句及中文释义仍需结合语境核对。</p></footer>
 </main>
}

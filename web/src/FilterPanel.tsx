import type {DictionaryModel} from './useDictionaryModel.ts';
import {KANA_ROWS,POS_OPTIONS} from './catalog.ts';
type Props=Pick<DictionaryModel,'meta'|'level'|'pos'|'kana'|'view'|'applyFilters'|'loadBrowse'|'reset'|'setLevel'|'setPos'|'setQuery'|'setReading'|'run'>;
const levels=['N1','N2','N3','N4','N5'];
export function FilterPanel({meta,level,pos,kana,view,applyFilters,loadBrowse,reset,setLevel,setPos,setQuery,setReading,run}:Props){
 return <>
 <aside className="filters" aria-label="词汇分类"><div className="panel-title"><h2>分类筛选</h2><button type="button" className="text-button" disabled={!meta} onClick={reset}>重置</button></div>
 <div className="filter-body"><section className="filter-group"><div className="filter-title"><h3>JLPT 等级</h3></div><div className="level-grid">{['',...levels].map(l=><button type="button" className="filter-chip" key={l} disabled={!meta||!!l&&!(meta.sources.includes('levels')||meta.sources.includes('priority'))} aria-pressed={level===l} onClick={()=>applyFilters(l,pos)}>{l||'全部'}</button>)}</div><p className="muted">社区等级标签，非官方词表</p></section>
 {meta?.posIndex&&<details className="filter-group" open><summary>词性分类</summary><div className="pos-grid">{POS_OPTIONS.map(p=><button type="button" className="filter-chip pos-chip" key={p.id} aria-pressed={pos===p.id} onClick={()=>applyFilters(level,p.id)}>{p.label}{meta.posCounts&&<small>{meta.posCounts[p.id||'all']?.toLocaleString()}</small>}</button>)}</div><p className="muted">数字为全库条目数；兼类词可属于多类。</p></details>}
 {meta?.kanaIndex&&<details className="filter-group kana-index" open><summary>五十音索引</summary>{meta.posIndex&&<button type="button" className="filter-chip full-width" aria-pressed={view==='browse'&&kana==='all'} onClick={()=>void loadBrowse(meta,'all',level,pos)}>全部读音</button>}<div className="kana-grid" lang="ja" role="group" aria-label="五十音索引">{KANA_ROWS.map((line,i)=><div className="kana-line" key={i}>{line.map((g,j)=>g?<button type="button" key={g} className={'kana-key '+(g==='other'?'kana-other':'')} aria-pressed={view==='browse'&&kana===g} onClick={()=>void loadBrowse(meta,g,level,pos)}>{g==='other'?'その他':g}</button>:<span key={j} aria-hidden="true"/>)}</div>)}</div><p className="muted">按读音排序；浊音、小假名归入对应清音。</p></details>}
 {meta?.mode==='local'&&meta?.sources.includes('priority')&&<button type="button" className="secondary full-width" onClick={()=>{setLevel('');setPos('');setQuery('');setReading('');void run(meta,'','','','',true)}}>考试学习优先级</button>}
 </div></aside>

 </>;
}

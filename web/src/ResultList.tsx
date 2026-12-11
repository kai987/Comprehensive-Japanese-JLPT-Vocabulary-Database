import type {DictionaryModel} from './useDictionaryModel.ts';
import {posLabel} from './catalog.ts';
import {meaningSourceLabels} from './chinese-search.ts';
type Props=Pick<DictionaryModel,'meta'|'heading'|'level'|'pos'|'view'|'busy'|'pageInfo'|'hits'|'entry'|'open'|'loadBrowse'|'kana'|'resultsRef'>;
export function ResultList({meta,heading,level,pos,view,busy,pageInfo,hits,entry,open,loadBrowse,kana,resultsRef}:Props){
 const totalPages=pageInfo?Math.max(1,Math.ceil(pageInfo.total/pageInfo.pageSize)):1;
 return <>
 <section ref={resultsRef} className="results" aria-label="检索结果"><div className="result-heading"><span className="eyebrow">VOCABULARY</span><h2>{heading}</h2><div className="tags"><span className="tag">{level||'全部等级'}</span><span className="tag">{posLabel(pos)}</span>{view==='search'&&<span className="tag">全部读音</span>}</div><p className="muted" aria-live="polite">{busy?'正在加载…':pageInfo?'共 '+pageInfo.total.toLocaleString()+' 个词条 · 第 '+pageInfo.page+' / '+totalPages+' 页':hits.length+' 条结果'}</p></div><div className="hit-list">{hits.map(h=><button className={'hit '+(entry?.id===h.id?'selected':'')} key={h.id} onClick={()=>void open(h.id)}><span><strong lang="ja">{h.form}</strong><small lang="ja">{h.reading}</small>{h.matchedMeaning&&<span className="matched-meaning" lang="zh" data-matched-meaning>{h.matchedMeaning}<small>{h.meaningSense?'义项 '+h.meaningSense+' · ':''}{meaningSourceLabels[h.meaningSource??4]}</small></span>}</span>{h.tier?<span className="tag">{h.tier} · {h.score?.toFixed(1)}</span>:<span className="hit-arrow" aria-hidden="true">›</span>}</button>)}{!busy&&!hits.length&&<p className="empty-small">当前筛选没有结果。可尝试切换读音、等级或词性。</p>}</div>{pageInfo&&pageInfo.total>pageInfo.pageSize&&<div className="kana-pagination"><button type="button" disabled={busy||pageInfo.page===1} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page-1)}>上一页</button><span>{pageInfo.page} / {totalPages}</span><button type="button" disabled={busy||pageInfo.page>=totalPages} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page+1)}>下一页</button></div>}</section>

 </>;
}

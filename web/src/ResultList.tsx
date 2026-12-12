import {useUi} from './ui-language.tsx';
import type {DictionaryModel} from './useDictionaryModel.ts';
import {SearchHit} from './SearchHit.tsx';
import {posLabel} from './catalog.ts';
type Props=Pick<DictionaryModel,'meta'|'heading'|'level'|'pos'|'view'|'busy'|'pageInfo'|'hits'|'entry'|'open'|'loadBrowse'|'kana'|'resultsRef'|'applyFilters'>;
export function ResultList({meta,heading,level,pos,view,busy,pageInfo,hits,entry,open,loadBrowse,kana,resultsRef,applyFilters}:Props){
 const {t,lang}=useUi();
 const title=heading.startsWith('英文释义：')?t('英文释义：')+heading.slice(5):
  heading.startsWith('中文释义：')?t('中文释义：')+heading.slice(5):
  heading.startsWith('检索：')?t('检索：')+heading.slice(3):
  heading.startsWith('「')&&heading.endsWith('」行词汇')&&lang!=='zh'?
   (lang==='en'?'Kana · '+kana:'「'+kana+'」の語彙'):t(heading);
 const totalPages=pageInfo?Math.max(1,Math.ceil(pageInfo.total/pageInfo.pageSize)):1;
 return <>
 <section ref={resultsRef} className="results" aria-label={t("检索结果")}><div className="result-heading"><span className="eyebrow">VOCABULARY</span><h2>{title}</h2><div className="tags"><span className="tag">{level||t("全部等级")}</span><span className="tag">{t(posLabel(pos))}</span>{view==='search'&&<span className="tag">{t("全部读音")}</span>}</div><p className="muted" aria-live="polite">{busy?t("正在加载…"):pageInfo?t("共 ")+pageInfo.total.toLocaleString()+t(" 个词条 · 第 ")+pageInfo.page+' / '+totalPages+t(" 页"):lang==='en'&&hits.length===1?'1 result':hits.length+t(" 条结果")}</p></div> {hits[0]?.suggestion&&<p role="status" className="suggestion-note">{t('未找到直接匹配。以下是候选词，请核对读音和词义。')}</p>}
 <div className="hit-list">{hits.map(h=><button className={'hit '+(entry?.id===h.id?'selected':'')} key={h.id} onClick={()=>void open(h.id)}><SearchHit hit={h}/>{h.level&&<span className="tag">{h.level}</span>}{h.tier?<span className="tag">{h.tier} · {h.score?.toFixed(1)}</span>:<span className="hit-arrow" aria-hidden="true">›</span>}</button>)}{!busy&&!hits.length&&<p className="empty-small">{t("当前筛选没有结果。可尝试切换读音、等级或词性。")}{!meta?.offlineLevel&&level&&view==='search'&&<button type="button" className="text-button" onClick={()=>applyFilters('',pos)}>{t("搜索全部等级")}</button>}</p>}</div>{pageInfo&&pageInfo.total>pageInfo.pageSize&&<div className="kana-pagination"><button type="button" disabled={busy||pageInfo.page===1} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page-1)}>{t("上一页")}</button><span>{pageInfo.page} / {totalPages}</span><button type="button" disabled={busy||pageInfo.page>=totalPages} onClick={()=>meta&&void loadBrowse(meta,kana,level,pos,pageInfo.page+1)}>{t("下一页")}</button></div>}</section>

 </>;
}

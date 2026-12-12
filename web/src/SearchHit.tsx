import {useUi} from './ui-language.tsx';
import {meaningSourceLabels} from './chinese-search.ts';
import type {Hit} from './catalog.ts';

export function Highlight({text,query}:{text:string;query?:string}){
 if(!query)return <>{text}</>;
 const needle=query.toLowerCase(),start=text.toLowerCase().indexOf(needle);
 if(start<0)return <>{text}</>;
 return <>{text.slice(0,start)}<mark>{text.slice(start,start+query.length)}</mark>{text.slice(start+query.length)}</>;
}
export function SearchHit({hit:h,compact=false}:{hit:Hit;compact?:boolean}){
 const {t}=useUi();
 const source=h.meaningLanguage==='en'?'JMdict':h.meaningSource!==undefined?t(meaningSourceLabels[h.meaningSource]):'';
 return <span className="hit-body">
  <strong lang="ja">{h.form}</strong><small lang="ja">{h.reading}</small>
  {h.matchedMeaning&&<span className="matched-meaning" data-matched-meaning>
   <span lang={h.meaningLanguage??'zh'}><Highlight text={h.matchedMeaning} query={h.matchedQuery}/></span>
   {(!compact||h.meaningRevised)&&<small>{!!h.meaningSense&&<>{t('义项')} {h.meaningSense} · </>}{source}
    {h.meaningRevised&&<> · {t('AI复核修订，未人工审校')}</>}</small>}
  </span>}
  {h.suggestion&&<small className="hint-kind">{t(h.voicing?'首个假名的清浊音不同':h.suggestion==='base'?'可能的原形':'近似拼写')}</small>}
 </span>;
}

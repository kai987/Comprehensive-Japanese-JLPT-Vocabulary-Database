import type {Entry,Sense} from './catalog.ts';
import type {Pair} from '../public/sdk/v1/client.mjs';
import {Listen} from './Pronunciation.tsx';
import {expressionForSense} from './expression-examples.ts';
import {useUi} from './ui-language.tsx';

export function ExpressionExample({entry,sense,pair}:{entry:Entry;sense:Sense;pair?:Pair}){
 const {t}=useUi();
 const row=expressionForSense(entry,sense,pair);
 if(!row)return null;
 const {form,reading}=row.pair;
 return <section className="sense-examples expression-example" data-expression-example={sense.id}
  data-review={row.reviewStatus} data-target-hash={row.targetHash} aria-label={t('项目补充例句')}>
  <div className="expression-heading">
   <strong>{t('项目补充例句')}</strong>
   <span lang="ja">{form}{form!==reading&&'（'+reading+'）'}</span>
   <small>{t('AI 辅助整理 · 未人工审校')}</small>
  </div>
  {row.caution&&<p className="expression-caution"><strong>{t('用法待核对')} </strong><span lang="zh">{row.caution}</span></p>}
  <div className="example">
   <div lang="ja">{row.ja}</div>
   <div lang="zh">{row.zh}</div>
  </div>
  <Listen key={row.jaHash} reading={row.ja} sentence/>
  <small className="source">{t('仅供学习，不参与语境排序。')} · JMdict #{entry.id}/{sense.id} · CC BY-SA 4.0</small>
 </section>;
}

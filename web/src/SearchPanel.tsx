import {useUi} from './ui-language.tsx';
import {useSyncExternalStore} from 'react';
import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'|'draft'|'busy'|'submit'|'hints'|'setHints'|'meaning'|'chooseMeaning'>;
export function SearchPanel({meta,draft,busy,submit,hints,setHints,meaning,chooseMeaning}:Props){
 const {t}=useUi();
 const {query,reading}=useSyncExternalStore(draft.subscribe,draft.get);
 const supported=meta?.mode==='public'&&meta.chineseSearch===1;
 const label=meaning?t('中文释义'):supported?t('日文或中文释义'):t('日语表记');
 const example=meaning?t('输入中文词义，如 即使'):supported?t('例如 曖昧、あいまい、即使'):t('输入汉字或假名，如 曖昧');
 return <section className="searchbox" aria-label={t("词汇检索")}>
  {supported&&<div className="search-mode" role="group" aria-label={t('检索方式')}>
   <button type="button" aria-pressed={!meaning} onClick={()=>chooseMeaning(false)}>{t('自动（日文优先）')}</button>
   <button type="button" aria-pressed={meaning} onClick={()=>chooseMeaning(true)}>{t('中文释义')}</button>
  </div>}
  <form onSubmit={submit}>
   <label>{label}<input value={query} onChange={e=>draft.set(e.target.value,reading)} placeholder={example} maxLength={100}/></label>
   <label>{t("读音（可选）")}<input value={reading} onChange={e=>draft.set(query,e.target.value)} placeholder="あいまい" maxLength={100}/></label>
   <button disabled={!meta||busy||(meaning&&!query.trim())}>{t("检索词汇")}</button>
  </form>
  <div className="search-options">
   <p className="muted">{meaning?t('按中文释义检索，优先显示完整匹配。最多显示 60 个词条。'):
    supported?t('先查日文表记和读音，未命中时查中文释义。最多显示 60 个词条。'):
    t("按表记或读音前缀检索；可与等级、词性组合。普通检索最多显示 60 条，分类浏览可翻页查看全部。")}</p>
   {!meaning&&<label><input type="checkbox" checked={hints} onChange={event=>setHints(event.target.checked)}/>{t('未命中时显示原形和近似拼写')}</label>}
  </div>
 </section>;
}

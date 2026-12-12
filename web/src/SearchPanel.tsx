import {useUi} from './ui-language.tsx';
import {useSyncExternalStore} from 'react';
import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'|'draft'|'busy'|'submit'|'hints'|'setHints'>;
export function SearchPanel({meta,draft,busy,submit,hints,setHints}:Props){
 const {t}=useUi();
 const {query,reading}=useSyncExternalStore(draft.subscribe,draft.get);
 return <section className="searchbox" aria-label={t("词汇检索")}>
  <form onSubmit={submit}>
   <label>{t("日语表记")}<input value={query} onChange={e=>draft.set(e.target.value,reading)} placeholder={t("输入汉字或假名，如 曖昧")} maxLength={100}/></label>
   <label>{t("读音（可选）")}<input value={reading} onChange={e=>draft.set(query,e.target.value)} placeholder="あいまい" maxLength={100}/></label>
   <button disabled={!meta||busy}>{t("检索词汇")}</button>
  </form>
  <div className="search-options"><p className="muted">{t("按表记或读音前缀检索；可与等级、词性组合。普通检索最多显示 60 条，分类浏览可翻页查看全部。")}</p>
   <label><input type="checkbox" checked={hints} onChange={event=>setHints(event.target.checked)}/>{t('未命中时显示原形和近似拼写')}</label>
  </div>
 </section>;
}

import {useSyncExternalStore} from 'react';
import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'|'draft'|'busy'|'submit'>;
export function SearchPanel({meta,draft,busy,submit}:Props){
 const {query,reading}=useSyncExternalStore(draft.subscribe,draft.get);
 return <section className="searchbox" aria-label="词汇检索">
  <form onSubmit={submit}>
   <label>日语表记<input value={query} onChange={e=>draft.set(e.target.value,reading)} placeholder="输入汉字或假名，如 曖昧" maxLength={100}/></label>
   <label>读音（可选）<input value={reading} onChange={e=>draft.set(query,e.target.value)} placeholder="あいまい" maxLength={100}/></label>
   <button disabled={!meta||busy}>检索词汇</button>
  </form>
  <p className="muted">按表记或读音前缀检索；可与等级、词性组合。普通检索最多显示 60 条，分类浏览可翻页查看全部。</p>
 </section>;
}

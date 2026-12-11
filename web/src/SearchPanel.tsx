import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'|'query'|'reading'|'busy'|'setQuery'|'setReading'|'submit'|'meaning'|'setMeaning'>;
export function SearchPanel({meta,query,reading,busy,setQuery,setReading,submit,meaning,setMeaning}:Props){
 const supported=meta?.mode==='public'&&meta.chineseSearch===1;
 return <section className="searchbox" aria-label="词汇检索">
  {supported&&<div className="search-mode" role="group" aria-label="检索方式"><button type="button" aria-pressed={!meaning} onClick={()=>setMeaning(false)}>自动（日文优先）</button><button type="button" aria-pressed={meaning} onClick={()=>setMeaning(true)}>中文释义</button></div>}
  <form onSubmit={submit}><label>{meaning?'中文释义':'日语表记'}<input value={query} onChange={e=>setQuery(e.target.value)} placeholder={meaning?'输入中文词义，如 准备、暧昧':supported?'输入日文或中文，如 曖昧 / 准备':'输入汉字或假名，如 曖昧'} maxLength={100}/></label><label>读音（可选）<input value={reading} onChange={e=>setReading(e.target.value)} placeholder="あいまい" maxLength={100}/></label><button disabled={!meta||busy||meaning&&!query.trim()}>检索词汇</button></form>
  <p className="muted">{supported?'自动模式优先按日文表记或读音前缀检索，未命中时查中文释义；选择中文释义可直接搜索中文词义，精确及前缀匹配优先。可组合等级、词性和读音。':'按表记或读音前缀检索；可与等级、词性组合。'}普通检索最多显示 60 条，分类浏览可翻页查看全部。</p>
 </section>;
}

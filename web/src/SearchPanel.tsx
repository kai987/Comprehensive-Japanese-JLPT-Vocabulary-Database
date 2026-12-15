import {supported as supportsTopics} from './wlsp/index.ts';
import {useUi} from './ui-language.tsx';
import {useEffect,useId,useRef,useState,useSyncExternalStore} from 'react';
import type {KeyboardEvent} from 'react';
import type {DictionaryModel} from './useDictionaryModel.ts';
import type {Hit,SearchMode} from './catalog.ts';
import {posLabel} from './catalog.ts';
import {search} from './catalog-client.ts';
import {convertQuery} from './chinese-query.ts';
import {recentSearches,rememberSearch,saveSearches} from './search-history.ts';
import type {RecentSearch} from './search-history.ts';
import {sentencePaste} from './context-search.ts';
import {SearchHit} from './SearchHit.tsx';

type Props=Pick<DictionaryModel,'meta'|'draft'|'busy'|'submit'|'hints'|'setHints'|'searchMode'|'chooseMode'|'level'|'pos'|'run'|'open'>&{topics:()=>void;sentence:(text:string)=>void};
const modes={auto:'自动（日文优先）',zh:'中文释义',en:'英文释义'};
export function SearchPanel({meta,draft,busy,submit,hints,setHints,searchMode,chooseMode,level,pos,run,open,sentence,topics}:Props){
 const {t}=useUi();
 const {query,reading}=useSyncExternalStore(draft.subscribe,draft.get);
 const [history,setHistory]=useState(recentSearches);
 const [typing,setTyping]=useState(false),[composing,setComposing]=useState(false);
 const [cursor,setCursor]=useState(-1);
 const [preview,setPreview]=useState<{key:string;hits:Hit[]}>();
 const [privateNotice,setPrivateNotice]=useState(false);
 const [conversionError,setConversionError]=useState(false);
 const input=useRef<HTMLInputElement>(null),recent=useRef<HTMLDetailsElement>(null);
 const id=useId();
 const zh=meta?.mode==='public'&&meta.chineseSearch===1,en=meta?.mode==='public'&&meta.englishSearch===1;
 const supported=(mode:SearchMode)=>mode==='auto'||(mode==='en'?en:zh);
 const explicit=searchMode!=='auto';
 const label=explicit?t(modes[searchMode]):en?t('日文、中文或英文'):zh?t('日文或中文释义'):t('日语表记');
 const example=searchMode==='en'?t('输入英文词义，如 even if'):searchMode==='zh'?t('输入中文词义，如 即使'):
  en?t('例如 曖昧、即使、even if'):zh?t('例如 曖昧、あいまい、即使'):t('输入汉字或假名，如 曖昧');
 const key=JSON.stringify([query,reading,level,pos,searchMode,hints,meta?.version]);
 const enabled=typing&&!busy&&!composing&&meta?.mode==='public'&&!!query.trim()&&
  (!/^[a-z0-9]$/i.test(query.trim())||searchMode==='zh');
 const hits=enabled&&preview?.key===key?preview.hits:[];
 const expanded=hits.length>0;

 useEffect(()=>{
  if(!enabled||!meta)return;
  const controller=new AbortController();
  const timer=setTimeout(()=>{
   void search(meta,query,reading,level,pos,controller.signal,{
    hints,meaning:searchMode==='auto'?false:searchMode,preview:true
   }).then(list=>{
    if(!controller.signal.aborted){setCursor(-1);setPreview({key,hits:list.slice(0,5)})}
   }).catch(()=>{/* The submitted search reports errors and can retry. */});
  },240);
  return ()=>{clearTimeout(timer);controller.abort()};
 },[enabled,key,query,reading,meta,level,pos,searchMode,hints]);
 useEffect(()=>{
  if(expanded&&cursor>=0)document.getElementById(id+'-'+cursor)?.scrollIntoView({block:'nearest'});
 },[cursor,expanded,id]);
 function close(){setTyping(false);setCursor(-1);setPreview(undefined)}
 function save(rows:RecentSearch[]){setHistory(rows);saveSearches(rows)}
 function record(item:RecentSearch={query,reading,level,pos,mode:searchMode}){
  if(meta?.mode==='public')save(rememberSearch(history,item));
 }
 function replay(item:RecentSearch){
  if(!meta)return;
  close();record(item);
  if(recent.current)recent.current.open=false;
  void run(meta,item.query,item.reading,item.level,item.pos,false,'push',item.mode);
 }
 function choose(hit:Hit){
  if(!meta)return;
  close();record();
  // Back returns to the complete submitted results, not an unfinished draft.
  void run(meta,query,reading,level,pos,false,'push',searchMode);
  void open(hit.id);
 }
 function onKey(event:KeyboardEvent<HTMLInputElement>){
  if(composing||event.nativeEvent.isComposing||event.keyCode===229)return;
  if(event.key==='Escape'){close();return}
  if(!expanded)return;
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){
   event.preventDefault();
   setCursor(n=>event.key==='ArrowDown'?(n+1)%hits.length:n<=0?hits.length-1:n-1);
  }else if(event.key==='Enter'&&hits[cursor]){
   event.preventDefault();choose(hits[cursor]);
  }
 }
 async function convert(){
  const original=draft.get();
  try{
   const converted=await convertQuery(original.query);
   if(draft.get()!==original)return;
   draft.set(converted,original.reading);setConversionError(false);
   input.current?.focus();setTyping(true);
  }catch{setConversionError(true)}
 }
 return <section className="searchbox" aria-label={t('词汇检索')}>
  {(zh||en)&&<div className="search-tools">
   <div className="search-mode" role="group" aria-label={t('检索方式')}>
    {(['auto','zh','en'] as const).filter(supported).map(mode=>
     <button type="button" key={mode} aria-pressed={searchMode===mode}
      onClick={()=>{close();setConversionError(false);chooseMode(mode)}}>{t(modes[mode])}</button>)}
   </div>
   {searchMode==='zh'&&<button type="button" className="text-button convert-query" disabled={!query.trim()} onClick={()=>void convert()}>{t('简繁转换')}</button>}
   <button type="button" className="text-button sentence-toggle" data-context-toggle
    onClick={()=>{close();sentence('')}}>{t('句子查词')} →</button>
   {meta&&supportsTopics(meta)&&<button type="button" className="text-button sentence-toggle" data-topics-toggle
    onClick={()=>{close();topics()}}>{t('主题词汇')} →</button>}
   <details className="search-history" ref={recent} onKeyDown={e=>{if(e.key==='Escape')e.currentTarget.open=false}}
    onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))e.currentTarget.open=false}}>
    <summary>{t('最近搜索')}</summary>
    <div className="recent-panel">
     <div className="recent-heading"><small>{t('仅保留在当前标签页')}</small>
      {history.length>0&&<button type="button" className="text-button" onClick={()=>save([])}>{t('清空记录')}</button>}</div>
     {!history.length&&<p className="muted">{t('暂无搜索记录')}</p>}
     {history.map((item,i)=><button key={i} type="button" disabled={!supported(item.mode)} onClick={()=>replay(item)}>
      <strong>{item.query||item.reading}</strong><small>{[t(modes[item.mode]),item.query&&item.reading,item.level,item.pos&&t(posLabel(item.pos))].filter(Boolean).join(' · ')}</small>
     </button>)}
    </div>
   </details>
  </div>}
  {conversionError&&<p role="alert">{t('简繁转换暂不可用')}</p>}
  {privateNotice&&<p role="alert">{t('请在开放学习版中使用句子查词。')}</p>}
  <form onPaste={event=>{
   const value=event.clipboardData.getData('text/plain');
   if(!sentencePaste(value))return;
   event.preventDefault();close();
   if(meta?.mode==='public')sentence(value.slice(0,1000));
   else setPrivateNotice(true);
  }} onSubmit={e=>{if(composing){e.preventDefault();return}close();record();submit(e)}}>
   <div className="query-field">
    <label htmlFor={id+'-input'}>{label}</label>
    <input ref={input} id={id+'-input'} value={query} autoComplete="off" placeholder={example} maxLength={100}
     spellCheck={false} autoCorrect="off"
     role="combobox" aria-autocomplete="list" aria-expanded={expanded} aria-controls={expanded?id:undefined}
     aria-activedescendant={expanded&&cursor>=0?id+'-'+cursor:undefined}
     onChange={e=>{setCursor(-1);setTyping(true);draft.set(e.target.value,reading)}}
     onBlur={close} onKeyDown={onKey} onCompositionStart={()=>setComposing(true)}
     onCompositionEnd={()=>{setComposing(false);setTyping(true)}}/>
    {expanded&&<div className="typeahead" id={id} role="listbox" aria-label={t('搜索建议')}>
     {hits.map((hit,i)=><div key={hit.id} role="option" id={id+'-'+i} aria-selected={cursor===i}
       onMouseDown={e=>e.preventDefault()} onClick={()=>choose(hit)}>
      <SearchHit hit={hit} compact/>{hit.level&&<span className="tag">{hit.level}</span>}
     </div>)}
    </div>}
   </div>
   <label>{t('读音（可选）')}<input value={reading} onChange={e=>draft.set(query,e.target.value)} placeholder="あいまい" maxLength={100}/></label>
   <button disabled={!meta||busy||(explicit&&!query.trim())}>{t('检索词汇')}</button>
  </form>
  <div className="search-options">
   <p className="muted">{searchMode==='en'?t('按英文单词或短语检索，至少输入两个字母。'):searchMode==='zh'?t('按中文释义检索，优先显示完整匹配。最多显示 60 个词条。'):
    en?t('优先匹配日文表记和读音，也可输入中文或英文释义。最多显示 60 个词条。'):
    zh?t('先查日文表记和读音，未命中时查中文释义。最多显示 60 个词条。'):
    t('按表记或读音前缀检索；可与等级、词性组合。普通检索最多显示 60 条，分类浏览可翻页查看全部。')}</p>
   {!explicit&&<label><input type="checkbox" checked={hints} onChange={event=>setHints(event.target.checked)}/>{t('未命中时显示原形和近似拼写')}</label>}
  </div>
 </section>;
}

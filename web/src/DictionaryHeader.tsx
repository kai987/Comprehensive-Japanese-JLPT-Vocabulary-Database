import type {DictionaryModel} from './useDictionaryModel.ts';
import {parseTheme} from './theme.ts';
import {preloadStudy} from './useDictionaryModel.ts';
type Props=Pick<DictionaryModel,'meta'|'theme'|'setTheme'|'mode'|'setMode'>;
export function DictionaryHeader({meta,theme,setTheme,mode,setMode}:Props){
 return <>
 <header className="masthead"><div className="brand"><div className="brand-mark" aria-hidden="true">語</div><div><div className="eyebrow">JLPT VOCABULARY LAB</div><h1>日本語 <span>词汇数据库</span></h1><p>从读音、词性到语境，系统学习日语。</p></div></div>
 <div className="header-tools"><label className="theme-switch">显示主题<select aria-label="显示主题" value={theme} onChange={e=>setTheme(parseTheme(e.target.value))}><option value="system">跟随系统</option><option value="light">☀ 浅色模式</option><option value="dark">☾ 深色模式</option></select></label><div className="status"><span>{meta?.mode==='local'?'本地研究版':'开放学习版'}</span><span>JMdict {meta?.created??'加载中'}</span></div></div></header>
 <div className="overview"><nav className="tabs" aria-label="学习功能"><button type="button" aria-pressed={mode==='dictionary'} onClick={()=>setMode('dictionary')}>词汇浏览</button><button type="button" aria-pressed={mode==='review'} disabled={!meta} onPointerEnter={preloadStudy} onFocus={preloadStudy} onClick={()=>setMode('review')}>智能复习</button></nav><div className="summary-stats">{meta&&<><span><strong>{meta.entries.toLocaleString()}</strong> 词条</span>{meta.levelCount!==undefined&&<span><strong>{meta.levelCount.toLocaleString()}</strong> 等级标签</span>}{meta.exampleCount!==undefined&&<span><strong>{meta.exampleCount.toLocaleString()}</strong> 例句词条</span>}</>}</div></div>

 </>;
}

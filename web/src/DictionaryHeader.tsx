import {NotebookButton} from './NotebookAccess.tsx';
import {useUi} from './ui-language.tsx';
import type {DictionaryModel} from './useDictionaryModel.ts';
import {OfflinePanel} from './OfflinePanel.tsx';
import type {UiLanguage} from './ui-language.tsx';
import {parseTheme} from './theme.ts';
import {preloadStudy} from './useDictionaryModel.ts';
type Props=Pick<DictionaryModel,'meta'|'error'|'theme'|'setTheme'|'mode'|'setMode'>;
export function DictionaryHeader({meta,error,theme,setTheme,mode,setMode}:Props){
 const {t,lang,setLang}=useUi();
 return <>
 <header className="masthead"><div className="brand"><div className="brand-mark" aria-hidden="true">語</div><div><div className="eyebrow">JLPT VOCABULARY LAB</div><h1>{t("日本語")} <span>{t("词汇数据库")}</span></h1><p>{t("从读音、词性到语境，系统学习日语。")}</p></div></div>
 <div className="header-tools">
  <div className="header-controls">
   <label className="theme-switch ui-switch">{t('界面语言')}
    <select aria-label={t('界面语言')} value={lang} onChange={e=>setLang(e.target.value as UiLanguage)}>
     <option value="zh" lang="zh-CN">简体中文</option>
     <option value="ja" lang="ja">日本語</option>
     <option value="en" lang="en">English</option>
    </select>
   </label>
   <label className="theme-switch">{t("显示主题")}<select aria-label={t("显示主题")} value={theme} onChange={e=>setTheme(parseTheme(e.target.value))}><option value="system">{t("跟随系统")}</option><option value="light">{t("☀ 浅色模式")}</option><option value="dark">{t("☾ 深色模式")}</option></select></label>
  </div>
  <div className="status">{(meta?.mode==='public'||(!meta&&error))&&<OfflinePanel meta={meta}/>}<span>{meta?.mode==='local'?t("本地研究版"):t("开放学习版")}</span><span>JMdict {meta?.created??t("加载中")}</span></div></div></header>
 <div className="overview"><nav className="tabs" aria-label={t("学习功能")}><button type="button" aria-pressed={mode==='dictionary'} onClick={()=>setMode('dictionary')}>{t("词汇浏览")}</button><button type="button" aria-pressed={mode==='learn'} disabled={!meta} onClick={()=>setMode('learn')}>{t('分级学习')}</button><button type="button" aria-pressed={mode==='review'} disabled={!meta} onPointerEnter={preloadStudy} onFocus={preloadStudy} onClick={()=>setMode('review')}>{t("智能复习")}</button></nav>{(meta?.mode==='public'||(!meta&&error))&&<NotebookButton/>}<div className="summary-stats">{meta&&<><span><strong>{meta.entries.toLocaleString()}</strong> {t("词条")}</span>{meta.levelCount!==undefined&&<span><strong>{meta.levelCount.toLocaleString()}</strong> {t("等级标签")}</span>}{meta.exampleCount!==undefined&&<span><strong>{meta.exampleCount.toLocaleString()}</strong> {t("例句词条")}</span>}</>}</div></div>

 </>;
}

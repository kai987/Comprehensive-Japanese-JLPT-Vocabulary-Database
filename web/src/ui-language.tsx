import {settingsChanged} from './progress-settings.ts';
import {createContext,useContext,useEffect,useMemo,useState} from 'react';
import type {ReactNode} from 'react';
import {messages} from './messages.ts';

export type UiLanguage='zh'|'ja'|'en';
const key='jlpt-dictionary-ui-language-v1';
function initial():UiLanguage{
 try{
  const lang=localStorage.getItem(key);
  if(lang==='ja'||lang==='en')return lang;
 }catch{}
 return 'zh';
}
function translator(lang:UiLanguage){
 return function translate(text:string):string{
  if(lang==='zh'||!text)return text;
  const source=text.trim();
  if(!Object.hasOwn(messages,source)){
   if(source.startsWith('Error: '))return translate(source.slice(7));
   for(const prefix of ['词典尚未加载：','无法打开词条：','复习历史分叉，保留原库：','独立创建的同词条发生冲突，保留原库：']){
    if(source.startsWith(prefix))return messages[prefix][lang==='ja'?0:1]+translate(source.slice(prefix.length));
   }
   return text;
  }
  return text.replace(source,()=>messages[source][lang==='ja'?0:1]);
 };
}
export const UiContext=createContext({lang:'zh' as UiLanguage,t:translator('zh'),setLang:(_value:UiLanguage)=>{}});
export const useUi=()=>useContext(UiContext);
export function UiProvider({children}:{children:ReactNode}){
 const [lang,setLang]=useState(initial);
 useEffect(()=>{
  const change=()=>setLang(initial());
  window.addEventListener(settingsChanged,change);
  return ()=>window.removeEventListener(settingsChanged,change);
 },[]);
 const value=useMemo(()=>({lang,setLang,t:translator(lang)}),[lang]);
 useEffect(()=>{
  document.documentElement.lang=lang==='zh'?'zh-CN':lang;
  document.title={zh:'日本語词汇数据库',ja:'日本語語彙データベース',en:'Japanese Vocabulary Database'}[lang]+' · JLPT Vocabulary';
  try{if(lang!=='zh'||localStorage.getItem(key)!==null)localStorage.setItem(key,lang)}catch{}
 },[lang]);
 return <UiContext.Provider value={value}>{children}</UiContext.Provider>;
}

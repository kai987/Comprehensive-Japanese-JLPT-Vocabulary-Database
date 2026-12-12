export type Theme='system'|'light'|'dark';
export const THEME_KEY='jlpt-vocab-theme';
export function parseTheme(raw:unknown):Theme{return raw==='light'||raw==='dark'?raw:'system'}
export function effectiveTheme(theme:Theme,dark:boolean):'light'|'dark'{return theme==='system'?(dark?'dark':'light'):theme}
export function readTheme():Theme{try{return parseTheme(localStorage.getItem(THEME_KEY))}catch{return 'system'}}
export function applyTheme(theme:Theme){
 document.documentElement.dataset.theme=theme;
 const query=window.matchMedia('(prefers-color-scheme: dark)');
 const update=()=>{
  const dark=effectiveTheme(theme,query.matches)==='dark';
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content',dark?'#10191d':'#f2f5f3');
 };
 update();query.addEventListener?.('change',update);
 try{if(theme!=='system'||localStorage.getItem(THEME_KEY)!==null)localStorage.setItem(THEME_KEY,theme)}catch{}
 return ()=>query.removeEventListener?.('change',update);
}

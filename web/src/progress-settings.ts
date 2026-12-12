import {progressTransaction,request} from './progress-db.ts';

// Public backup names are deliberately independent of browser storage keys.
export const preferences={
 goal:{key:'jlpt-study-goal-v1',pattern:/^[1-9]\d{0,2}$/},
 level:{key:'jlpt-learning-level-v1',pattern:/^N[1-5]$/},
 definitions:{key:'vocab-definition-language-v1',pattern:/^(ja|zh|en)$/},
 language:{key:'jlpt-dictionary-ui-language-v1',pattern:/^(ja|zh|en)$/},
 theme:{key:'jlpt-vocab-theme',pattern:/^(system|light|dark)$/},
 hints:{key:'jlpt-search-hints',pattern:/^(on|off)$/}
};
export type Setting=keyof typeof preferences;
export type Settings=Partial<Record<Setting,string>>;
export const settingNames=Object.keys(preferences) as Setting[];
export function readSettings():Settings{
 const out:Settings={};
 for(const k of settingNames){
  const {key,pattern}=preferences[k],value=localStorage.getItem(key);
  if(value!==null&&pattern.test(value))out[k]=value;
 }
 return out;
}

export const pendingKey='jlpt-pending-preferences-v1';
export const settingsChanged='jlpt-settings-restored';
export type Pending={previous:Settings;next:Settings};

// The IDB commit is authoritative. Never touch preferences before it succeeds.
// A crash between localStorage writes leaves a durable, replayable outbox.
export async function finishPreferences(){
 await progressTransaction(['settings'],'readwrite',async t=>{
  const s=t.objectStore('settings');
  const pending:Pending|undefined=await request(s.get('preferences'));
  if(!pending){localStorage.removeItem(pendingKey);return}
  const actual=readSettings();
  for(const k of settingNames){
   const v=pending.next[k];
   if(v!==undefined&&actual[k]===pending.previous[k])localStorage.setItem(preferences[k].key,v);
  }
  s.delete('preferences');
 });
 // The next startup checks for outstanding writes before clearing the hint.
}

export async function recoverPreferences(){
 try{
  if(localStorage.getItem(pendingKey))await finishPreferences();
 }catch{/* Keep pending changes available for a retry when storage is writable. */}
}

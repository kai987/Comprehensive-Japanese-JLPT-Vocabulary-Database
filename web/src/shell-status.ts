// A newer tab can be served by a previous release's offline worker. Compare
// the actual hashed application entry, independently of the dictionary hash.
export const refreshEvent='jlpt-refresh-needed';
export type UpdateReason='shell'|'storage'|'blocked'|'asset';
export function requestRefresh(reason:UpdateReason){
 if(typeof window!=='undefined')window.dispatchEvent(new CustomEvent(refreshEvent,{detail:reason}));
}
export function controller(){
 if(typeof navigator==='undefined'||typeof document==='undefined'||!navigator.serviceWorker)return;
 const worker=navigator.serviceWorker.controller;
 if(!worker)return;
 const script=new URL(worker.scriptURL);
 if(script.origin+script.pathname!==new URL('./offline.js',document.baseURI).href)return;
 return worker;
}

export function matchesShell(worker:ServiceWorker,entry:string,timeout=1500){
 return new Promise<boolean>(resolve=>{
  const channel=new MessageChannel();
  const finish=(ok:boolean)=>{
   clearTimeout(timer);channel.port1.close();resolve(ok);
  };
  const timer=setTimeout(()=>finish(false),timeout);
  channel.port1.onmessage=e=>finish(e.data?.type==='jlpt-shell'&&e.data.entry===entry);
  try{worker.postMessage({type:'jlpt-shell'},[channel.port2])}catch{finish(false)}
 });
}

let checked:ServiceWorker|undefined;
let checking:Promise<boolean>|undefined;
export async function currentShell(){
 const worker=controller();
 if(!worker)return true;
 const entry=document.querySelector<HTMLScriptElement>('script[type=module][src]')?.src;
 if(!entry)return false;
 if(worker!==checked||!checking){
  checked=worker;
  checking=matchesShell(worker,entry);
 }
 const ok=await checking;
 if(controller()!==worker)return currentShell();
 return ok;
}

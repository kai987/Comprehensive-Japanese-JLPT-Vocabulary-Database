/** The website uses a dedicated worker for immutable public shards.
 * Shared SDK consumers and loopback/private API calls retain their existing paths.
 */
import {search as directSearch,detail as directDetail,browse as directBrowse} from './catalog.ts';
import type {Manifest,Hit,Entry,BrowsePage,DetailView,SearchOptions} from './catalog.ts';
import {createRequestQueue} from './request-queue.ts';
import {exportPublicInventory,publicInventoryKey} from './public-integrity.ts';
import type {PublicInventoryTransfer} from './public-integrity.ts';
const requests=createRequestQueue(3,32);

export type CatalogRequest=
 | {kind:'search';meta:Manifest;q:string;reading:string;level:string;pos:string;options?:SearchOptions}
 | {kind:'detail';meta:Manifest;id:number;view?:DetailView}
 | {kind:'browse';meta:Manifest;group:string;level:string;page:number;pos:string};
export type WorkerRequest={id:number;base:string;request:CatalogRequest;inventory?:PublicInventoryTransfer};
export type WorkerReply={id:number;value:Hit[]|Entry|BrowsePage}|{id:number;error:string};
type Pending={resolve:(value:unknown)=>void;reject:(reason:Error)=>void;timer:ReturnType<typeof setTimeout>};
let worker:Worker|undefined,disabled=false,sequence=0;
// This is only a send hint. Worker eviction still uses verified network reads.
const sentInventories=new Map<string,true>();
const pending=new Map<number,Pending>();
function stop(reason:string){
 worker?.terminate();worker=undefined;disabled=true;sentInventories.clear();
 for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error(reason))}
 pending.clear();
}
function instance(){
 if(disabled||typeof Worker==='undefined'||typeof document==='undefined')return;
 if(worker)return worker;
 try{
  worker=new Worker(new URL('./catalog.worker.ts',import.meta.url),{type:'module'});
  sentInventories.clear();
  worker.onmessage=({data}:MessageEvent<WorkerReply>)=>{
   const p=pending.get(data.id);if(!p)return;
   pending.delete(data.id);clearTimeout(p.timer);
   if('error' in data)p.reject(new Error(data.error));else p.resolve(data.value);
  };
  worker.onerror=()=>stop('后台词库加载失败，请重试（将使用普通加载模式）');
  worker.onmessageerror=()=>stop('后台词库响应无效，请重试');
  return worker;
 }catch{disabled=true;return}
}
function request<T>(r:CatalogRequest,fallback:()=>Promise<T>):Promise<T>{
 if(r.meta.mode!=='public')return fallback();
 const w=instance();if(!w)return fallback();
 return new Promise<T>((resolve,reject)=>{
  const id=++sequence;
  const timer=setTimeout(()=>stop('词库加载超时，请重试'),60000);
  pending.set(id,{resolve:v=>resolve(v as T),reject,timer});
  void (async()=>{
   const base=new URL('./data/',document.baseURI).href,key=r.meta.integrityHash?publicInventoryKey(base,r.meta):undefined;
   let inventory=key&&!sentInventories.has(key)?await exportPublicInventory(base,r.meta):undefined;
   if(worker!==w||!pending.has(id))return;
   // Concurrent first requests share the main cache load. Only the first send
   // carries bytes; following worker messages wait for that seed to validate.
   if(key&&sentInventories.has(key))inventory=undefined;
   try{w.postMessage({id,base,request:r,...(inventory?{inventory}:{})} satisfies WorkerRequest,inventory?[inventory.bytes.buffer as ArrayBuffer]:[])}
   catch{stop('后台词库启动失败，请重试');return}
   if(key){sentInventories.delete(key);sentInventories.set(key,true);while(sentInventories.size>2)sentInventories.delete(sentInventories.keys().next().value!)}
  })().catch(e=>{
   const p=pending.get(id);if(!p)return;pending.delete(id);clearTimeout(p.timer);p.reject(e instanceof Error?e:new Error(String(e)));
  });
 });
}
export function search(meta:Manifest,q:string,reading:string,level:string,pos='',signal?:AbortSignal,options:SearchOptions={}){
 return requests.run(()=>request<Hit[]>({kind:'search',meta,q,reading,level,pos,options},()=>directSearch(meta,q,reading,level,pos,signal,options)),signal);
}
export function detail(meta:Manifest,id:number,signal?:AbortSignal,view:DetailView='dictionary'){
 return requests.run(()=>request<Entry>({kind:'detail',meta,id,view},()=>directDetail(meta,id,signal,view)),signal);
}
export function browse(meta:Manifest,group:string,level:string,page=1,pos='',signal?:AbortSignal){
 return requests.run(()=>request<BrowsePage>({kind:'browse',meta,group,level,page,pos},()=>directBrowse(meta,group,level,page,pos,signal)),signal);
}

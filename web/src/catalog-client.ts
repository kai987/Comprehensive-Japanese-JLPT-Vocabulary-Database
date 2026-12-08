/** The website uses a dedicated worker for immutable public shards.
 * Shared SDK consumers and loopback/private API calls retain their existing paths.
 */
import {search as directSearch,detail as directDetail,browse as directBrowse} from './catalog.ts';
import type {Manifest,Hit,Entry,BrowsePage} from './catalog.ts';
import {createRequestQueue} from './request-queue.ts';
const requests=createRequestQueue(3,32);

export type CatalogRequest=
 | {kind:'search';meta:Manifest;q:string;reading:string;level:string;pos:string}
 | {kind:'detail';meta:Manifest;id:number}
 | {kind:'browse';meta:Manifest;group:string;level:string;page:number;pos:string};
export type WorkerRequest={id:number;base:string;request:CatalogRequest};
export type WorkerReply={id:number;value:Hit[]|Entry|BrowsePage}|{id:number;error:string};
type Pending={resolve:(value:unknown)=>void;reject:(reason:Error)=>void;timer:ReturnType<typeof setTimeout>};
let worker:Worker|undefined,disabled=false,sequence=0;
const pending=new Map<number,Pending>();
function stop(reason:string){
 worker?.terminate();worker=undefined;disabled=true;
 for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error(reason))}
 pending.clear();
}
function instance(){
 if(disabled||typeof Worker==='undefined'||typeof document==='undefined')return;
 if(worker)return worker;
 try{
  worker=new Worker(new URL('./catalog.worker.ts',import.meta.url),{type:'module'});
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
  try{w.postMessage({id,base:new URL('./data/',document.baseURI).href,request:r} satisfies WorkerRequest)}
  catch{stop('后台词库启动失败，请重试')}
 });
}
export function search(meta:Manifest,q:string,reading:string,level:string,pos='',signal?:AbortSignal){
 return requests.run(()=>request<Hit[]>({kind:'search',meta,q,reading,level,pos},()=>directSearch(meta,q,reading,level,pos,signal)),signal);
}
export function detail(meta:Manifest,id:number,signal?:AbortSignal){
 return requests.run(()=>request<Entry>({kind:'detail',meta,id},()=>directDetail(meta,id,signal)),signal);
}
export function browse(meta:Manifest,group:string,level:string,page=1,pos='',signal?:AbortSignal){
 return requests.run(()=>request<BrowsePage>({kind:'browse',meta,group,level,page,pos},()=>directBrowse(meta,group,level,page,pos,signal)),signal);
}

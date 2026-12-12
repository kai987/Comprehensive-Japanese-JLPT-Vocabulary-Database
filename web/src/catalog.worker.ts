import {search,detail,browse,setPublicDataBase} from './catalog.ts';
import type {WorkerRequest,WorkerReply} from './catalog-client.ts';
import {adoptPublicInventory,publicInventoryKey} from './public-integrity.ts';
const scope=self as unknown as {onmessage:(event:MessageEvent<WorkerRequest>)=>void;postMessage:(value:WorkerReply)=>void};
const seeding=new Map<string,Promise<void>>();
let boundBase:string|undefined;
scope.onmessage=async({data})=>{
 const {id,base,request:r}=data;
 try{
  if(r.meta.mode!=='public')throw new Error('Only public catalog work belongs in the worker');
  const canonical=new URL(base).href;
  if(boundBase!==undefined&&boundBase!==canonical)throw new Error('Worker catalog base changed');
  const key=r.meta.integrityHash?publicInventoryKey(base,r.meta):undefined;
  let ready=key?seeding.get(key):undefined;
  if(data.inventory!==undefined){
   ready=adoptPublicInventory(base,r.meta,data.inventory);
   if(key){seeding.delete(key);seeding.set(key,ready);while(seeding.size>2)seeding.delete(seeding.keys().next().value!)}
  }
  if(ready)try{await ready}finally{if(key&&seeding.get(key)===ready)seeding.delete(key)}
  // A worker belongs to one page base. Keep the global catalog loader stable
  // even when differently keyed messages arrive during async seed validation.
  if(boundBase!==undefined&&boundBase!==canonical)throw new Error('Worker catalog base changed');
  boundBase=canonical;setPublicDataBase(canonical);
  const value=r.kind==='search'?await search(r.meta,r.q,r.reading,r.level,r.pos,undefined,r.options)
   :r.kind==='detail'?await detail(r.meta,r.id,undefined,r.view):await browse(r.meta,r.group,r.level,r.page,r.pos);
  scope.postMessage({id,value});
 }catch(e){scope.postMessage({id,error:e instanceof Error?e.message:String(e)})}
};

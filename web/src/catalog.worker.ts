import {search,detail,browse,setPublicDataBase} from './catalog.ts';
import type {WorkerRequest,WorkerReply} from './catalog-client.ts';
const scope=self as unknown as {onmessage:(event:MessageEvent<WorkerRequest>)=>void;postMessage:(value:WorkerReply)=>void};
scope.onmessage=async({data})=>{
 const {id,base,request:r}=data;
 try{
  // Every message is sent by our own website and uses its document base.
  setPublicDataBase(base);
  if(r.meta.mode!=='public')throw new Error('Only public catalog work belongs in the worker');
  const value=r.kind==='search'?await search(r.meta,r.q,r.reading,r.level,r.pos)
   :r.kind==='detail'?await detail(r.meta,r.id):await browse(r.meta,r.group,r.level,r.page,r.pos);
  scope.postMessage({id,value});
 }catch(e){scope.postMessage({id,error:e instanceof Error?e.message:String(e)})}
};

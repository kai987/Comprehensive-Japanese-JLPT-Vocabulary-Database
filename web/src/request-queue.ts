/** Bound active work and discard obsolete queued work.
 * Active shared shard requests may finish to populate the immutable cache;
 * their slot stays occupied until the operation actually settles.
 */
export function abortError(){return new DOMException('Request cancelled','AbortError')}
export function createRequestQueue(limit=3,maxQueued=32){
 if(!Number.isInteger(limit)||limit<1||!Number.isInteger(maxQueued)||maxQueued<0)throw new Error('Invalid request limits');
 type Task={start:()=>void;cancel:()=>void};
 const queue:Task[]=[];let active=0;
 function drain(){while(active<limit&&queue.length)queue.shift()!.start()}
 function run<T>(work:()=>Promise<T>,signal?:AbortSignal):Promise<T>{
  if(signal?.aborted)return Promise.reject(abortError());
  if(active>=limit&&queue.length>=maxQueued)return Promise.reject(new Error('请求过多，请重试'));
  return new Promise<T>((resolve,reject)=>{
   let started=false,settled=false;
   const cleanup=()=>signal?.removeEventListener('abort',task.cancel);
   const finish=(callback:()=>void)=>{if(!settled){settled=true;cleanup();callback()}};
   const task:Task={
    start(){
     if(settled)return;
     if(signal?.aborted){task.cancel();return}
     started=true;active++;
     Promise.resolve().then(()=>{if(signal?.aborted)throw abortError();return work()})
      .then(v=>finish(()=>resolve(v)),e=>finish(()=>reject(e)))
      .finally(()=>{active--;drain()});
    },
    cancel(){
     if(!started){const i=queue.indexOf(task);if(i>=0)queue.splice(i,1)}
     finish(()=>reject(abortError()));
    }
   };
   signal?.addEventListener('abort',task.cancel,{once:true});
   if(active<limit)task.start();else queue.push(task);
  });
 }
 return {run,stats:()=>({active,queued:queue.length})};
}
export function createLatestRequest(){
 let controller:AbortController|undefined;
 return {start(){controller?.abort();controller=new AbortController();return controller.signal},cancel(){controller?.abort();controller=undefined}};
}

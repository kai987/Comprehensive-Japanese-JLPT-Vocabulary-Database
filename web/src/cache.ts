/** Async LRU for immutable, version-addressed public data.
 * Pending requests are shared, independently of the completed cache.
 * Optional weight is a row-count budget, not a promise about JS heap bytes.
 */ 
export function createAsyncLru<T>(capacity:number,options?:{maxWeight:number;weight:(value:T)=>number}){
 if(!Number.isInteger(capacity)||capacity<1||options&&(!Number.isFinite(options.maxWeight)||options.maxWeight<1))throw new Error('Invalid cache capacity');
 const values=new Map<string,{value:T;weight:number}>(),pending=new Map<string,Promise<T>>();
 let retained=0;
 return {
  get(key:string,load:()=>Promise<T>):Promise<T>{
   const hit=values.get(key);
   if(hit){values.delete(key);values.set(key,hit);return Promise.resolve(hit.value)}
   const existing=pending.get(key);if(existing)return existing;
   const promise=Promise.resolve().then(load).then(value=>{
    const weight=options?options.weight(value):1;
    if(!Number.isFinite(weight)||weight<0)throw new Error('Invalid cache weight');
    if(options&&weight>options.maxWeight)return value;
    values.set(key,{value,weight});retained+=weight;
    while(values.size>capacity||options&&retained>options.maxWeight){
     const oldest=values.keys().next().value!;
     retained-=values.get(oldest)!.weight;values.delete(oldest);
    }
    return value
   }).finally(()=>{if(pending.get(key)===promise)pending.delete(key)});
   pending.set(key,promise);return promise
  }
 }
}

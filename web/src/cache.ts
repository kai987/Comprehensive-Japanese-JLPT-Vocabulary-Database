/** Small async LRU for immutable, version-addressed public data.
 * Pending requests are shared but not counted as completed cache entries.
 * Failed requests are never retained.
 */
export function createAsyncLru<T>(capacity:number){
 if(!Number.isInteger(capacity)||capacity<1)throw new Error('Invalid cache capacity');
 const values=new Map<string,T>(),pending=new Map<string,Promise<T>>();
 return {
  get(key:string,load:()=>Promise<T>):Promise<T>{
   if(values.has(key)){const value=values.get(key)!;values.delete(key);values.set(key,value);return Promise.resolve(value)}
   const existing=pending.get(key);if(existing)return existing;
   const promise=Promise.resolve().then(load).then(value=>{
    values.set(key,value);
    while(values.size>capacity)values.delete(values.keys().next().value!);
    return value
   }).finally(()=>{if(pending.get(key)===promise)pending.delete(key)});
   pending.set(key,promise);return promise
  }
 }
}

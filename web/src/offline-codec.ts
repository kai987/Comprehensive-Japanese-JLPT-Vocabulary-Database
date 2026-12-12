import {checked,offlineBytes} from './public-integrity.ts';
import type {Proof} from './public-integrity.ts';

export const canInflate=()=>typeof DecompressionStream!=='undefined';
export const canCompress=()=>canInflate()&&typeof CompressionStream!=='undefined';
const codec='X-JLPT-Codec';
const minimum=2048;
type Payload={data:Uint8Array<ArrayBuffer>;gzip:boolean};

// Bound both the transport and decoded sizes. In particular, never inflate
// arbitrary GZIP content into an unbounded arrayBuffer.
async function exact(stream:ReadableStream<Uint8Array>,size:number){
 const reader=stream.getReader(),raw=new Uint8Array(size);
 let n=0;
 try{
  for(;;){
   const {done,value}=await reader.read();
   if(done)break;
   if(n+value.length>size)throw Error('Oversized offline file');
   raw.set(value,n);n+=value.length;
  }
  if(n!==size)throw Error('truncated');
  return raw;
 }finally{await reader.cancel().catch(()=>{})}
}

async function verifiedGzip(data:Uint8Array<ArrayBuffer>,file:Proof):Promise<Payload>{
 const decoded=new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'));
 await checked(await exact(decoded,file.bytes),file);
 return {data,gzip:true};
}
async function compact(data:Uint8Array<ArrayBuffer>):Promise<Payload>{
 if(data.length>=minimum&&canCompress()){
  const body=new Blob([data]).stream().pipeThrough(new CompressionStream('gzip'));
  const packed=new Uint8Array(await new Response(body).arrayBuffer());
  if(packed.length<data.length)return {data:packed,gzip:true};
 }
 return {data,gzip:false};
}

export function storedResponse({data,gzip}:Payload){
 const headers=new Headers({'Content-Type':gzip?'application/octet-stream':'application/json','X-JLPT-Size':String(data.length)});
 if(gzip)headers.set(codec,'gzip');
 return new Response(data,{headers});
}

// Validate both the stored representation and its decoded bytes. Size errors
// stay distinct from an absent response or a same-size digest mismatch.
export async function decodeStored(response:Response|undefined,max:number){
 if(!response?.ok||!response.body)throw Error('missing');
 const length=response.headers.get('X-JLPT-Size');
 const size=length===null?undefined:Number(length);
 if(size!==undefined&&(!Number.isSafeInteger(size)||size<1||size>max))throw Error('altered');
 const data=size===undefined?new Uint8Array(await response.arrayBuffer()):await exact(response.body,size);
 if(data.length>max)throw Error('altered');
 if(response.headers.get(codec)!=='gzip')return data;
 const stream=new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'));
 const reader=stream.getReader();
 const chunks:Uint8Array[]=[];
 let total=0;
 try{
  for(;;){
   const {done,value}=await reader.read();
   if(done)break;
   total+=value.length;
   if(total>max)throw Error('altered');
   chunks.push(value);
  }
 }finally{await reader.cancel().catch(()=>{})}
 const raw=new Uint8Array(total);
 let i=0;
 for(const chunk of chunks){raw.set(chunk,i);i+=chunk.length}
 return raw;
}

export async function verifyStored(response:Response|undefined,file:Proof){
 if(!response?.ok||!response.body)throw Error('missing');
 const packed=response.headers.get(codec)==='gzip';
 const expected=packed?Number(response.headers.get('X-JLPT-Size')):file.bytes;
 if(!Number.isSafeInteger(expected)||expected<1||expected>Math.max(file.bytes,file.packedBytes??0))throw Error('altered');
 const payload=await exact(response.body,expected);
 if(packed)await verifiedGzip(payload,file);
 else await checked(payload,file);
}

export async function reusable(response:Response|undefined,file:Proof):Promise<Payload|undefined>{
 if(!response?.ok||!response.body)return;
 try{
  if(response.headers.get(codec)==='gzip'){
   const size=Number(response.headers.get('X-JLPT-Size'));
   if(!Number.isSafeInteger(size)||size<1||size>Math.max(file.bytes,file.packedBytes??0))return;
   return await verifiedGzip(await exact(response.body,size),file);
  }
  const raw=await exact(response.body,file.bytes);
  await checked(raw,file);
  return await compact(raw);
 }catch{
  // A stale or evicted shard is a cache miss. Only verified bytes are copied.
  return;
 }
}

export async function downloadFile(url:string,file:Proof,signal:AbortSignal){
 if(file.packedBytes===undefined){
  const raw=await offlineBytes(url,file,signal);
  if(!raw)throw Error('Missing offline data');
  return compact(raw);
 }
 const response=await fetch(url+'.bin',{signal:AbortSignal.any([signal,AbortSignal.timeout(45000)]),cache:'no-store',redirect:'error'});
 if(!response.ok||!response.body)throw Error('network');
 const packed=await exact(response.body,file.packedBytes);
 return verifiedGzip(packed,file);
}

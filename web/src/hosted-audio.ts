export const audioOrigin='https://jlpt-morioki-audio.kai987.workers.dev';
const base='./morioki/v1/';
const hash=/^[0-9a-f]{64}$/;
const limit=4*1024*1024;
type Index={pack:string;size:number;clips:Record<string,[number,number,string]>};
type Kind='reading'|'sentence'|'dictation';
type Roots=Record<Kind,readonly string[]>;
const cache=new Map<string,Index>();

async function sha(bytes:ArrayBuffer){
 const data=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
 return Array.from(data,b=>b.toString(16).padStart(2,'0')).join('');
}

export function audioKey(kind:Kind,text:string){
 // Dictation prompts retain the original kana namespace and their own media pack.
 const prefix=kind==='sentence'?kind:'reading';
 return sha(new TextEncoder().encode(prefix+'\n'+text).buffer);
}

// Accept a bounded full response on static hosts that ignore Range.
async function read(response:Response,max:number){
 const reader=response.body?.getReader();
 if(!reader||!response.ok)throw Error('audio-offline');
 let length=0;
 const chunks:Uint8Array[]=[];
 for(;;){
  const part=await reader.read();
  if(part.done)break;
  length+=part.value.length;
  if(length>max){
   await reader.cancel();
   throw Error('oversized-audio');
  }
  chunks.push(part.value);
 }
 const bytes=new Uint8Array(length);
 let offset=0;
 for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length}
 return bytes.buffer;
}

export async function hostedAudio(kind:Kind,text:string,signal:AbortSignal,roots?:Roots){
 const key=await audioKey(kind,text);
 const manifest:Roots=roots??(await import('./morioki-packs.json',{with:{type:'json'}})).default;
 const ids=manifest[kind];
 const root=ids[Math.floor(parseInt(key.slice(0,3),16)*ids.length/4096)];
 if(!hash.test(root))throw Error('audio-manifest');
 const options:RequestInit={credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',signal};
 let index=cache.get(root);
 if(!index){
  const raw=await read(await fetch(base+root+'.json',options),65536);
  if(await sha(raw)!==root)throw Error('audio-index');
  const value:Index=JSON.parse(new TextDecoder().decode(raw));
  if(!hash.test(value.pack)||!Number.isSafeInteger(value.size)||value.size<=0||value.size>limit||!value.clips)
   throw Error('audio-metadata');
  index=value;
  if(cache.size>=12)cache.delete(cache.keys().next().value!);
  cache.set(root,index);
 }
 if(!Object.hasOwn(index.clips,key))return;
 const [offset,length,expected]=index.clips[key];
 const end=offset+length-1;
 if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(length)||
    length<=0||length>262144||end>=index.size||!hash.test(expected))throw Error('audio-bounds');
 const url=(kind==='dictation'?base:audioOrigin+'/v1/')+index.pack+'.bin';
 const response=await fetch(url,{...options,headers:{Range:'bytes='+offset+'-'+end}});
 let bytes:ArrayBuffer;
 if(response.status===206){
  if(response.headers.get('Content-Range')!=='bytes '+offset+'-'+end+'/'+index.size)throw Error('audio-range');
  bytes=await read(response,length);
 }else if(response.status===200){
  const body=await read(response,index.size);
  if(body.byteLength!==index.size||await sha(body)!==index.pack)throw Error('audio-pack');
  bytes=body.slice(offset,end+1);
 }else throw Error('audio-offline');
 if(bytes.byteLength!==length||await sha(bytes)!==expected)throw Error('audio-integrity');
 signal.throwIfAborted();
 return bytes;
}

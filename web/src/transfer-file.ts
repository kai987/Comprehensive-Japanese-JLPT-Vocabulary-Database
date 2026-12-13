// Binary envelope v1. Web Crypto handles all cryptography. Only fixed
// algorithm identifiers, lengths and fresh random parameters are public.
const magic=new TextEncoder().encode('JLPTXFER');
const version=1,suite=1,rounds=600000;
const prefix=18,saltSize=16,ivSize=12,tagSize=16;
export const headerSize=prefix+saltSize+ivSize;
export const maxTransferBytes=16*1024*1024;
export const maxFileBytes=maxTransferBytes+headerSize+tagSize;
export const canTransfer=()=>(typeof window==='undefined'||window.isSecureContext)&&typeof crypto!=='undefined'&&!!crypto.subtle&&typeof crypto.getRandomValues==='function';
export const validPassphrase=(s:string)=>s.length<=256&&Array.from(s.trim()).length>=12&&!/[\uD800-\uDFFF]/u.test(s);

type Bytes=Uint8Array<ArrayBuffer>;
function valid(ok:boolean){
 if(!ok)throw Error('invalid-transfer');
}
function parameters(header:Bytes,size:number){
 valid(header.byteLength===headerSize&&magic.every((v,i)=>v===header[i]));
 const view=new DataView(header.buffer,header.byteOffset,header.byteLength);
 valid(header[8]===version&&header[9]===suite&&view.getUint32(10)===rounds);
 valid(view.getUint32(14)===size-headerSize&&size<=maxFileBytes&&size>headerSize+tagSize);
 return {salt:header.slice(prefix,prefix+saltSize),cipher:{name:'AES-GCM',iv:header.slice(prefix+saltSize),additionalData:header,tagLength:128}};
}

async function derive(password:string,salt:Bytes,usage:'encrypt'|'decrypt'){
 valid(validPassphrase(password));
 const bytes=new TextEncoder().encode(password);
 try{
  const material=await crypto.subtle.importKey('raw',bytes,'PBKDF2',false,['deriveKey']);
  return await crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:rounds,hash:'SHA-256'},material,
   {name:'AES-GCM',length:256},false,[usage]);
 }finally{bytes.fill(0)}
}

export async function sealTransfer(plain:Bytes,password:string){
 valid(canTransfer()&&plain.length>0&&plain.length<=maxTransferBytes);
 const header=new Uint8Array(headerSize);
 header.set(magic);header[8]=version;header[9]=suite;
 const view=new DataView(header.buffer);
 view.setUint32(10,rounds);view.setUint32(14,plain.length+tagSize);
 crypto.getRandomValues(header.subarray(prefix,prefix+saltSize));
 crypto.getRandomValues(header.subarray(prefix+saltSize));
 const {salt,cipher}=parameters(header,headerSize+plain.length+tagSize);
 const key=await derive(password,salt,'encrypt');
 const encrypted=await crypto.subtle.encrypt(cipher,key,plain);
 return new Blob([header,encrypted],{type:'application/octet-stream'});
}

export async function unsealTransfer(file:Blob,password:string):Promise<Bytes>{
 // No file-supplied allocation size, algorithm, iteration count or tag length.
 // Validate the fixed prefix before reading the body or deriving a key.
 const size=file.size;
 valid(canTransfer()&&Number.isSafeInteger(size)&&size>headerSize+tagSize&&size<=maxFileBytes);
 const header=new Uint8Array(await file.slice(0,headerSize).arrayBuffer());
 const {salt,cipher}=parameters(header,size);
 const body=await file.slice(headerSize).arrayBuffer();
 valid(body.byteLength===size-headerSize);
 const key=await derive(password,salt,'decrypt');
 return new Uint8Array(await crypto.subtle.decrypt(cipher,key,body));
}

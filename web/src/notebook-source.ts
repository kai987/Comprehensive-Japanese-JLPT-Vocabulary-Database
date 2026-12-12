import type {Entry,Manifest} from './catalog.ts';
import type {Word} from './notebook.ts';
import {offlineState,savedManifest,useSaved} from './pack-registry.ts';
import {checked,offlinePlan} from './public-integrity.ts';
import {decodeStored} from './offline-codec.ts';

// A browser can retain a public manifest even after the last offline pack
// was removed. Never infer offline availability from that header alone.
export async function notebookScope(meta?:Manifest):Promise<Manifest|undefined>{
 if(!meta||!meta.integrityHash)return;
 if(navigator.onLine&&!meta.offlineLevel&&!useSaved())return meta;
 try{
  const pack=(await offlineState()).packs.find(p=>p.hash===meta.integrityHash&&p.level===meta.offlineLevel);
  if(pack&&(await savedManifest(pack)).meta.snapshot===meta.snapshot)return meta;
 }catch{/* Only the dictionary is unavailable. Notes stay accessible. */}
}

// A notebook read must never turn a private list into a series of shard
// requests. Only use a dictionary entry already open, or this scope's cache.
export async function cachedWord(meta:Manifest,word:Word):Promise<Entry|'outside'|'missing'|'unavailable'>{
 try{
  const pack=(await offlineState()).packs.find(p=>p.hash===meta.integrityHash&&p.level===meta.offlineLevel);
  if(!pack)return 'unavailable';
  const {meta:saved,base,cache}=await savedManifest(pack);
  if(saved.snapshot!==meta.snapshot)return 'unavailable';
  const {files,inventory}=await offlinePlan(base,saved);
  const logical='entries/'+word.entryId%1024+'.json';
  const level=saved.offlineLevel;
  const group=level?JSON.parse(new TextDecoder().decode(inventory)).groups[logical]:undefined;
  if(level&&group===undefined)return 'outside';
  const path=saved.version+'/'+(level?'blocks/'+group+'.json':logical);
  const proof=files.find(f=>f.path===path);
  if(!proof)return 'unavailable';
  const raw=await decodeStored(await cache.match(base+path),Math.max(proof.bytes,proof.packedBytes??0));
  await checked(raw,proof);
  const payload=JSON.parse(new TextDecoder().decode(raw));
  const rows:Entry[]=level?payload[logical]:payload;
  const found=rows.find(e=>e.id===word.entryId);
  if(!found)return level?'outside':'missing';
  if(level&&!found.levels?.some(l=>l.level===level))return 'outside';
  return found;
 }catch{return 'unavailable'}
}

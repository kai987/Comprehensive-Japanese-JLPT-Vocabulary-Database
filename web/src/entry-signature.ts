import type {Entry} from './catalog.ts';

export async function signature(entry:Entry){
 if(!entry.pairs)throw new Error('词条缺少表记与读音对应关系，请更新词典数据');
 const v=JSON.stringify({id:entry.id,forms:entry.forms,readings:entry.readings,pairs:entry.pairs,senses:entry.senses});
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(v))),x=>x.toString(16).padStart(2,'0')).join('');
}

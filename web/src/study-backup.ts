import {backup,parseBackup,MAX_BACKUP_CARDS} from './review.ts';
import type {StudyCard} from './review.ts';

/** The same byte budget is used for generated volumes and file imports. */
export const BACKUP_MAX_BYTES=25*1024*1024;
const encoder=new TextEncoder();
export type BackupVolume={filename:string;text:string;bytes:number;cards:number};

export function createBackupVolumes(cards:readonly StudyCard[],maxBytes=BACKUP_MAX_BYTES):BackupVolume[]{
 if(!Number.isSafeInteger(maxBytes)||maxBytes<=0||maxBytes>BACKUP_MAX_BYTES)throw new Error('备份分卷大小无效');
 const {cards:unused,...header}=backup([]);
 const prefix=JSON.stringify(header).slice(0,-1)+',"cards":[',suffix=']}',overhead=encoder.encode(prefix+suffix).byteLength;
 if(overhead>maxBytes)throw new Error('备份分卷大小不足');
 const volumes:BackupVolume[]=[],seen=new Set<string>();
 let rows:string[]=[],bytes=overhead;
 function finish(){volumes.push({filename:'',text:prefix+rows.join(',')+suffix,bytes,cards:rows.length});rows=[];bytes=overhead}
 for(const input of cards){
  // Validate and sanitize once before emitting any download. A volume remains
  // a regular schema-1 backup and needs no special restore/migration path.
  const card=parseBackup(backup([input]))[0]!;
  if(seen.has(card.key))throw new Error('备份有重复词条');seen.add(card.key);
  const row=JSON.stringify(card),size=encoder.encode(row).byteLength;
  if(size+overhead>maxBytes)throw new Error('单张卡片超过备份分卷大小');
  if(rows.length&&(bytes+1+size>maxBytes||rows.length>=MAX_BACKUP_CARDS))finish();
  bytes+=size+(rows.length?1:0);rows.push(row);
 }
 if(rows.length||!volumes.length)finish();
 return volumes.map((volume,i)=>({...volume,filename:volumes.length===1?'jlpt-study-backup.json':
  `jlpt-study-backup-part-${String(i+1).padStart(3,'0')}-of-${String(volumes.length).padStart(3,'0')}.json`}));
}

export async function readBackupFile(file:Pick<File,'size'|'text'>){
 if(!Number.isSafeInteger(file.size)||file.size<0||file.size>BACKUP_MAX_BYTES)throw new Error('备份超过25 MiB；请分别导入导出的分卷');
 return JSON.parse(await file.text()) as unknown;
}

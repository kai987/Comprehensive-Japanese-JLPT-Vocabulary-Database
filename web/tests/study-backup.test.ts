import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import {createBackupVolumes,readBackupFile,BACKUP_MAX_BYTES} from '../src/study-backup.ts';
import {makeCard,backup,parseBackup,mergeCards,importCards,loadCards} from '../src/review.ts';
import type {Entry} from '../src/catalog.ts';

const pair={form:'漢字🍵',reading:'かんじ'},snapshot='a'.repeat(64),at=Date.parse('2026-01-01T00:00:00Z');
async function cards(count:number){
 const result=[];
 for(let i=0;i<count;i++){
  const entry:Entry={id:1000000+i,forms:[pair.form],readings:[pair.reading],pairs:[pair],senses:[]};
  result.push(await makeCard(entry,pair,snapshot,at));
 }return result;
}

test('compact single-volume exports retain schema-1 compatibility and byte accuracy',async()=>{
 const input=await cards(2),[volume]=createBackupVolumes(input);
 assert.ok(volume);assert.equal(volume.filename,'jlpt-study-backup.json');assert.equal(volume.cards,2);
 assert.equal(volume.bytes,new TextEncoder().encode(volume.text).byteLength);assert.ok(volume.bytes<=BACKUP_MAX_BYTES);assert.ok(!volume.text.includes('\n'));
 assert.deepEqual(parseBackup(await readBackupFile({size:volume.bytes,text:async()=>volume.text})),input);
 const oldPretty=JSON.stringify(backup(input),null,2);
 assert.deepEqual(parseBackup(await readBackupFile({size:new TextEncoder().encode(oldPretty).byteLength,text:async()=>oldPretty})),input);
});

test('byte-budget boundaries split complete cards into independently restorable volumes',async()=>{
 const input=await cards(4),limit=createBackupVolumes([input[0]!])[0]!.bytes;
 assert.equal(createBackupVolumes([input[0]!],limit)[0]?.bytes,limit);
 assert.throws(()=>createBackupVolumes([input[0]!],limit-1),/单张卡片/);
 const before=JSON.stringify(input),volumes=createBackupVolumes(input,limit);
 assert.equal(volumes.length,4);assert.equal(volumes[0]?.filename,'jlpt-study-backup-part-001-of-004.json');assert.equal(volumes[3]?.filename,'jlpt-study-backup-part-004-of-004.json');
 let restored=await cards(0);
 for(const volume of volumes){
  assert.ok(volume.bytes<=limit);assert.equal(new TextEncoder().encode(volume.text).byteLength,volume.bytes);
  restored=mergeCards(restored,parseBackup(JSON.parse(volume.text)));
 }
 assert.deepEqual(restored,input);assert.equal(JSON.stringify(input),before);
});

test('all emitted volumes safely merge through the real import transaction and can be repeated',async()=>{
 const input=await cards(3),limit=createBackupVolumes([input[0]!])[0]!.bytes,volumes=createBackupVolumes(input,limit);
 for(let i=0;i<volumes.length;i++)assert.equal(await importCards(JSON.parse(volumes[i]!.text)),i+1);
 assert.deepEqual(await loadCards(),input);
 for(const volume of volumes)assert.equal(await importCards(JSON.parse(volume.text)),input.length);
 assert.deepEqual(await loadCards(),input);
});

test('empty exports restore, duplicate records and unsupported budgets cannot produce downloads',async()=>{
 const [empty]=createBackupVolumes([]);assert.deepEqual(parseBackup(JSON.parse(empty!.text)),[]);
 const [card]=await cards(1);assert.throws(()=>createBackupVolumes([card!,card!]),/重复词条/);
 for(const budget of [0,-1,1.5,BACKUP_MAX_BYTES+1,Number.NaN])assert.throws(()=>createBackupVolumes([],budget));
});

test('oversized input is refused before file reading and malformed JSON never reaches import',async()=>{
 let read=false;
 await assert.rejects(readBackupFile({size:BACKUP_MAX_BYTES+1,text:async()=>{read=true;return '{}'}}),/分卷/);
 assert.equal(read,false);
 await assert.rejects(readBackupFile({size:1,text:async()=>'{'}),SyntaxError);
});

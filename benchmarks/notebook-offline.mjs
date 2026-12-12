/** Call with an offline disposable synthetic profile holding all six verified dictionaries.
 * The test explicitly removes its own dictionary packs at the end. */
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import profiles from '../web/src/progress-courses.json' with {type:'json'};

const digest=data=>createHash('sha256').update(JSON.stringify(data)).digest('hex');
export async function offlineNotebook(page,root,out){
 const at=s=>page.locator(s),dialog=at('dialog.notebook'),inside=s=>dialog.locator(s);
 const button=(name,where=page)=>where.getByRole('button',{name,exact:true});
 const marker=randomUUID(),levels=['N5','N4','N3','N2','N1'];
 const inspected=[],entry=await at('script[type=module]').getAttribute('src');
 let leaks=0,phase='offline setup',writes=0;
 const observe=s=>{if(String(s).includes(marker))leaks++};
 page.on('console',m=>observe(m.text()));page.on('framenavigated',f=>observe(f.url()));
 page.on('request',r=>{observe(r.url());observe(r.postData());if(r.method()!=='GET')writes++});
 const open=async()=>{await at('[data-bookmark=browse]').click();await inside('[data-word-count]').waitFor()};
 const close=()=>inside('.book-head button').click();
 const download=async selector=>{
  const [d]=await Promise.all([page.waitForEvent('download'),inside(selector).click()]);
  return JSON.parse(readFileSync(await d.path(),'utf8'));
 };
 const back=async()=>{await page.goto(root);await at('.hit').first().waitFor()};
 const switchTo=async level=>{
  await back();await at('.offline-panel summary').click();
  await Promise.all([page.waitForEvent('framenavigated'),button('Open offline',at('[data-pack='+level+']')).click()]);
  await at('.hit').first().waitFor();assert.equal(await at('.level-grid button').count(),level==='full'?6:1);
 };
 const remove=async level=>{
  const scope=at('[data-pack='+level+']');
  await button('Remove offline data',scope).click();await button('Confirm removal',scope).click();
  await scope.waitFor({state:'detached'});
 };
 try{
  assert.equal(await page.evaluate(()=>navigator.onLine),false);
  await open();await inside('[data-book-backup] summary').click();
  const initial=await download('[data-export-all]');await close();
  for(const [i,level] of levels.entries()){
   phase='offline bookmark '+level;
   if(i)await switchTo(level);
   const [id]=profiles.find(x=>x.level===level).rows[0];
   await page.goto(new URL('?entry='+id,root).href);
   await at('.entryhead [data-bookmark=new]').click();
   await inside('[data-word-note]').fill(marker+level);await inside('[data-save-word]').click();
   await inside('.book-row').first().waitFor();
   assert.equal(await inside('[data-availability=ready]').count(),1);
   assert.equal(await inside('[data-availability=outside]').count(),i);
   assert.equal(await inside('[data-notebook-review]:enabled').count(),1);
   await close();await back();await open();await inside('.book-query').fill(marker+level);
   assert.equal(await inside('.book-row').count(),1);
   await inside('[data-edit-word]').click();
   await inside('[data-word-note]').waitFor();
   assert.ok(await inside('[data-sense-choice] option').count()>1);
   await inside('[data-save-word]').click();await inside('.book-row').waitFor();
   await close();inspected.push(level);
  }
  phase='scope boundary';
  await open();await inside('[data-book-backup] summary').click();
  const backup=await download('[data-export-private]');
  assert.equal(backup.data.notebook.words.length,5);
  const invalid=structuredClone(backup.data.notebook.words[0]);
  invalid.entryId=900000001;invalid.id=randomUUID();invalid.note=marker+'orphan';invalid.snapshot='e'.repeat(64);
  backup.data.notebook.words.push(invalid);backup.sha256=digest(backup.data);
  await inside('.progress-backup input').setInputFiles({name:'synthetic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(backup))});
  await inside('[data-confirm]').click();await inside('.progress-backup [role=status]').filter({hasText:'Backup merged'}).waitFor();
  await inside('[data-availability=check] [data-edit-word]').click();
  await inside('.book-editor [role=status]').filter({hasText:'Outside this pack'}).waitFor();await close();
  phase='full availability';await switchTo('full');await open();
  assert.equal(await inside('[data-availability=ready]').count(),5);
  await inside('[data-availability=check] [data-edit-word]').click();
  await inside('.book-editor [role=status]').filter({hasText:'Absent from current full dictionary'}).waitFor();
  await close();await switchTo('N5');
  await at('.offline-panel summary').click();await remove('full');
  await at('.offline-panel summary').click();await open();
  assert.equal(await inside('[data-availability=outside]').count(),4);await close();
  phase='removal of the last pack';
  await at('.offline-panel summary').click();
  for(const level of [...levels].reverse())await remove(level);
  await page.reload();await open();
  const remaining=await inside('[data-availability]').evaluateAll(items=>items.map(el=>el.dataset.availability));
  if(remaining.length!==6||remaining.some(x=>x!=='unavailable'))console.error('Availability after removal',remaining,await page.evaluate(async()=>[navigator.onLine,document.querySelector('.summary-stats strong')?.innerText,(await caches.keys()).length]));
  assert.deepEqual(remaining,Array(6).fill('unavailable'));
  await inside('[data-book-backup] summary').click();
  const after=await download('[data-export-private]');
  assert.equal(digest(after.data.notebook),digest(backup.data.notebook));
  assert.equal(digest((await download('[data-export-all]')).data),digest(initial.data));
  observe(await page.evaluate(()=>JSON.stringify([history.state,location.href,localStorage,sessionStorage])));
  assert.equal(leaks+writes,0);
  const result={entry,root,inspected,fullScope:true,offlineOnly:true,verifiedOnly:true,heldWhenAbsent:true,
   savedAfterLastRemoval:6,standardBackupUnchanged:true,leaks,writes};
  writeFileSync(resolve(out,'notebook-offline.json'),JSON.stringify(result,null,2)+'\n');
  console.log('Notebook retained after selective and last pack removal');
 }catch(e){throw Error(phase+' '+e.name+' '+e.stack?.match(/notebook-offline.mjs:\d+:\d+/)?.[0])}
}

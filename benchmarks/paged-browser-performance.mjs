/** Real built UI requests; legacy file-size models are kept separate from timings. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {performance} from 'node:perf_hooks';

const [input,out,...extra]=process.argv.slice(2);
if(!input||!out||extra.length)throw new Error('Usage: node benchmarks/paged-browser-performance.mjs URL OUTPUT_DIRECTORY');
mkdirSync(out,{recursive:true});
const root=new URL(input);root.search='';root.hash='';
const base=new URL('data/',root),sha=raw=>createHash('sha256').update(raw).digest('hex');
const proof=raw=>({bytes:raw.byteLength,sha256:sha(raw)}),round=n=>Math.round(n*100)/100;
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const results=[];
let meta,inventory,manifestRaw,inventoryRaw,legacyControl;
const loaded=new Map();
async function raw(path){
 const response=await fetch(new URL(path,base));assert.ok(response.ok,`${path}: HTTP ${response.status}`);
 return Buffer.from(await response.arrayBuffer());
}
async function source(path){
 if(!loaded.has(path))loaded.set(path,(async()=>{
  const bytes=await raw(path);assert.deepEqual(proof(bytes),inventory.files[path],`sealed source: ${path}`);
  return JSON.parse(bytes.toString('utf8'));
 })());
 return loaded.get(path);
}
function sorted(value){
 if(Array.isArray(value))return value.map(sorted);
 if(value&&typeof value==='object')return Object.fromEntries(Object.keys(value).sort().map(key=>[key,sorted(value[key])]));
 return value;
}
function legacyProjection(){
 // A byte model of this same catalog with the optional lookup and paging capabilities
 // removed. This projection is never served to the browser or timed.
 const manifest={...meta};for(const key of ['browseIndex','browseBlockSize','chineseIndex','chineseBucketCount','posMembershipIndex','learningIndex','learningCounts'])delete manifest[key];
 const manifestBytes=Buffer.from(JSON.stringify(manifest));
 const files=Object.fromEntries(Object.entries(inventory.files).filter(([path])=>!path.startsWith(meta.version+'/browse/')&&!path.startsWith(meta.version+'/chinese/')&&!path.startsWith(meta.version+'/pos-ids/')&&!path.startsWith(meta.version+'/learning/')));
 files['manifest.json']=proof(manifestBytes);
 const inventoryBytes=Buffer.from(JSON.stringify(sorted({...inventory,files}))+'\n');
 return {manifest:proof(manifestBytes),inventory:proof(inventoryBytes),files:Object.keys(files).length};
}
function pathsForBrowse(scope,level,total){
 const prefix=`${meta.version}/browse/${scope}-${level||'all'}`;
 return [prefix+'.json',...(total>960?[prefix+'-all-0.json']:[])];
}
async function japanesePaths(id,legacy=false){
 if(meta.japaneseIndex!==1)return [];
 const prefix=meta.version+'/japanese/',index=await source(prefix+'index.json');
 const path=meta.learningIndex===1&&!legacy?'learning/'+id%127+'.json':'japanese-learning.json';
 const loadNotes=meta.japaneseLearning===1&&(legacy||!meta.learningIndex||meta.learningCounts[id%127][0]>0);
 return [prefix+'index.json',prefix+'sources.json',...(index[id%256][1]?[prefix+'entries/'+id%256+'.json']:[]),
  ...(loadNotes?[meta.version+'/'+path]:[])];
}
async function pitchPaths(id){
 if(meta.pitchAccent!==1)return [];
 const entry=(await source(`${meta.version}/entries/${id%1024}.json`)).find(row=>row.id===id);
 assert.ok(entry);
 // Count the same advertised optional detail layer in both byte models. This
 // benchmark compares browse/Chinese sharding, not removal of pitch content.
 return entry.levels?.some(row=>/^N[1-5]$/.test(row.level))
  ?[meta.version+'/pitch-accent.json',meta.version+'/pitch-accent-sources.json']:[];
}
async function pathsForDetail(id){
 const bucket=id%64,index=await source(meta.version+'/chinese/index.json');
 assert.equal(index.length,64);assert.equal(index[bucket][0],bucket);
 return [`${meta.version}/entries/${id%1024}.json`,`${meta.version}/chinese/index.json`,
  ...(index[bucket][1]?[`${meta.version}/chinese/references/${bucket}.json`]:[]),
  ...(index[bucket][2]?[`${meta.version}/chinese/supplements/${bucket}.json`]:[]),...await japanesePaths(id),...await pitchPaths(id)];
}
function byteModels(records,legacyPaths){
 const controls=records.filter(row=>row.path==='manifest.json'||row.path==='catalog-integrity.json');
 const manifestRequests=controls.filter(row=>row.path==='manifest.json').length;
 const inventoryRequests=controls.filter(row=>row.path==='catalog-integrity.json').length;
 const files=legacyPaths.map(path=>{assert.ok(inventory.files[path],`missing retained legacy file ${path}`);return {path,...inventory.files[path]}});
 const dataBytes=files.reduce((n,row)=>n+row.bytes,0),currentControls=controls.reduce((n,row)=>n+row.decodedBodyBytes,0);
 return {scope:'File-size models, not legacy browser execution or network timing. Legacy data paths are retained files from the same sealed catalog; one request per listed file. Control-plane request multiplicity is observed from the actual candidate UI, including any separate worker inventory fetch.',
  files,legacyDataBytes:dataBytes,controlRequestCounts:{manifest:manifestRequests,inventory:inventoryRequests},
  usingCurrentControlPlane:{controlBytes:currentControls,totalDecodedBodyBytes:currentControls+dataBytes},
  usingCapabilityDisabledProjection:{controlBytes:manifestRequests*legacyControl.manifest.bytes+inventoryRequests*legacyControl.inventory.bytes,
   totalDecodedBodyBytes:manifestRequests*legacyControl.manifest.bytes+inventoryRequests*legacyControl.inventory.bytes+dataBytes}};
}
async function exercise({name,query,expectedPaths,legacyPaths,check}){
 const context=await browser.newContext({viewport:{width:1400,height:1050},locale:'zh-CN',serviceWorkers:'block'});
 context.setDefaultTimeout(60000);
 const page=await context.newPage(),pageErrors=[],captureErrors=[],requests=[],responses=[],pending=[],workers=[];
 page.on('pageerror',error=>pageErrors.push(String(error)));
 page.on('worker',worker=>workers.push(worker.url()));
 const catalogPath=url=>url.startsWith(base.href)?url.slice(base.href.length):null;
 context.on('request',request=>{const path=catalogPath(request.url());if(path!==null)requests.push(path)});
 context.on('requestfinished',request=>{
  const path=catalogPath(request.url());if(path===null)return;
  pending.push((async()=>{
   const response=await request.response();assert.ok(response&&response.ok(),`catalog response: ${path}`);
   const bytes=await response.body();
   const expected=path==='catalog-integrity.json'?proof(inventoryRaw):inventory.files[path];
   assert.deepEqual(proof(bytes),expected,`browser bytes differ from sealed catalog: ${path}`);
   const sizes=await request.sizes().catch(()=>null);
   responses.push({path,status:response.status(),resourceType:request.resourceType(),decodedBodyBytes:bytes.byteLength,
    encodedBodyBytes:sizes?.responseBodySize??null,responseHeaderBytes:sizes?.responseHeadersSize??null});
  })().catch(error=>captureErrors.push(String(error))));
 });
 const url=new URL(root);url.search=new URLSearchParams(query).toString();
 const started=performance.now();
 try{
  await page.goto(url.href,{waitUntil:'domcontentloaded'});
  let readyAt;
  const evidence=await check(page,()=>{readyAt=performance.now()}),readyMs=round(readyAt-started);
  // Readiness timing stops above. Drain browser responses separately so body
  // accounting and screenshots do not inflate the UI-ready measurement.
  await page.waitForLoadState('networkidle');await Promise.all(pending);
  assert.deepEqual(captureErrors,[]);assert.deepEqual(pageErrors,[]);
  assert.ok(workers.length,'actual public UI did not start its dictionary worker');
  assert.equal(responses.length,requests.length,'every catalog request must have completed byte evidence');
  assert.ok(requests.includes('manifest.json')&&requests.includes('catalog-integrity.json'));
  const inventoryRequests=requests.filter(path=>path==='catalog-integrity.json').length;
  assert.equal(inventoryRequests,1,`${name}: main and worker must share one verified inventory download`);
  const data=responses.filter(row=>row.path!=='manifest.json'&&row.path!=='catalog-integrity.json');
  assert.deepEqual([...new Set(data.map(row=>row.path))].sort(),[...expectedPaths].sort(),`${name}: unexpected catalog data paths`);
  for(const path of expectedPaths)assert.equal(data.filter(row=>row.path===path).length,1,`${name}: duplicate data request ${path}`);
  assert.ok(!data.some(row=>/\/(?:pos|kana|levels)\//.test(row.path)||/\/chinese-(?:references|supplements)\.json$/.test(row.path)));
  await page.screenshot({path:resolve(out,`paged-${name}.png`),fullPage:true});
  const model=byteModels(responses,legacyPaths),actualBytes=responses.reduce((n,row)=>n+row.decodedBodyBytes,0);
  const report={name,url:page.url(),coldBrowserUiReadyMs:readyMs,workers,requests:responses,
   actual:{catalogRequests:responses.length,inventoryRequests,decodedBodyBytes:actualBytes,dataOnlyDecodedBodyBytes:data.reduce((n,row)=>n+row.decodedBodyBytes,0),
    encodedBodyBytes:responses.every(row=>row.encodedBodyBytes!==null)?responses.reduce((n,row)=>n+row.encodedBodyBytes,0):null},
   legacyModels:model,decodedBytesBelowCapabilityDisabledModel:actualBytes<model.usingCapabilityDisabledProjection.totalDecodedBodyBytes,
   evidence,pageErrors};
  assert.ok(report.decodedBytesBelowCapabilityDisabledModel,`${name}: expected cold catalog byte reduction absent`);
  results.push(report);
 }catch(error){
  await page.screenshot({path:resolve(out,`paged-${name}-failure.png`),fullPage:true}).catch(()=>{});
  results.push({name,error:String(error),requests,responses,captureErrors,pageErrors});throw error;
 }finally{await context.close()}
}
async function checkBrowse(page,ready,expected,level,kana){
 await page.waitForFunction(()=>document.querySelector('[role="alert"]')||(!document.querySelector('.result-heading [aria-live]')?.textContent?.includes('正在加载')&&document.querySelectorAll('.hit-list .hit').length>0));
 ready();
 assert.equal(await page.getByRole('alert').count(),0);
 const rows=await page.locator('.hit-list .hit').evaluateAll(nodes=>nodes.map(node=>({form:node.querySelector('strong')?.textContent,reading:node.querySelector('small')?.textContent})));
 assert.deepEqual(rows,expected.slice(0,60).map(row=>({form:row[1],reading:row[2]})));
 const count=await page.locator('.result-heading [aria-live]').innerText();
 assert.equal(Number(count.match(/共\s+([\d,]+)\s+个词条/)?.[1].replaceAll(',','')),expected.length);
 assert.equal(await page.locator('.level-grid button[aria-pressed="true"]').innerText(),level||'全部');
 const selected=kana==='all'?page.getByRole('button',{name:'全部读音',exact:true}):page.getByRole('button',{name:kana,exact:true});
 assert.equal(await selected.getAttribute('aria-pressed'),'true');
 return {total:expected.length,firstPageRows:rows.length,firstRow:rows[0],lastRow:rows.at(-1),legacyDisplayOrderEqual:true,level,kana};
}
async function checkDetail(page,ready,entry,kind,referenceRows,supplementRows){
 await page.locator('.entryhead h2').waitFor();ready();assert.equal(await page.getByRole('alert').count(),0);
 assert.ok((await page.locator('.entryhead .eyebrow').innerText()).includes('#'+entry.id));
 const visible=entry.senses.filter(sense=>sense.glosses.length||entry.translations?.some(row=>row.master_sense===sense.id));
 for(const sense of visible)assert.equal(await page.locator(`.sense[data-sense-id="${sense.id}"] [data-original-gloss]`).textContent(),sense.glosses.map(gloss=>gloss.text).join('；'));
 if(kind==='supplement'){
  for(const sense of [1,2]){
   const source=supplementRows.find(row=>row.id===entry.id&&row.sense===sense);assert.ok(source);
   assert.equal(source.method,'ai_assisted');assert.equal(source.reviewStatus,'unreviewed');
   const text=await page.locator(`.sense[data-sense-id="${sense}"] [data-chinese-supplement]`).innerText();
   assert.ok(text.includes(source.glosses.join('；')));assert.ok(text.includes('JMdict 补充译文 · AI 辅助 · 待审校'));
  }
 }else if(kind==='revised'){
  const translation=entry.translations.find(row=>row.review_status==='ai_revised_unreviewed');assert.ok(translation);
  const text=await page.locator(`.sense[data-sense-id="${translation.master_sense}"] .zh`).first().innerText();
  assert.ok(text.includes(translation.glosses.map(gloss=>gloss.text).join('；')));assert.ok(text.includes('AI复核修订，未人工审校'));
 }else{
  const reference=referenceRows.find(row=>row.id===entry.id)?.references.find(row=>row.candidate?.method==='spelling_review');assert.ok(reference);
  const text=await page.locator(`.sense[data-sense-id="${reference.candidate.sense}"] [data-candidate-method="spelling_review"]`).innerText();
  assert.ok(text.includes(reference.glosses.join('；')));assert.ok(text.includes('英文拼写形式对应，待审校'));
 }
 return {entry:entry.id,bucket:entry.id%64,kind,originalSensesCompared:visible.length,originalGlossesExact:true,chineseTextAndReviewLabelsPreserved:true};
}

try{
 [manifestRaw,inventoryRaw]=await Promise.all([raw('manifest.json'),raw('catalog-integrity.json')]);
 meta=JSON.parse(manifestRaw.toString('utf8'));inventory=JSON.parse(inventoryRaw.toString('utf8'));
 assert.equal(meta.mode,'public');assert.ok(meta.entries>=200000,'requires the actual full catalog, not a tiny API fixture');
 assert.equal(meta.browseIndex,1);assert.equal(meta.browseBlockSize,960);assert.equal(meta.chineseIndex,1);assert.equal(meta.chineseBucketCount,64);
 assert.ok(inventoryRaw.byteLength<=2*1024*1024,'browser inventory budget');assert.deepEqual(proof(manifestRaw),inventory.files['manifest.json']);
 legacyControl=legacyProjection();
 const [all,kana,references,supplements]=await Promise.all(['pos/all.json','kana/12354.json','chinese-references.json','chinese-supplements.json'].map(path=>source(meta.version+'/'+path)));
 for(const scenario of [
  {name:'default-n1-a',query:{},scope:'12354',kana:'あ',level:'N1',legacy:'kana/12354.json',rows:kana.filter(row=>row[3]==='N1')},
  {name:'n1-all',query:{view:'browse',kana:'all',level:'N1'},scope:'all',kana:'all',level:'N1',legacy:'pos/all.json',rows:all.filter(row=>row[3]==='N1')},
  {name:'all-all',query:{view:'browse',kana:'all'},scope:'all',kana:'all',level:'',legacy:'pos/all.json',rows:all},
 ])await exercise({...scenario,expectedPaths:pathsForBrowse(scenario.scope,scenario.level,scenario.rows.length),legacyPaths:[meta.version+'/'+scenario.legacy],
  check:(page,ready)=>checkBrowse(page,ready,scenario.rows,scenario.level,scenario.kana)});
 if(meta.posMembershipIndex===1){
  const q='か',searchPath=meta.version+'/search/'+q.codePointAt(0)%256+'.json';
  const legacy=meta.version+'/pos/noun.json',members=new Set((await source(legacy)).map(row=>row[0]));
  const expected=new Map();
  for(const [key,id,form,reading] of await source(searchPath)){
   if(key.startsWith(q)&&members.has(id)&&!expected.has(id))expected.set(id,[form,reading]);
   if(expected.size===60)break;
  }
  assert.equal(expected.size,60);
  await exercise({name:'noun-prefix',query:{q,pos:'noun'},expectedPaths:[searchPath,meta.version+'/pos-ids/noun.json'],
   legacyPaths:[searchPath,legacy],check:async(page,ready)=>{
    await page.locator('.hit-list .hit').nth(59).waitFor();ready();
    const rows=await page.locator('.hit-list .hit').evaluateAll(nodes=>nodes.map(n=>[n.querySelector('strong').textContent,n.querySelector('small').textContent]));
    assert.deepEqual(rows,[...expected.values()]);
    return {prefix:q,pos:'noun',legacyDisplayOrderEqual:true,firstPageRows:rows.length};
   }});
 }
 for(const [id,kind] of [[1400800,'supplement'],[1325680,'revised'],[1143850,'candidate']]){
  const entryPath=`${meta.version}/entries/${id%1024}.json`,entry=(await source(entryPath)).find(row=>row.id===id);assert.ok(entry);
  await exercise({name:`detail-${kind}`,query:{entry:String(id)},expectedPaths:await pathsForDetail(id),
   legacyPaths:[entryPath,...(meta.chineseReferenceCount?[meta.version+'/chinese-references.json']:[]),...(meta.chineseSupplementCount?[meta.version+'/chinese-supplements.json']:[]),...await japanesePaths(id,true),...await pitchPaths(id)],
   check:(page,ready)=>checkDetail(page,ready,entry,kind,references,supplements)});
 }
 const report={scope:'Actual built Chromium UI and full sealed catalog on the supplied localhost/CI server. Each case has a fresh browser context and worker cache; server/OS caches are not reset. One observation per route, not WAN latency or a statistical speed claim. No data interception or API fixture is used.',
  byteScope:'Every actual /data/ response is counted, including repeated manifest/inventory requests. Decoded bytes come from response.body; encoded body bytes come from Request.sizes when available and exclude response headers. HTML, JS, CSS, icons and the loopback API probe are outside catalog-byte totals. Source reads used to construct expectations/models happen outside the browser measurements.',
  environment:{node:process.version,platform:process.platform,architecture:process.arch,chromium:browser.version()},
  catalog:{version:meta.version,snapshot:meta.snapshot,entries:meta.entries,files:Object.keys(inventory.files).length,manifest:proof(manifestRaw),inventory:proof(inventoryRaw)},
  capabilityDisabledControlPlaneModel:legacyControl,results};
 writeFileSync(resolve(out,'paged-browser-performance.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}catch(error){
 writeFileSync(resolve(out,'paged-browser-performance-failure.json'),JSON.stringify({error:String(error),results},null,2)+'\n');throw error;
}finally{await browser.close()}

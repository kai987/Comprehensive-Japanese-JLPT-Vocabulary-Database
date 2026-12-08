import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,statSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {gzipSync} from 'node:zlib';
import {performance} from 'node:perf_hooks';
const [root,out]=process.argv.slice(2);
const {chromium}=await import(pathToFileURL(resolve('consumer-it/node_modules/playwright/index.mjs')).href);
const median=xs=>xs.slice().sort((a,b)=>a-b)[Math.floor(xs.length/2)];
const round=n=>Math.round(n*100)/100;
const browser=await chromium.launch({headless:true});
const cases=['baseline','candidate'],results={baseline:[],candidate:[]};
let evidence;
function bundle(kind){
 const html=readFileSync(resolve(root,kind,'index.html'),'utf8');
 const script=html.match(/<script[^>]+src="([^"]+\.js)"/)?.[1];assert.ok(script);
 const file=resolve(root,kind,script);const bytes=readFileSync(file);
 return {entryJsBytes:statSync(file).size,entryJsGzipBytes:gzipSync(bytes).length}
}
async function exercise(kind){
 const context=await browser.newContext(),page=await context.newPage();
 page.setDefaultTimeout(60000);const errors=[],requests=[];
 page.on('pageerror',err=>errors.push(String(err)));
 page.on('request',req=>{if(req.url().includes('/data/'))requests.push(req.url())});
 await page.addInitScript(()=>{window.__longTasks=[];try{new PerformanceObserver(list=>{for(const e of list.getEntries())window.__longTasks.push(e.duration)}).observe({type:'longtask',buffered:true})}catch{}});
 const measure=async fn=>{const start=performance.now();await fn();return round(performance.now()-start)};
 const ready=()=>page.waitForFunction(()=>document.querySelector('.result-heading [aria-live]')?.textContent!=='正在加载…'&&document.querySelectorAll('.hit-list .hit').length>0);
 const hits=()=>page.locator('.hit-list .hit').allTextContents();
 try{
  const cold=await measure(async()=>{await page.goto('http://127.0.0.1:8765/'+kind+'/?q='+encodeURIComponent('曖昧'),{waitUntil:'domcontentloaded'});await ready()});
  const exact=await hits();assert.ok(exact[0].includes('曖昧'));
  const warm=await measure(async()=>{await page.getByRole('button',{name:'检索词汇',exact:true}).click();await ready()});
  assert.deepEqual(await hits(),exact);
  const all=await measure(async()=>{await page.getByRole('button',{name:'全部读音',exact:true}).click();await ready()});
  const firstAll=await hits();
  const filtered=await measure(async()=>{await page.getByRole('button',{name:'N1',exact:true}).click();await ready()});
  const firstN1=await hits();assert.ok(firstN1.length>0);
  const next=await measure(async()=>{await page.getByRole('button',{name:'下一页',exact:true}).click();await page.locator('.kana-pagination span').getByText(/^2 \/ /).waitFor();await ready()});
  const secondN1=await hits();assert.notDeepEqual(firstN1,secondN1);
  const detail=await measure(async()=>{await page.locator('.hit-list .hit').first().click();await page.locator('.entryhead h2').waitFor()});
  const entry=await page.locator('.entryhead h2').innerText(),id=await page.locator('.entryhead .eyebrow').innerText();
  await page.getByRole('button',{name:'加入复习',exact:true}).click();await page.getByText('已加入复习',{exact:true}).waitFor();
  const review=await measure(async()=>{await page.getByRole('button',{name:'智能复习',exact:true}).click();await page.getByRole('heading',{name:'智能复习 · FSRS-6'}).waitFor()});
  await page.getByRole('button',{name:'开始 / 刷新复习',exact:true}).click();await page.getByRole('button',{name:'显示读音与释义',exact:true}).waitFor();
  await page.getByRole('button',{name:'显示读音与释义',exact:true}).click();await page.getByRole('button',{name:/记得/}).waitFor();
  const long=await page.evaluate(()=>window.__longTasks);
  assert.deepEqual(errors,[]);
  const observed={exact,firstAll,firstN1,secondN1,entry,id};
  if(!evidence)evidence=observed;else assert.deepEqual(observed,evidence);
  return {cold,warm,all,filtered,next,detail,review,longTasks:long.length,longTaskMs:round(long.reduce((a,b)=>a+b,0)),catalogRequests:requests.length}
 }finally{await context.close()}
}
async function stressBrowser(){
 const context=await browser.newContext(),page=await context.newPage(),errors=[];
 page.setDefaultTimeout(60000);page.on('pageerror',e=>errors.push(String(e)));
 const url='http://127.0.0.1:8765/candidate/?q='+encodeURIComponent('曖昧');
 const ready=()=>page.waitForFunction(()=>document.querySelector('.result-heading [aria-live]')?.textContent!=='正在加载…'&&document.querySelectorAll('.hit-list .hit').length>0);
 const hits=()=>page.locator('.hit-list .hit').allTextContents();
 let corrupt=false,intercepted=0;
 try{
  await context.route('**/data/**',async route=>{
   await new Promise(r=>setTimeout(r,35));
   if(corrupt&&/\/entries\/\d+\.json$/.test(route.request().url())){
    const response=await route.fetch(),body=await response.body();body[0]^=1;intercepted++;
    await route.fulfill({response,body});return;
   }
   await route.continue();
  });
  await page.goto(url,{waitUntil:'domcontentloaded'});await ready();
  await page.getByRole('button',{name:'全部读音',exact:true}).click();await ready();
  await page.getByRole('button',{name:'N1',exact:true}).click();await ready();
  const expected=await hits();
  // Real clicks with small gaps: allow React commits while shard I/O remains slow.
  await page.evaluate(async()=>{
   for(let i=0;i<60;i++){
    const keys=[...document.querySelectorAll('.kana-key')];
    keys[(i*7)%keys.length]?.click();
    await new Promise(r=>setTimeout(r,3));
   }
  });
  await page.getByRole('button',{name:'全部读音',exact:true}).click();await ready();
  await page.getByRole('button',{name:'N1',exact:true}).click();await ready();
  assert.deepEqual(await hits(),expected);
  await page.waitForTimeout(100);
  assert.deepEqual(await hits(),expected);
  assert.deepEqual(errors,[]);
  // New page/worker cache so the modified shard cannot be served from memory.
  await page.close();const bad=await context.newPage();
  bad.setDefaultTimeout(60000);bad.on('pageerror',e=>errors.push(String(e)));
  corrupt=true;
  await bad.goto(url,{waitUntil:'domcontentloaded'});
  await bad.locator('.hit-list .hit').first().waitFor();
  await bad.locator('.hit-list .hit').first().click();
  await bad.getByRole('alert').filter({hasText:/校验不一致|词库文件超过大小限制/}).waitFor();
  assert.ok(intercepted>=1);assert.equal(await bad.locator('.entryhead h2').count(),0);assert.deepEqual(errors,[]);
  return {rapid_filter_changes:60,final_results_equal:true,corrupted_shards_rejected:intercepted,page_errors:errors.length};
 }finally{await context.close()}
}
try{
 for(let i=0;i<3;i++)for(const kind of i%2?cases.slice().reverse():cases)results[kind].push(await exercise(kind));
 const summary=Object.fromEntries(cases.map(kind=>[kind,{...bundle(kind),median:Object.fromEntries(Object.keys(results[kind][0]).map(k=>[k,median(results[kind].map(r=>r[k]))])),runs:results[kind]}]));
 const stress=await stressBrowser();
 const report={scope:'real Chromium UI against identical verified public catalog on localhost; not WAN performance',equivalent:true,iterations:3,summary,stress};
 writeFileSync(out,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2))
}finally{await browser.close()}

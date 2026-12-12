/** Real, sealed Chinese reverse-lookup smoke test. */
import assert from 'node:assert/strict';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const [base,out]=process.argv.slice(2);
if(!base||!out)throw Error('Usage: chinese-search-browser.mjs URL OUTPUT');
const manifest=await (await fetch(new URL('data/manifest.json',base))).json();
assert.equal(manifest.chineseSearch,1);
const {chromium}=await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_MODULE??'consumer-it/node_modules/playwright/index.mjs')).href);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const page=await browser.newPage({viewport:{width:1280,height:900}}),errors=[];
page.on('pageerror',e=>errors.push(String(e)));
try{
 const url=new URL(base);
 url.searchParams.set('q','增添庄重、郑重或正式的语气');url.searchParams.set('meaning','zh');
 const start=Date.now();await page.goto(url.href,{waitUntil:'domcontentloaded'});
 const hit=page.locator('.hit').filter({hasText:'增添庄重'}).filter({hasText:'相'}).first();
 await hit.waitFor({timeout:60000});
 assert.match(await hit.locator('[data-matched-meaning]').innerText(),/义项 2/);
 const elapsed=Date.now()-start;
 await hit.click();
 await page.locator('.entryhead h2').waitFor();
 assert.match(await page.locator('.entryhead h2').innerText(),/相/);
 assert.equal(new URL(page.url()).searchParams.get('entry'),'1400800');
 await page.goBack();
 await page.locator('[data-matched-meaning]').first().waitFor({timeout:60000});
 assert.equal(new URL(page.url()).searchParams.get('meaning'),'zh');
 // Exercise the actual form in the default N1 scope. 即使 spans two
 // unrelated words in 構える's explanation (立即 | 使用).
 await page.goto(base,{waitUntil:'domcontentloaded'});
 const submit=page.locator('.searchbox form button');
 await page.locator('.searchbox form button:enabled').waitFor();
 await page.locator('.searchbox form input').first().fill('即使');
 await submit.click();
 const matched=page.locator('.hit').filter({hasText:'仮令'});
 await matched.waitFor({timeout:60000});
 assert.equal(new URL(page.url()).searchParams.get('level'),'N1');
 assert.equal(await matched.locator('small[lang=ja]').innerText(),'たとえ');
 assert.match(await matched.locator('[data-matched-meaning]').innerText(),/即使/);
 assert.equal(await page.locator('.hit').filter({hasText:'構える'}).count(),0);
 await page.getByRole('button',{name:'中文释义',exact:true}).click();
 await matched.waitFor();
 assert.equal(new URL(page.url()).searchParams.get('meaning'),'zh');
 await page.locator('.level-grid button').first().click();
 await page.locator('.hit strong').filter({hasText:/^ても$/}).first().waitFor({timeout:60000});
 await page.setViewportSize({width:390,height:844});
 await page.locator('.searchbox form input').nth(1).fill('たとえ');
 await submit.click();
 await matched.waitFor();
 assert.equal(await page.locator('.hit').count(),1);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await matched.click();
 await page.locator('.entryhead h2').waitFor();
 assert.equal(new URL(page.url()).searchParams.get('entry'),'1597125');
 if(manifest.chineseSearchRevisions===1){
  await page.goto(base);
  await page.locator('.searchbox form button:enabled').waitFor();
  await page.getByRole('button',{name:'中文释义',exact:true}).click();
  await page.locator('.query-field input').fill('门诊患者');
  const revised=page.locator('[role=option]').filter({hasText:'外来'}).locator('[data-matched-meaning] small').first();
  await revised.waitFor();
  assert.match(await revised.innerText(),/AI复核修订，未人工审校/);
  assert.ok(await revised.evaluate(el=>el.scrollWidth<=el.clientWidth+1&&el.getBoundingClientRect().right<=el.parentElement.getBoundingClientRect().right+1));
  for(const [query,word,source] of [['门诊患者','外来',/义项 2 · 源译文/],['临时剧棚','小屋',/未对齐参考译文/]]){
   await page.goto(new URL('?meaning=zh&q='+encodeURIComponent(query),base).href);
   const row=page.locator('.hit').filter({hasText:word}).locator('[data-matched-meaning]').first();
   await row.waitFor();
   const label=await row.innerText();
   assert.match(label,source);
   assert.match(label,/AI复核修订，未人工审校/);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  await page.goto(new URL('?entry=1251900',base).href);
  const sense=page.locator('[data-sense-id="5"]');
  await sense.getByText(/先物でつなぐ取引/).first().waitFor();
  assert.doesNotMatch(await page.locator('[data-sense-id="6"]').innerText(),/先物でつなぐ/);
  await page.locator('.language-buttons button').nth(1).click();
  await sense.getByText(/持有现货的同时用期货对冲/).first().waitFor();
 }
 assert.deepEqual(errors,[]);
 mkdirSync(out,{recursive:true});
 writeFileSync(resolve(out,'chinese-search-browser.json'),JSON.stringify({passed:true,query:'增添庄重',id:1400800,reverseQuery:'即使',reverseId:1597125,elapsedMs:elapsed,version:manifest.version})+'\n');
}finally{await browser.close()}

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
 assert.deepEqual(errors,[]);
 mkdirSync(out,{recursive:true});
 writeFileSync(resolve(out,'chinese-search-browser.json'),JSON.stringify({passed:true,query:'增添庄重',id:1400800,elapsedMs:elapsed,version:manifest.version})+'\n');
}finally{await browser.close()}

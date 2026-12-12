// Vite supplies revision and shell. Never intercept local API, third-party
// requests or private handoff parameters. All cache names include the app scope.
const scope=self.registration.scope;
const prefix='jlpt:'+scope+':';
const shellCache=prefix+'shell:'+revision;
const assets=new Set(shell.map(path=>new URL(path,scope).href));
const pointer=scope+'offline-version';
const index=scope+'index.html';
const entry=shell.find(path=>/^assets\/index-[^/]+\.js$/.test(path));
async function digest(response){
 const sum=await crypto.subtle.digest('SHA-256',await response.arrayBuffer());
 return Array.from(new Uint8Array(sum),v=>v.toString(16).padStart(2,'0')).join('');
}
// A page-side Cache.put can succeed before the serving context sees the
// generation. Verify the worker's view before the page commits the new pointer.
async function staged(id){
 if(typeof id!=='string'||!/^[a-f0-9]{64}(:gz)?(:copy)?$/.test(id))return false;
 const options={cacheName:prefix+'catalog:'+id};
 const [manifest,inventory,draft]=await Promise.all([
  caches.match(scope+'data/manifest.json',options),
  caches.match(scope+'data/catalog-integrity.json',options),
  caches.match(scope+'offline-draft/'+id,{cacheName:prefix+'settings'})
 ]);
 if(!manifest?.ok||!inventory?.ok||!draft?.ok)return false;
 const hash=id.slice(0,64);
 return (await draft.json()).hash===hash&&await digest(inventory)===hash&&(await manifest.arrayBuffer()).byteLength>0;
}
self.addEventListener('message',event=>{
 if(event.data?.type==='jlpt-staged'&&event.ports[0]){
  event.waitUntil(staged(event.data.id).catch(()=>false).then(ok=>event.ports[0].postMessage({type:'jlpt-staged',ok})));
 }
 if(event.data?.type==='jlpt-shell'&&entry){
  event.ports[0]?.postMessage({type:'jlpt-shell',entry:new URL(entry,scope).href});
 }
});
async function validShell(cache){
 for(const path of shell){
  const response=await cache.match(new URL(path,scope).href);
  if(!response?.ok)return false;
  if(await digest(response)!==hashes[path])return false;
 }
 const html=await cache.match(index);
 return entry&&(await html.text()).includes('src="./'+entry+'"');
}
self.addEventListener('install',event=>{
 event.waitUntil((async()=>{
  const cache=await caches.open(shellCache);
  // Switching level changes the registration URL, not the app. Leave a
  // verified shell untouched, and never retire the prior release on failure.
  if(!await validShell(cache)){
   await cache.addAll([...assets].map(url=>new Request(url,{cache:'reload'})));
   if(!await validShell(cache))throw Error('Mismatched offline app');
  }
  await self.skipWaiting();
 })());
});
self.addEventListener('activate',event=>{
 event.waitUntil((async()=>{
  for(const key of await caches.keys()){
   if(key.startsWith(prefix+'shell:')&&key!==shellCache)await caches.delete(key);
  }
  await self.clients.claim();
 })());
});
async function saved(url){
 const active=await caches.match(pointer,{cacheName:prefix+'settings'});
 if(!active)return;
 const registry=await active.json();
 const path=url.slice(scope.length);
 const wanted=/^data\/([a-f0-9]{20})\//.exec(path)?.[1];
 // Another tab may still be using its own pinned version after a switch.
 const pack=wanted&&registry.schema===2&&Array.isArray(registry.packs)?
  registry.packs.find(p=>p.version===wanted):registry;
 if(!pack)return;
 const {version,hash,compact,alternate}=pack;
 if(!/^[a-f0-9]{20}$/.test(version)||!/^[a-f0-9]{64}$/.test(hash))return;
 if(path!=='data/manifest.json'&&path!=='data/catalog-integrity.json'&&!path.startsWith('data/'+version+'/'))return;
 const cached=await caches.match(url,{cacheName:prefix+'catalog:'+hash+(compact?':gz':'')+(alternate?':copy':'')});
 if(cached?.headers.get('X-JLPT-Codec')==='gzip'){
  return new Response(cached.body.pipeThrough(new DecompressionStream('gzip')),{headers:{'Content-Type':'application/json'}});
 }
 return cached;
}
async function serve(request,lookup,preferCache=false){
 if(preferCache||!self.navigator.onLine){
  const cached=await lookup();
  if(cached)return cached;
 }
 // navigator.onLine can stay true behind a captive portal. Only use a
 // scoped verified fallback. Never cache a network error as an app asset.
 const navigation=request.mode==='navigate';
 const network=fetch(request,navigation?{cache:'no-store'}:{}).catch(()=>undefined);
 let timer;
 const response=await Promise.race([network,new Promise(resolve=>{timer=setTimeout(resolve,1100)})]);
 clearTimeout(timer);
 if(response?.ok&&(!navigation||response.headers.get('content-type')?.includes('text/html'))&&
    (navigation||!response.headers.get('content-type')?.includes('text/html')))return response;
 const cached=await lookup();
 return cached||response||await network||Response.error();
}
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url);
 if(request.method!=='GET'||!url.href.startsWith(scope))return;
 const navigation=request.mode==='navigate'&&(url.origin+url.pathname===scope||url.origin+url.pathname===index);
 if(navigation||assets.has(url.href)){
  event.respondWith(serve(request,()=>caches.match(navigation?index:url.href,{cacheName:shellCache}),!navigation));
 }else if(url.href.startsWith(scope+'data/')&&!url.search&&url.pathname.endsWith('.json')){
  // Packed blocks only exist in the installed level. A reconnect must not
  // replace part of a running level session with the full online catalog.
  const block=/^data\/[0-9a-f]{20}\/blocks\/\d+\.json$/.test(url.href.slice(scope.length));
  event.respondWith(block?saved(url.href).then(r=>r||Response.error()):serve(request,()=>saved(url.href)));
 }
});

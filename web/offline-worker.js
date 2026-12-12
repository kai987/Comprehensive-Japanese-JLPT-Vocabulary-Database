// Vite supplies revision and shell. Never intercept local API, third-party
// requests or private handoff parameters. All cache names include the app scope.
const scope=self.registration.scope;
const prefix='jlpt:'+scope+':';
const shellCache=prefix+'shell:'+revision;
const assets=new Set(shell.map(path=>new URL(path,scope).href));
const pointer=scope+'offline-version';
const index=scope+'index.html';
const entry=shell.find(path=>/^assets\/index-[^/]+\.js$/.test(path));
self.addEventListener('message',event=>{
 if(event.data?.type==='jlpt-shell'&&entry){
  event.ports[0]?.postMessage({type:'jlpt-shell',entry:new URL(entry,scope).href});
 }
});
self.addEventListener('install',event=>{
 event.waitUntil((async()=>{
  const cache=await caches.open(shellCache);
  await cache.addAll([...assets].map(url=>new Request(url,{cache:'reload'})));
  // A CDN may briefly serve index.html from a different deployment.
  // Keep the old worker active until this shell is internally consistent.
  const html=await cache.match(index);
  if(!entry||!html||!(await html.text()).includes('src="./'+entry+'"'))throw Error('Mismatched offline app');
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
 const {version,hash,compact}=await active.json();
 if(!/^[a-f0-9]{20}$/.test(version)||!/^[a-f0-9]{64}$/.test(hash))return;
 const path=url.slice(scope.length);
 if(path!=='data/manifest.json'&&path!=='data/catalog-integrity.json'&&!path.startsWith('data/'+version+'/'))return;
 const cached=await caches.match(url,{cacheName:prefix+'catalog:'+hash+(compact?':gz':'')});
 if(cached?.headers.get('X-JLPT-Codec')==='gzip'){
  return new Response(cached.body.pipeThrough(new DecompressionStream('gzip')),{headers:{'Content-Type':'application/json'}});
 }
 return cached;
}
async function serve(request,lookup){
 if(!self.navigator.onLine){
  const cached=await lookup();
  if(cached)return cached;
 }
 // Never revive stale navigation HTML from the HTTP cache after an
 // IndexedDB upgrade. The verified shell is the offline fallback.
 try{return request.mode==='navigate'?await fetch(request,{cache:'no-store'}):await fetch(request)}
 catch(error){
  const cached=await lookup();
  if(cached)return cached;
  throw error;
 }
}
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url);
 if(request.method!=='GET'||!url.href.startsWith(scope))return;
 const navigation=request.mode==='navigate'&&(url.origin+url.pathname===scope||url.origin+url.pathname===index);
 if(navigation||assets.has(url.href)){
  event.respondWith(serve(request,()=>caches.match(navigation?index:url.href,{cacheName:shellCache})));
 }else if(url.href.startsWith(scope+'data/')&&!url.search&&url.pathname.endsWith('.json')){
  // Packed blocks only exist in the installed level. A reconnect must not
  // replace part of a running level session with the full online catalog.
  const block=/^data\/[0-9a-f]{20}\/blocks\/\d+\.json$/.test(url.href.slice(scope.length));
  event.respondWith(block?saved(url.href).then(r=>r||Response.error()):serve(request,()=>saved(url.href)));
 }
});

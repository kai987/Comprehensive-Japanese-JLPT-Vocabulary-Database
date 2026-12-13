// This bucket is private. Only immutable audio objects under v1 are published.
const site='https://kai987.github.io';
const cors={
 'Access-Control-Allow-Origin':site,
 'Access-Control-Allow-Methods':'GET, HEAD, OPTIONS',
 'Access-Control-Allow-Headers':'Range',
 'Access-Control-Expose-Headers':'Content-Range',
 'X-Content-Type-Options':'nosniff',
 'Vary':'Origin'
};
const empty=status=>new Response(null,{status,headers:cors});

export default {
 async fetch(request,env){
  const {pathname,search}=new URL(request.url);
  if(search||!/^\/v1\/[a-f0-9]{64}\.bin$/.test(pathname))return empty(404);
  const origin=request.headers.get('Origin');
  if(origin&&origin!==site)return empty(403);
  if(request.method==='OPTIONS')return empty(204);
  if(request.method!=='GET'&&request.method!=='HEAD')return empty(405);
  const key=pathname.slice(1);
  const range=request.headers.get('Range');
  let offset=0,length=0;
  if(range!==null){
   const parts=/^bytes=(\d{1,8})-(\d{1,8})$/.exec(range);
   if(!parts)return empty(416);
   offset=Number(parts[1]);
   length=Number(parts[2])-offset+1;
   if(length<=0||length>256*1024)return empty(416);
  }
  const head=request.method==='HEAD';
  const item=head?await env.AUDIO.head(key):await env.AUDIO.get(key,length?{range:{offset,length}}:{});
  if(!item)return empty(404);
  if(offset+length>item.size)return empty(416);
  const headers=new Headers(cors);
  headers.set('Content-Type','application/octet-stream');
  headers.set('Accept-Ranges','bytes');
  headers.set('Cache-Control','public, max-age=31536000, immutable, no-transform');
  headers.set('Content-Length',String(length||item.size));
  headers.set('ETag',item.httpEtag);
  if(length)headers.set('Content-Range',`bytes ${offset}-${offset+length-1}/${item.size}`);
  return new Response(head?null:item.body,{status:length?206:200,headers});
 }
};

// Contact only the local playback helper, and only from a Play action.
// Neither the dictionary URL nor user input belongs in this request.
export const endpoint='http://127.0.0.1:18101/v1/morioki';
export type Rate=1|0.65;
export const supportsPlayback=()=>typeof AudioContext==='function'&&typeof fetch==='function';

export async function requestAudio(reading:string,rate:Rate,signal:AbortSignal){
 if(!/^[ぁ-ゖゝゞゟァ-ヺー・ヽヾｦ-ﾟ〜～＝。、？！「」]{1,100}$/u.test(reading))throw new Error('invalid-reading');
 const response=await fetch(endpoint,{
  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reading,rate}),
  signal,cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer'
 });
 if(response.status===409)throw new Error('missing-model');
 if(response.status===503)throw new Error('engine-offline');
 const size=Number(response.headers.get('Content-Length'));
 if(!response.ok||response.headers.get('Content-Type')!=='audio/wav'||
    !Number.isSafeInteger(size)||size<=44||size>8*1024*1024)throw new Error('invalid-audio');
 const bytes=await response.arrayBuffer();
 if(bytes.byteLength!==size)throw new Error('incomplete-audio');
 return bytes;
}

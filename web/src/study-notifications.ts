/** Hints only. No vocabulary, card identifiers or history leave this tab.
 * Foreground and manual refresh always reconcile with IndexedDB. */
let channel:BroadcastChannel|undefined;
const listeners=new Set<()=>void>();
function open(){
 if(channel||typeof window==='undefined'||typeof BroadcastChannel==='undefined')return channel;
 try{
  channel=new BroadcastChannel('jlpt-study-changes-v1');
  channel.onmessage=event=>{
   if(event.data==='changed')for(const listener of listeners)listener();
  };
 }catch{channel=undefined}
 return channel;
}
function closeIdle(){
 if(!listeners.size){channel?.close();channel=undefined}
}
export function observeStudyWrites(refresh:()=>void){
 listeners.add(refresh);
 open();
 return ()=>{listeners.delete(refresh);closeIdle()};
}
export function announceStudyWrite(){
 // Notification failure must not turn a committed write into an apparent failure.
 try{open()?.postMessage('changed')}catch{}finally{closeIdle()}
}
export function needsFullRefresh(){
 return typeof window!=='undefined'&&!channel;
}

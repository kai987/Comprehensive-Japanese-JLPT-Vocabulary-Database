/** One draft per dictionary. Only the search inputs subscribe while typing.
 * Navigation can replace both fields together, even when review hides the form. */
export function createSearchDraft(){
 let value={query:'',reading:''};
 const listeners=new Set<()=>void>();
 function set(query:string,reading:string){
  if(value.query===query&&value.reading===reading)return;
  value={query,reading};
  for(const notify of listeners)notify();
 }
 function subscribe(notify:()=>void){
  listeners.add(notify);
  return ()=>{listeners.delete(notify)};
 }
 return {get:()=>value,set,subscribe};
}

import type {ConverterFunction} from 'opencc-js/t2cn';

// The worker and UI load conversion data on demand. The Vite shell manifest
// includes both dictionaries for users who explicitly save an offline copy.
let simplified:Promise<ConverterFunction>|undefined;
let traditional:Promise<ConverterFunction>|undefined;
export async function chineseQueries(text:string){
 const original=text.normalize('NFKC').trim();
 simplified??=import('opencc-js/t2cn').then(lib=>lib.Converter({from:'tw',to:'cn'}))
  .catch(error=>{simplified=undefined;throw error});
 return [...new Set([original,(await simplified)(original)])];
}
export async function convertQuery(text:string){
 const [,converted]=await chineseQueries(text);
 if(converted)return converted;
 traditional??=import('opencc-js/cn2t').then(lib=>lib.Converter({from:'cn',to:'tw'}))
  .catch(error=>{traditional=undefined;throw error});
 return (await traditional)(text);
}

import type {Manifest} from '../catalog.ts';
import {norm} from '../catalog.ts';
import type {Candidate,Index} from './index.ts';
import {read,supported} from './index.ts';
import checks from './checks.json' with {type:'json'};

type Area=[string,string,string];
// Editorial search labels, independent of the Japanese category titles.
const areas:Record<string,Area>={
 '10':['事物','事柄','Things'],'11':['种类','類','Kinds'],'12':['存在','存在','Existence'],
 '13':['状态','様相','States'],'14':['力量','力','Forces'],'15':['变化与移动','作用','Change and movement'],
 '16':['时间','時間','Time'],'17':['空间','空間','Space'],'18':['形状','形','Shape'],'19':['数量','量','Quantity'],
 '20':['人','人間','People'],'21':['家庭','家族','Family'],'22':['伙伴','仲間','Companions'],
 '23':['人物','人物','Individuals'],'24':['职业与身份','成員','Roles and occupations'],
 '25':['公私','公私','Public and private'],'26':['社会','社会','Society'],'27':['机构','機関','Institutions'],
 '30':['心理与情感','心','Mind and emotions'],'31':['语言','言語','Language'],'32':['艺术','芸術','Arts'],
 '33':['日常生活','生活','Daily life'],'34':['行为','行為','Actions'],'35':['人际交往','交わり','Relationships'],
 '36':['待遇','待遇','Treatment'],'37':['经济','経済','Economy'],'38':['事业','事業','Business'],
 '40':['物品','物品','Objects'],'41':['材料','資材','Materials'],'42':['衣着','衣料','Clothing'],
 '43':['食物','食料','Food'],'44':['居住','住居','Housing'],'45':['工具','道具','Tools'],
 '46':['机械','機械','Machines'],'47':['土地利用','土地利用','Land use'],
 '50':['自然','自然','Nature'],'51':['物质','物質','Matter'],'52':['天地','天地','Earth and sky'],
 '53':['生物','生物','Organisms'],'54':['植物','植物','Plants'],'55':['动物','動物','Animals'],
 '56':['身体','身体','Body'],'57':['生命','生命','Life'],
 truth:['真假','真偽','Truth'],link:['连接','接続','Connectives'],exclaim:['感叹','感動','Exclamations'],
 judge:['判断','判断','Judgment'],call:['呼唤','呼び掛け','Calls'],greet:['问候','挨拶','Greetings'],
 cries:['动物叫声','動物の鳴き声','Animal calls']
};
const exceptions:Record<string,string>={
 '2.10':'truth','3.10':'truth','4.11':'link','4.30':'exclaim','4.31':'judge','4.32':'call','4.33':'greet','4.50':'cries'
};
export function areaFor(code:string){
 return areas[exceptions[code.slice(0,4)]??code.slice(2,4)];
}
const concepts:Record<string,string>={
 '3010':'情绪 情感 心情 feelings mood emotion','3011':'喜悦 快乐 高兴 joy happy happiness',
 '3012':'害怕 愤怒 后悔 fear anger regret','3013':'安心 焦虑 满足 anxiety relief satisfaction',
 '3014':'悲伤 悲哀 痛苦 难过 悲しみ sad sadness grief sorrow pain',
 '3020':'喜好 爱 恨 love hate preference','3050':'学习 记忆 习惯 复习 study learning memory habit',
 '3074':'学科 学术 education academic subjects','3131':'谈话 对话 conversation',
 '3133':'会议 讨论 meeting discussion','3320':'劳动 工作 休假 work job holiday',
 '3331':'饮食 吃饭 food meal eating','3371':'旅行 旅游 travel tourism',
 '3721':'钱 金钱 资本 money capital','3830':'交通 运输 transport',
 '4650':'交通 车辆 交通工具 car train transport','4710':'道路 桥 交通 road bridge',
 '5150':'气象 weather','5153':'雨 雪 rain snow','5154':'天气 weather',
 '5721':'疾病 身体状况 健康 illness health sickness','2210':'朋友 友谊 friend friendship'
};
type Reference={words:[number,string,string][];contrasts:[string,string,string][];label:string;area:string};
export type Library=Record<string,Reference>;
export type Meanings=Record<string,string[]>;
export type Topic={code:string;label:string;area:Area;members:Candidate[];source?:Reference};
export type Result=Topic&{matched:string;rank:number;focus:number};
export const idOf=(word:Candidate)=>word.id+'/'+word.sense;
export const areaName=(area:Area,lang:string)=>area[lang==='zh'?0:lang==='ja'?1:2];

let terms:Promise<Meanings>|undefined,reference:Promise<Library>|undefined;
export function loadTerms(){
 return terms??=read<{snapshot:string;terms:Meanings}>(new URL('./meanings.json',import.meta.url),checks.meanings)
  .then(data=>{if(data.snapshot!==checks.snapshot)throw Error('snapshot');return data.terms})
  .catch(e=>{terms=undefined;throw e});
}
export function loadReference(){
 return reference??=read<{topics:Library}>(new URL('./reference.json',import.meta.url),checks.reference)
  .then(r=>r.topics).catch(e=>{reference=undefined;throw e});
}

export function catalogTopics(index:Index,meta:Manifest,level:string,library?:Library):Topic[]{
 if(!supported(meta)||meta.offlineLevel&&library)return [];
 if(library)return Object.entries(library).map(([code,source])=>
  ({code,area:areaFor(code),label:source.label,members:[],source}));
 const result:Topic[]=[];
 for(const [code,group] of index.groups){
  const members=group.filter(w=>!(meta.offlineLevel||level)||w.level===(meta.offlineLevel||level));
  if(members.length)result.push({code,area:areaFor(code),label:members[0].category,members});
 }
 return result;
}

// Search the local indexes only. Keep the matched term and its offset for explanation and paging.
export function searchTopics(topics:Topic[],terms:Meanings,queries:string[],area:string):Result[]{
 const keys=[...new Set(queries.map(norm).filter(Boolean))];
 const results:Result[]=[];
 for(const topic of topics){
  if(area&&topic.area[1]!==area)continue;
  let rank=keys.length?Infinity:9,matched='',focus=-1;
  function match(value:string,base:number,i=-1){
   if(!value||base>=rank)return;
   const term=norm(value);
   for(const k of keys){
    const score=term===k?base:term.includes(k)?base+4:Infinity;
    if(score<rank){rank=score;matched=value;focus=i}
   }
  }
  if(keys.length){
   match(topic.code,0);match(topic.label,1);
   for(const token of topic.label.split('・'))match(token,1)
   for(const alias of (concepts[topic.code.slice(2)]??'').split(' '))match(alias,2);
   for(const title of topic.area)match(title,3);
   topic.members.forEach((word,i)=>{
    match(word.form,0,i);match(word.reading,0,i);
    for(const term of terms[idOf(word)]??[])match(term,2,i);
   });
   topic.source?.words.forEach(([,form,reading],i)=>{match(form,0,i);match(reading,0,i)});
  }
  if(Number.isFinite(rank))results.push({...topic,rank,matched,focus});
 }
 return results.sort((a,b)=>a.rank-b.rank||b.members.length-a.members.length||a.code.localeCompare(b.code));
}

export type Round={queue:Candidate[];seen:number;retry:Candidate[]};
export const begin=(queue:Candidate[]):Round=>({queue,seen:0,retry:[]});
export function advance(round:Round,repeat:boolean):Round{
 const current=round.queue[round.seen];
 if(!current)return round;
 return {...round,seen:round.seen+1,retry:repeat?[...round.retry,current]:round.retry};
}

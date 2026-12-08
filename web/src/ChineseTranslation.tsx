import type {ChineseRevision} from './catalog.ts';
import {revisionLabel} from './chinese-revision-view.ts';

export function ChineseTranslation({glosses,revision}:{glosses:{text:string}[];revision?:ChineseRevision}){
 return <>
  <p className="zh" data-chinese-revision={revision?true:undefined}>{(revision?.glosses??glosses.map(g=>g.text)).join('；')} <small>{revision?revisionLabel(revision):'源译文 · 未独立审校'}</small></p>
  {revision&&<details data-original-chinese><summary>查看原译文与修订说明</summary><p>Tomoshi 原译文：{glosses.map(g=>g.text).join('；')}</p><p>{revision.reason}</p>{revision.evidence.length>0&&<p>{revision.evidence.map((url,i)=><span key={url}>{i>0?' · ':''}<a href={url} target="_blank" rel="noreferrer">核查资料 {i+1}</a></span>)}</p>}</details>}
 </>;
}

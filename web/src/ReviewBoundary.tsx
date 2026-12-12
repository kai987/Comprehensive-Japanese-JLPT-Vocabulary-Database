import {UiContext} from './ui-language.tsx';
import {Component} from 'react';
import type {ReactNode} from 'react';

/** Keep the dictionary usable if a lazily loaded study chunk fails. */
export class ReviewBoundary extends Component<{children:ReactNode},{failed:boolean}>{
 static contextType=UiContext;
 declare context:React.ContextType<typeof UiContext>;
 state={failed:false};
 static getDerivedStateFromError(){return {failed:true}}
 render(){
  const {t}=this.context;
  return this.state.failed?<section className="study" role="alert"><p>{t("智能复习加载失败，学习记录未被清除。可返回词汇浏览或刷新页面重试。")}</p><button type="button" onClick={()=>location.reload()}>{t("刷新页面")}</button></section>:this.props.children;
 }
}

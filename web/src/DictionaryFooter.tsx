import {useUi} from './ui-language.tsx';
import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'>;
export function DictionaryFooter({meta}:Props){
 const {t}=useUi();
 return <>
 <footer><h3>{t("数据来源及许可")}</h3>{meta&&Object.values(meta.credits).map((c,i)=><p key={i}>{c}</p>)}<p><a href="https://www.edrdg.org/">EDRDG</a> · <a href="https://github.com/tomoshi-app/tomoshi-dict-data">{t("Tomoshi 开放数据")}</a> · <a href="https://github.com/stephenmk/yomitan-jlpt-vocab">{t("社区 JLPT 标签")}</a> · <a href="https://www.edrdg.org/wiki/Tanaka_Corpus.html">{t("例句来源")}</a> · <a href={meta?.license??'https://creativecommons.org/licenses/by-sa/4.0/'}>CC BY-SA 4.0</a> · <a href="./opencc-notices.txt">OpenCC-JS</a></p><p>{meta?.modifications??t("本地模式只面向本人研究。")} {t("不代表来源方认可或官方 JLPT 项目。开放版不包含受限考试、BCCWJ、JEV 数据。")}</p><p>{t("词性分类取自 JMdict 各义项的词性并集，不代表每种读音都具有该词性。例句及中文释义仍需结合语境核对。")}</p></footer>
 </>;
}

import {useUi} from './ui-language.tsx';
import type {DictionaryModel} from './useDictionaryModel.ts';

type Props=Pick<DictionaryModel,'meta'>;
export function DictionaryFooter({meta}:Props){
 const {t}=useUi();
 return <>
 <footer><h3>{t("数据来源及许可")}</h3>{meta&&Object.values(meta.credits).map((c,i)=><p key={i}>{c}</p>)}<p><a href="https://www.edrdg.org/">EDRDG</a> · <a href="https://github.com/tomoshi-app/tomoshi-dict-data">{t("Tomoshi 开放数据")}</a> · <a href="https://github.com/stephenmk/yomitan-jlpt-vocab">{t("社区 JLPT 标签")}</a> · <a href="https://www.edrdg.org/wiki/Tanaka_Corpus.html">{t("例句来源")}</a> · <a href={meta?.license??'https://creativecommons.org/licenses/by-sa/4.0/'}>CC BY-SA 4.0</a> · <a href="./opencc-notices.txt">OpenCC-JS</a></p><p>{meta?.modifications??t("本地模式只面向本人研究。")} {t("不代表来源方认可或官方 JLPT 项目。开放版不包含受限考试、BCCWJ、JEV 数据。")}</p><p>{t("词性分类取自 JMdict 各义项的词性并集，不代表每种读音都具有该词性。例句及中文释义仍需结合语境核对。")}</p>{meta?.mode==='public'&&<section tabIndex={-1} id="wlsp-credits">
   <h3>{t("语义资料与许可")}</h3>
   <p>{t("国立国语研究所")} · NINJAL · <a href="https://www2.ninjal.ac.jp/bunruigoihyo/">{t("分类词汇表")}</a> · <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/">CC BY-NC-SA 3.0</a></p>
   <p>{t("本项目筛选并整理了以下非商业语义资料。匹配结果未经人工审校，不参与搜索排名和评分。")}</p>
   <p><a href="https://github.com/masayu-a/WLSP">WLSP</a> · 国立国語研究所 (2004)『分類語彙表増補改訂版データベース』ver.1.0 (2018 ver.1.0.1)</p>
   <p><a href="https://github.com/masayu-a/WLSP2UniDic">WLSP2UniDic</a> · 国立国語研究所 (2020)『分類語彙表番号-UniDic語彙素番号対応表』ver.1.0.2 · 近藤明日子・田中牧郎 (2020)「分類語彙表番号-UniDic語彙素番号対応表」の構築『国立国語研究所論集』18, 77–91.</p>
   <p><a href="https://github.com/masayu-a/WLSP-antonym">WLSP-antonym</a> · National Institute for Japanese Language and Linguistics (2019), ver.1.0 · <a href="https://doi.org/10.5715/jnlp.28.60">加藤祥ほか (2021)『分類語彙表』に対する反対語情報付与</a></p>
  </section>}</footer>
 </>;
}

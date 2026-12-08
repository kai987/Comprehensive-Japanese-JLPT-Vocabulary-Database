# 日文释义来源与可复现导入

本页记录 2026-12-09 核实的来源、许可、原始文件和适配器边界。导入器在
`scripts/japanese_sources.py`，原始文件的固定 URL、大小、SHA-256 在
`scripts/japanese-source-lock.json`。这里的数量是来源数据量，不代表已经匹配到
JMdict 的词条或义项数量。

## 本期来源决策

| 来源 | 状态 | 发布条件与本期范围 |
| --- | --- | --- |
| Japanese WordNet 2.1 | 已适配 | 使用日文定义和例句，保留完整 Japanese WordNet 许可、署名与来源链接 |
| OMW English Wordnet 2.0 | 已适配，作为义项证据 | 以唯一 ILI 连接英文 lemma 和 definition；保留完整 Princeton WordNet 3.0 许可；英文不进入日文释义字段 |
| 基本動詞ハンドブック 2023-12-04 | 已适配 | 官方 XML 为 CC BY-SA 4.0；保留作者、DOI、许可和修改说明；仅定义与直接教学例句 |
| 日文 Wiktionary | `eligible`，本期未导入 | 文本可以按 CC BY-SA 4.0 复用；后续适配器须保存页面、修订及署名信息，区分语种和引文 |
| IPALBV／IPALBA／IPALBN | `link_only` | GSK 分发需要申请；原始分发、派生数据和产品使用有不同条件，尚未完成所需申请与产品署名协商 |
| JEV | `link_only` | 官方要求限研究、教育用途，并要求不要二次分发 |

## 获取、校验与调用

下载操作显式执行；`load_sources()` 本身不联网。

```bash
python -m scripts.japanese_sources download --directory /path/to/japanese-source-cache
python -m scripts.japanese_sources inspect --directory /path/to/japanese-source-cache
```

```python
from scripts.japanese_sources import load_sources

records, credits = load_sources('/path/to/japanese-source-cache')
```

覆盖率研究可另用 `load_coverage_sources(directory)`，返回
`(records, credits, forms_by_key)`。附加映射保留原始 `Lemma/Form` 或义项 `hyoki`
明确写出的表记，包括没有读音的词条，用于计算“只看表记”的覆盖上界；这不是
精确配对证据。映射键为 `source:sourceEntry:sourceSense`，不改变标准记录与哈希。

缓存需要三个文件：

| 缓存文件 | 字节数 | 固定原始下载地址 |
| --- | ---: | --- |
| `wordnet-2.1.tar.xz` | 4,563,920 | [wnja v2.1 release](https://github.com/bond-lab/wnja/releases/download/v2.1/wnja-2.1.tar.xz) |
| `omw-en-2.0.tar.xz` | 11,288,332 | [OMW v2.0 release](https://github.com/omwn/omw-data/releases/download/v2.0/omw-en-2.0.tar.xz) |
| `handbook-xml.zip` | 2,469,130 | [NINJAL Repository XML](https://repository.ninjal.ac.jp/record/2000145/files/xml.zip) |

```text
wordnet-2.1.tar.xz
e6f141db243a78c729f5ef29a0dd2bdf434087dae170ad49b01034f19d9ff584

omw-en-2.0.tar.xz
0e09dfb7f096bc3f10b9de68ffecf13839fa22ae46fd9b227cec890d204ca1dc

handbook-xml.zip
0de03462b7ec86d3e934c70931172cd69b107cb8e42394afefff28a50130d4d9
```

下载器首先检查已有文件。大小或摘要不符会报错，不会悄悄复用或覆盖。新下载先写
临时文件，全部通过验证后才移入缓存；失败时删除临时文件。导入前再次检查每个
压缩包的大小与 SHA-256。

tar 和 zip 成员只通过归档读取接口读取，不将成员路径展开写入文件系统。解析器
拒绝路径穿越、链接成员和重名成员。XML 不加载 DTD、不访问网络、不展开外部实体；
需要导入的文本如果含未展开实体则报错。文件锁只覆盖这里列出的固定版本，升级
来源时应重新核对许可、校验值、字段和实际统计。

## 统一记录格式

每条记录对应来源内部的一个词条义项，不声称它与 JMdict 已经等价。

```json
{
  "source": "wordnet",
  "sourceEntry": "来源词条 ID",
  "sourceSense": "来源义项 ID",
  "sourceHash": "64 位小写 SHA-256",
  "text": "日文定义",
  "examples": ["日文例句"],
  "pairs": [{"form": "实际表记", "reading": "实际读音"}],
  "pos": ["v"],
  "englishGlosses": ["英文 lemma"],
  "englishDefinitions": ["英文 definition"]
}
```

- `source` 仅为 `wordnet` 或 `verb_handbook`。
- `sourceEntry`、`sourceSense` 均保留来源身份；Handbook 使用 XML 文件词头标识与
  `definition@no`。不同来源的义项序号不能直接对应。
- `sourceHash` 覆盖除 `sourceHash` 本身之外的全部字段，包括英文证据、例句和表记。
- `pos` 只使用 `n`、`v`、`a`、`r`；WordNet 的形容词卫星类型 `s` 规范化为 `a`。
- `pairs` 只组合该来源词条明确给出的表记和读音。片假名转平假名属于机械规范化，
  不借助 JMdict 或模型猜测未知读音。没有明确读音时保留 `pairs: []`，下游不得据此
  生成猜测的词条匹配。
- `englishGlosses` 是英文词条 lemma，`englishDefinitions` 是英文定义；两种证据
  分开存储，均不能填充 `text`。Handbook 这两个字段为空列表。

哈希的唯一计算方式为：

```python
payload = {key: value for key, value in record.items() if key != 'sourceHash'}
source_hash = hashlib.sha256(json.dumps(
    payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')
).encode('utf-8')).hexdigest()
```

来源词形或英文证据的修改都会改变哈希，使下游审核可以识别来源变化。

## WordNet：日文定义和英文义项证据

[官方日文下载页](https://bond-lab.github.io/wnja/jpn/downloads.html) 标明当前版本
2.1，发布于 2026-10-24，使用 WN-LMF 1.4。旧版 1.1 的 SQLite 仍可下载，但本期
使用 2.1，不将 1.1 称为最新版。

导入路径如下：

1. 读取日文 `LexicalEntry/Lemma`、`Form` 和 `Sense`；`Sense@synset` 指向来源义项。
2. 只保留继承或明确声明为 `ja` 的 `Definition` 和 `Example`。本包的 `Lexicon`
   语言为 `ja`，但有 445 个定义节点显式标为 `language="en"`，必须排除。
3. 以日文与英文 `Synset@ili` 唯一对应取得英文定义和 lemma。不以词序、义项序号
   或替换 ID 前缀建立对应。
4. 若英文 ILI 缺失或有多条候选，英文证据保持为空；不选取看起来最接近的一条。
5. 对 JMdict 的最终义项匹配由上层完成，不能把词头命中等同于每个义项都已确认。

固定包的实际统计：

| 项目 | 数量 |
| --- | ---: |
| 日文 LexicalEntry | 90,706 |
| 日文 Sense | 148,703 |
| 日文包全部 Synset／Definition 节点 | 67,509 |
| 日文定义节点 | 67,064 |
| 明确为英文而被排除的定义节点 | 445 |
| 被日文词条实际引用的 synset | 57,885 |
| 其中能唯一对齐英文 ILI 的 synset | 56,849 |
| 导出的词条义项记录 | 147,969 |
| 含英文匹配证据的记录 | 146,787 |
| 缺少来源明确读音、`pairs=[]` 的记录 | 1,021 |
| 英文包 LexicalEntry | 156,584 |
| 英文包 Sense | 206,978 |
| 英文包 Synset／Definition | 117,659 |

67,509 与官方所称的 67,064 日文定义并不矛盾：差值正是 445 个显式英文节点。
英文 ILI 覆盖不是 100%；没有对齐证据的记录继续保留空英文列表。

日文词条形式中可能出现同一词条的多个显式读音，适配器在该 `sourceEntry` 内保留
这些组合。不同 `sourceEntry` 的表记或读音不会合并。所有例句仍是 WordNet 原义项
的例句；不宣称每句都含正在匹配的具体词形。

### WordNet 许可与署名

- [Japanese WordNet 完整许可](https://bond-lab.github.io/wnja/license.txt)
- [Princeton WordNet 完整许可](https://wordnet.princeton.edu/license-and-commercial-use)
- [OMW 官方导出仓库](https://github.com/omwn/omw-data)

两种许可均允许使用、复制、修改和分发，要求在副本中保留版权声明及免责声明，
并限制将机构名称用于背书宣传。`credits` 中的两个 `licenseText` 直接从锁定归档
的完整 `LICENSE` 文件读取，不用一个简短许可标签代替原文。

## 基本動詞ハンドブック：义项表记和直接教学例句

官方数据：[NINJAL Repository](https://repository.ninjal.ac.jp/records/2000145)，
DOI [10.15084/0002000145](https://doi.org/10.15084/0002000145)。
其 [readme](https://repository.ninjal.ac.jp/record/2000145/files/readme_ja.txt) 明确
作者、版本和 CC BY-SA 许可；仓库文件链接进一步明确版本为
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。网站页脚的版权
声明不能取代这个数据包的专门开放许可。

适配器读取：

- 词头的 `verb` 与 `verb_kana`；
- 义项的 `definition@no` 与 `gosyaku`；
- 义项专属 `hyoki`，限制本义项的实际表记；仅在该字段缺失或为空时回退到词头表记；
- 直接的 `definition/examples/example`，包含声音或动画对应的文字教学例句。

诸如 `空ける（開ける）` 的括号内形式是来源明确写出的替代表记，保留为独立
表记组合。不会把同一动词其他义项的 `hyoki` 广播到当前义项。

明确排除 `collocation/.../corpus_examples`、说明段落中的句子、错误用例和第三方
作品引文；不抓取音频、视频或图片。例句中的全角目标词花括号 `｛｝` 被去除，
文字内容和源义项身份保留。

实际导出 190 个词头、2,154 个义项。直接教学例句共有 13,014 个 XML 节点，其中
1 个为空；导入 13,013 个非空节点，再在每个义项内去重。该数量包括动画配套文字，
不是音频文件数量。

数据署名：パルデシ, プラシャント（Pardeshi, Prashant）編，
『基本動詞ハンドブック』，東京：国立国語研究所 研究系，2023，版本 2023-12-04。
公开的派生数据继续使用 CC BY-SA 4.0，注明抽取、规范化和例句标记移除等修改。

readme 还明确音视频适用同一许可；媒体发布在
[Zenodo 10.5281/zenodo.10065382](https://doi.org/10.5281/zenodo.10065382)。
音频 ZIP 为 2,008,444,895 字节，动画 ZIP 为 6,570,055,653 字节，本期不下载这些文件。

## 其他候选来源的边界

### 日文 Wiktionary：可用，尚未适配

[版权政策](https://ja.wiktionary.org/wiki/Wiktionary:%E8%91%97%E4%BD%9C%E6%A8%A9)
允许文本按 CC BY-SA 4.0 使用。[官方 dump 索引](https://dumps.wikimedia.org/jawiktionary/latest/)
本次显示 2026-12-01 的 `pages-articles.xml.bz2` 为 96,789,330 字节。后续应锁定
具体 dump 日期和哈希，并处理日语章节、词性、模板、页面修订和作者历史来源。

文本许可不自动适用于所有音频或图片；引用作品的例句也不能去掉原出处后当作
普通自撰例句。本期没有以整页抓取或机器翻译冒充日文词典适配器。

### IPAL：查询链接，申请与分发条件尚未解决

[GSK 官方分发页](https://www.gsk.or.jp/catalog/gsk2007-d/) 覆盖动词 861、形容词
136、名词 1,081 个词头，格式为 Shift-JIS、13.5 MB ZIP／CD-ROM。获取需要提交
[利用申请书兼誓约书](https://www.gsk.or.jp/files/catalog/GSK2007-D/GSK2007-D_seiyaku.doc)。

一般条款限制将原资源全部或部分向第三方分发；特别条款允许修改辞书数据并在
注明原资源、自负责任的条件下分发修改版，说明文档不允许修改。产品使用还要求
与 GSK 协商署名方式。因此当前记录为 `link_only`，不能简化成“永久禁止派生分发”，
也不能视为已经取得无条件开放授权。本期没有申请或联系第三方。

### JEV：查询链接，不导入公开数据包

[JEV 官网](https://jreadability.net/jev/) 要求研究、教育用途，并明确要求不要
二次分发；部分释义和例句还来自其他辞书内容。保留 `link_only`，不将内容打包进
公开站点。

## credits 和发布要求

`load_sources()` 返回三个来源署名项，`id` 分别为 `wordnet`、`wordnet_english`、
`verb_handbook`。每项含下列非空字符串字段：

```text
id, name, version, url, license, licenseUrl,
licenseText, attribution, modifications
```

发布层应将这些信息随派生数据一起提供，展示来源与许可链接，并保留完整 WordNet
许可文本。这里返回 `credits` 不等于发布页已经展示署名，上层构建和校验仍须检查
它们确实随站点交付。Handbook 修改后的数据应继续标注 CC BY-SA 4.0。

## 已知覆盖缺口与验证

固定 WordNet 2.1 和 Handbook 版本均没有「構える／かまえる」的明确词头记录。
不得把「身構える」或「構え」的释义挪给它，也不能因为别的词条例句出现「構える」
就声称已经拥有这个词的日文释义。这个词需要其他经过审核的来源或明确的暂缺状态。

运行无网络、合成输入的边界测试：

```bash
python -m unittest tests.test_japanese_sources -v
```

运行固定真实包的统计、身份、哈希与许可验收：

```bash
VOCAB_JA_SOURCE_DIR=/path/to/japanese-source-cache \
  python -m unittest tests.test_japanese_sources -v
```

测试覆盖 ILI 跨编号对齐及歧义拒绝、显式语言过滤、未知读音、义项专属表记、第三方
语料引文排除、完整许可证、归档路径及实体处理、下载完整性和可重算的单条源哈希。
真实包统计仅在显式提供缓存目录时运行，不在常规测试中联网下载大文件。

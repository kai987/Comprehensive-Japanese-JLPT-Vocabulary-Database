# 日语综合词汇数据库：历史开发记录

[日本語（主 README）](../README.md) | [English](README.en.md) | [简体中文（新版 README）](README.zh-CN.md)

[打开在线词典与学习网站](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)

> 本文为原中文 README 的历史归档，保留截至 2026 年 12 月 10 日的详细开发记录。部分早期描述、版本号和数据快照仅反映当时状态；当前项目概览请参阅[新版中文 README](README.zh-CN.md)或[日文主 README](../README.md)。

N1–N5 已接入 **UniDic 2025.12** 辞书形音调，覆盖 **7,152 / 7,777** 个词条。
N3–N5 本轮新增 **3,279** 条原创日中例句，并补入「茹でる」经确认的历史义例句。
音调支持编号、分拍高低图、表记／读音切换及来源许可；缺失值保留，未确认义项不以相近用法填充。
详见[本轮补充与验证](../docs/sense-example-n3-n5-20261210.md)和[音调数据与覆盖口径](../docs/pitch-accent.md)。

独立的日语词汇数据基础设施，面向 N1–N5、通用日语及其他学习应用。当前版本 **V1.11.0**，
提供可追踪的日文释义审校、精确义项绑定的中日学习说明与辞书形音调。
独立词汇库、IT 日报及 N1 沉浸式陪练通过固定版本的 SDK 共用词汇数据。
本轮已通过正式来源重建、Pages 部署和线上 SDK 全量回读，正式目录版本为 `59cbbe80307dc641b4f6`。
发布状态与证据见[正式发布凭据](../validation/sense-examples-n3-n5-20261210-release.json)。
全部 7,777 个 N1–N5 词条至少有一条例句；仍有 40 个精确义项保留来源疑点，继续计入覆盖率分母。

## 快速开始

Python 3.10+。将自行取得的原始文件放在 data/raw/，将有权使用的固定测试样本放在 data/private/。不要将未经许可的词典、语料库或考试数据提交到公开仓库；本项目保留的 UniDic 音调摘录遵循下述来源许可。

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/vocab.py build data/raw/JMdict_NG.gz data/processed/dictionary.sqlite
python scripts/vocab.py stats data/processed/dictionary.sqlite
python scripts/vocab.py lookup data/processed/dictionary.sqlite 間柄 --reading あいだがら
python scripts/vocab.py lookup data/processed/dictionary.sqlite --id 1215660
python scripts/vocab.py coverage data/processed/dictionary.sqlite data/private/sample.csv
```

对于已验证的 2026-12-06 NG 1.10 快照，可在 build 添加 --expected-entries 219410，在 coverage 添加 --expect-c 578 579。更新快照时不要沿用旧词条数量断言。默认拒绝覆盖现有数据库；显式 --replace 会在新数据库通过完整性检查后原子替换，学习进度须另存。构建产物约 374 MiB，需预留充足临时磁盘空间。

## 数据设计与范围

- ent_seq 是 JMdict 稳定词条标识；sense_no、表记和读音序号是**快照内**序号，不视为跨版本稳定 ID。
- 保留完整词条 XML、DTD 实体代码、读音限制和义项限制、NG xref 全部已知属性。候选搜索使用 NFKC 与假名归一并尊重 re_restr/re_nokanji；不自动合并同音词，不推断活用、词性或义项。
- 当前查询为精确候选检索，非全文检索。结构化例句导入、词性继承的解析视图、跨快照义项迁移、考试标签及公共导出均属于后续版本。
- coverage CSV 要求 word_id, lemma, reading_hiragana, sample_A, sample_B, sample_C；组标记为 0/1，ID 唯一。命中仅指存在匹配候选；多个候选单独计数。固定样本不是完整 JLPT 历年试题集。

详见 docs/data-model.md、docs/roadmap.md、validation/v1.0.json。

## 数据来源及许可

代码沿用仓库 LICENSE；第三方数据不受代码许可证覆盖。JMdict 由 Electronic Dictionary Research and Development Group (EDRDG) 提供：https://www.edrdg.org/jmdict/j_jmdict.html 。原始文件：https://ftp.edrdg.org/pub/Nihongo/JMdict_NG.gz 。使用及分发前应遵循 EDRDG 当前许可、署名及更新要求：https://www.edrdg.org/edrdg/licence.html 。例句、BCCWJ、等级库和考试材料的许可须分别审查。公开仓库保存代码、合成测试、项目原创学习补充、文档和验证指标，并保存按 BSD-3-Clause 许可分发的固定 UniDic 音调摘录及完整声明；不公开未经许可的第三方数据或试题。公开 Pages 仅发布经许可白名单与完整性核验的词汇分片；本地研究数据仍不公开。音调来源的具体范围与提取凭据见[音调数据说明](../docs/pitch-accent.md)。

## V1.2 BCCWJ 词频侧库

已实现 LUW/SUW 独立本地导入、词条候选查询及固定样本回归；使用方法见 [docs/frequencies.md](../docs/frequencies.md)，验收见 [validation/v1.2.json](../validation/v1.2.json)。不公开语料库数据。

## V1.3 JLPT 考试证据侧库

实现冻结样本、考试记录、缺失题位与证据等级的本地管理，见 [docs/exams.md](../docs/exams.md) 和 [validation/v1.3.json](../validation/v1.3.json)。不公开真实试题或私有记录。

## V1.4 等级与优先级

本地整合 Tomoshi、JEV、Shikken 与考试证据、BCCWJ 频率代理，生成可追溯学习评分。见 [docs/priority.md](../docs/priority.md)、[validation/v1.4.json](../validation/v1.4.json)。

## V1.5 中文释义与辨析

保守对齐 Tomoshi 中文源义项，保留原始使用说明及数据许可。见 [docs/chinese.md](../docs/chinese.md)、[validation/v1.5.json](../validation/v1.5.json)。

2026-12-08 完成既有中文的全量格式筛查及 N1–N5 逐项 AI 复核，修订保留原文和精确来源绑定。检查范围、逐条修改及未完成人工审校的说明见 [中文释义复核记录](../docs/chinese-source-review-20261208.md)。

## V1.6 词汇检索与学习界面

提供公开分片数据学习网页、本地六层数据 API，以及 GitHub Pages 构建配置。参见 [使用说明与许可边界](../docs/v1.6-web.md)。

## V1.7 智能复习与数据更新

浏览器 IndexedDB 学习历史、FSRS-6 复习、备份合并、保守词条版本迁移、数据库快照对比和考试审核迁移。见 [V1.7 使用及维护说明](../docs/v1.7-study.md)。

## V1.8 跨项目共享词汇服务

[词汇数据库](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) · [IT 日报](https://kai987.github.io/japan-it-ai-daily/) · [N1 陪练](https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/)

共享 SDK 固定源码版本，按需读取经校验的公开词库。参见 [SDK](../docs/shared-sdk.md)、[联合词汇身份](../docs/cross-project-registry.md)、[统一复习](../docs/shared-review.md) 与 [联合验收](../docs/cross-project-acceptance.md)。

## V1.8.6–V1.8.9 历史词汇关联与核查

独立解析器、正文/原形读音证据、39 组扩展项及 25 条限定语境的歧义候选。参见 [词汇解析与回归口径](../docs/lexical-resolution.md)。


## V1.9 日文释义与多语言显示

此前三站共享服务的部署和核验记录见 [V1.9.1–V1.9.3 发布说明](../docs/v1.9.3-release.md)、[正式 CI](../validation/v1.9.3-learning-ci.json)及[线上验收](../validation/v1.9.3-learning-live.json)。最初的日文释义接入记录保留于 [V1.9.0 发布说明](../docs/japanese-definitions-release.md)及[验收报告](../validation/v1.9.0-japanese.json)。

引入 Japanese WordNet 2.1 和国立国语研究所《基本動詞ハンドブック》开放数据。来源许可、下载校验和导入边界见 [日文来源说明](../docs/japanese-sources.md)；固定 N1 样本的来源覆盖与实际发布覆盖分开记录于 [覆盖率汇总](../docs/japanese-coverage.json)。

日文释义以独立、可校验的分片发布。网页默认日文优先，可切换中文和英文；未确认义项对应的来源参考独立展示，原创补充保留 AI 辅助与人工审校状态。表记、读音限制、词条指纹和原复习记录继续沿用。

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.japanese_sources inspect --directory data/raw/japanese
python scripts/catalog.py export data/processed/dictionary.sqlite data/public \
  --examples data/processed/examples.sqlite --tomoshi data/raw/tomoshi.db \
  --japanese-sources data/raw/japanese
python -m scripts.japanese_review queue data/public data/private/japanese-review.json --kind all --limit 200
```

完整发布仍使用 `scripts.production_build` 的核验和 seal；本地服务可通过 `--japanese-catalog <同快照已seal的公开词库目录>` 加载日文资料。操作、审校、SDK 兼容说明见 [日文释义维护说明](../docs/japanese-definitions.md)。

## V1.9.1–V1.9.2 阅读与审校

三个界面按实际可读内容展示义项，保留独立例句和原始编号，将空记录合并说明。两个学习端可原位展开超过十个的可读义项；日文参考与候选分组折叠，标明数量，并可查看超过十二条的全部记录。

审校队列支持显式重点词、公开课程词和社区等级优先级，仍保留实际表记、读音与义项限制。批次保存来源、目标和中文／例句上下文的指纹，可记录草稿、保留歧义、暂缓或否决，检查变更并生成并列报告。处理状态不会变成人工审校状态。

```sh
python -m scripts.japanese_review queue data/public data/private/ja-priority.json \
  --priority-file scripts/japanese-review-priorities.json --prefer-level N1 \
  --only-priority --kind missing --limit 200
python -m scripts.japanese_review batch data/public data/private/ja-priority.json \
  data/private/ja-batch.json --batch-id n1-initial
python -m scripts.japanese_review report data/public data/private/ja-batch.json \
  data/private/ja-review.html
python -m scripts.japanese_review recheck data/public data/private/ja-batch.json \
  data/private/ja-recheck.json
python -m scripts.japanese_review evaluate tests/fixtures/japanese-review-evaluation-v1.json \
  data/private/ja-evaluation.json --catalog data/public --sources data/raw/japanese
```

优先级规则见[维护说明](../docs/japanese-definitions.md)，批次和报告见[批次指南](../docs/japanese-review-batches.md)，固定评估集及指标口径见[评估说明](../docs/japanese-review-evaluation.md)。合成契约测试、公开词例的 AI 辅助判断与人工基准分别统计；通过测试不代表人工确认了词义匹配准确率。真实词库正文、批次和 HTML 报告保留在本地，公开仓库保存工具、合成案例、最小评估元数据及聚合结果。

## V1.9.3 重点词的中日学习说明

首批覆盖 30 个公开课程标为 N1 的词条，以及用户指定的「構える」，共 31 个词条。新增 47 条原创日文释义和例句；保留「構える」原有 7 条日文补充，合计 54 条义项学习说明、52 组完整中日对照例句及 108 组搭配。中文说明包括释义、用法和相近表达辨析，页面可折叠展开用法内容。

这批内容全部标为“项目原创学习补充 · AI 辅助 · 未审校”，人工审校数为 0；课程的 N1 标签不是官方 JLPT 词表。学习内容遵守原词条、义项、表记和读音限制，例如「埋まる」的相关说明使用 `うまる`，不会扩展到未获许可的读音。「手数」的课程步数用法未被强行确认为当前辞典的棋类义项，原课程内容保持原样。

新文件 `japanese-learning.json` 与父日文补充、目标上下文及原例句逐条绑定，并加入公开完整性清单。SDK 1.2 通过 `getEntry(id, { japanese: true, learning: true })` 显式加载；旧调用没有额外学习文件请求。学习资料失败时保留可用词典释义，允许重试；日文、中文和英文切换不会改变原学习记录。

数据字段、维护及独立审计见[学习说明规范](../docs/japanese-learning.md)，首批选词与语义边界见[内容批次说明](../docs/japanese-learning-batch-001.md)，正式验收见[发布记录](../docs/v1.9.3-release.md)及[机器可读报告](../validation/v1.9.3-learning.json)。

### 后续按义项补例：第二批

2026-12-09 继续为 104 个词条的 142 个 N1 缺例句义项补充原创日中例句，包括
「相」的两种接头辞功能及常用动词、名词、形容词、副词。第二批完成时，原创学习层累计为
135 个词条、196 个义项、196 组日中例句及 322 组搭配；全部仍为 AI 辅助、
未人工审校。首批内容保持不变。

正式基线的 N1 可读义项共 5,390 个，本批将缺例句义项从 2,479 个减少到 2,337
个；全库缺口从 222,567 个减少到 222,425 个，尚未全部补齐。新增统计工具按
实际义项去重，区分词条数、可读义项、隐藏记录、来源参考及不同语言下的显示，
并接入正式构建报告。详见[第二批内容与覆盖口径](../docs/sense-example-batch-002.md)、
[验收汇总](../validation/sense-examples-batch-002.json)及[统计命令](../docs/examples.md)。

### N1 全量缺口补充（2026-12-09）

本轮逐项处理此前全部 2,337 个 N1 缺例句义项，新增 **2,334 组日中例句**。
N1 可读义项覆盖达到 **5,387 / 5,390（99.9443%）**，
剩余 3 个源数据疑点保持缺口并列出依据，未从分母剔除。学习层累计 1,499 个词条、
2,530 条说明与日中例句；原有 196 条保持不变，全部仍为 AI 辅助、未人工审校。

范围、例句、三个待核实条目及验证方式见[N1 补充记录](../docs/sense-example-n1-20261209.md)、
[验收汇总](../validation/sense-examples-n1-20261209.json)和[逐条 AI 复核记录](../validation/sense-examples-n1-20261209-review.json)。

正式来源重建、浏览器检查与发布后回读均已通过，详见[N1 发布凭据](../validation/sense-examples-n1-20261209-release.json)。

### N2 全量缺口处理（2026-12-09）

逐项处理 N2 的 1,321 个缺例句义项，新增 **1,312 组原创日中例句**，
覆盖达到 **3,231 / 3,240（99.7222%）**。
全部 1,737 个 N2 词条至少有一条例句，另有 9 个来源疑点保留缺口及依据。
新增内容全部完成独立 AI 逐项复核，仍标为未人工审校；原有 2,530 条学习记录保持不变。
详见[N2 补充记录](../docs/sense-example-n2-20261209.md)、[验收汇总](../validation/sense-examples-n2-20261209.json)
和[逐条 AI 复核记录](../validation/sense-examples-n2-20261209-review.json)。

N2 已先独立发布并完成全量线上回读，之后发布音调；详见[N2 正式发布凭据](../validation/sense-examples-n2-20261209-release.json)。

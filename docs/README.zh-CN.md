# 日语综合词汇数据库

**Comprehensive Japanese JLPT Vocabulary Database**

[日本語（主 README）](../README.md) | [English](README.en.md) | 简体中文

[![Version](https://img.shields.io/badge/release-V3.3.0-blue)](../web/package.json)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](../requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](../LICENSE)
[![CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/workflows/ci.yml/badge.svg)](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/workflows/ci.yml)

面向 JLPT N1～N5 及通用日语学习的词汇数据库，提供日文、中文和英文释义、义项关联例句、日语音调、间隔重复学习，以及与其他学习应用的数据联动。

本项目旨在为日语学习者、教育与研究人员，以及开发日语学习应用的开发者提供独立、可验证的词汇数据基础设施。

**[打开在线词典与学习网站](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)**

## 主要功能

| 功能 | 说明 |
| --- | --- |
| 词汇检索 | 按表记、读音、词条 ID 或[中文释义](chinese-search.md)查询，支持五十音顺序、JLPT 等级及词性分类 |
| 多语言释义 | 默认优先显示日文，可切换中文和英文；逐义项管理来源与对应关系 |
| 例句与学习说明 | 义项关联例句、日中对照翻译、用法、近义表达辨析和常用搭配 |
| 日语音调 | UniDic 2025.12 辞书形音调、音调编号、逐拍高低图及表记／读音对应关系 |
| 学习与复习 | IndexedDB 学习记录、FSRS-6 间隔复习、备份、合并与版本迁移 |
| 数据联动 | 固定版本的共享 SDK、经验证的公开 JSON 分片、本地 API |
| 数据质量验证 | 来源追踪与 SHA-256 完整性检查、独立审计、缓存恢复及真实数据浏览器回归测试 |

## 数据发布情况

[惯用表达例句审阅](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/expression-review.html)提供 12,019 组日文例句和简体中文译文，均为未经人工审校的 AI 辅助草稿。意见可导出到本地文件。

**[V3.3.0](v3.3.0.md)** 在「主题词汇」中提供语义搜索、同类词辨析、主题自测和独立的分类词表，可浏览全部 895 个分类。

**[V3.2.1](v3.2.1.md)** 将 12,019 条日语例句和 25 道听写的 morioki 音频升级到 96 kbps。所有在线音频统一由 Cloudflare R2 提供。

**[V3.2.0](v3.2.0.md)** 将全词典 237,272 个不同读音统一为 96 kbps 的 morioki 合成音频。选择词条的表记和读音后即可在线播放。

**[V3.1.2](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.2)** 将跟读录音回放统一为与示范音频相同的按钮。支持普通、慢速回放，以及进度和音量调节。录音仅在当前题目中临时保留。

**[V3.1.1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.1)** 统一了播放、慢速播放和本地语音设置按钮的高度。加载、播放、跟读和重试状态直接显示在按钮内。再次点击正在播放的按钮即可停止。

**[V3.1.0](v3.1.0.md)** 为 JLPT 词汇、惯用表达、12,019 条日语例句与 25 道听写题提供 **morioki** 在线播放。打开网页即可收听，也可选择本机合成。

**[V3.0.3](v3.0.3.md)** 将词典、课程、听力和听写的朗读统一为 AivisSpeech 的 **morioki**。打开「设置本地语音」即可下载播放助手并查看用法。没有语音时仍可查看读音和原句。

**[V3.0.2](v3.0.2.md)** 在主词典对应义项下新增 12,019 组日中对照例句，均标明 AI 辅助、未经人工审校。可对照查看[耳に入る](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/?entry=2399890)的两个义项。

**[V3.0.1](v3.0.1.md)** 加快了大型单词本的备份和加密文件的读取。恢复预览按需显示冲突记录的完整内容，切换筛选条件或翻页时会保留已选项。现有文件格式和学习记录继续可用。

**[V3.0.0](v3.0.0.md)** 支持手动加密传输。用口令保护文件，在浏览器之间自行转移所选的学习记录。收藏和私人笔记需分别选择，导入前可预览冲突。无需账号，不会上传或自动同步。

**[V2.8.0](v2.8.0.md)** 新增个人词汇。可从词典或语境查询中收藏词语，按词或义项记录笔记，并加入多个词集。复习由你主动添加，含笔记的备份需单独选择导出。

**[V2.7.0](v2.7.0.md)** 支持同时保存 N5 至 N1 分级词典和完整词典，离线时可切换使用。每个词典可单独校验、修复、更新或移除，下载中断后可继续。

**[V2.6.0](v2.6.0.md)** 新增[考试练习](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review/exam)，各级两卷，共 100 道读音题。可选十分钟计时或不限时，支持标记、错题重练及本机历史。仅显示练习答对题数。因缺少干扰项人工审核记录，暂不提供计分语境题。

**[V2.5.0](v2.5.0.md)** 在「复习 → 词汇练习」中提供 25 道听写与跟读题，每级 5 道。可用本地 morioki 语音播放，或查看原句、假名及辞书形音调。录音为可选功能，仅在当前题目中临时保留。

**[V2.4.0](v2.4.0.md)** 在句子查词和词条对比中，分别展示词库原始例句与匹配义项、表记和读音的项目补充例句。补充例句不参与语境排序。本版逐条记录了84项仍待核实的问题。

**[V2.3.0](v2.3.0.md)** 新增本机「句子查词」。选中日语词语即可查看原形、候选义项和推荐依据，还可并排对比相关词条的用法限制和来源例句。离线可查询已下载等级。

**[V2.2.0](v2.2.0.md)** 在分级学习中新增可跳过的读音自测、今日计划和掌握情况。计划优先安排到期复习、薄弱词和未完成的课程，再根据每日目标和近期回忆率调整新词量。自测答案不保存，推荐在本机生成。

**[V2.1.0](v2.1.0.md)** 支持一次备份五个等级的课程进度、复习卡片和偏好设置。恢复前可预览更改，逐项处理冲突。词典更新后仅迁移词条和顺序均通过核对的课程。

**[V2.0.1](v2.0.1.md)** 修正了课程和练习中的读音选项，避免把同一写法的其他正确读音列为错误答案。离线学习同样适用，原有课程进度保持不变。

**[V2.0.0](v2.0.0.md)** 新增「分级学习」，将 N5～N1 的 7,777 个词条按读音分为 780 课。学完例句和读音后，可通过随堂测验检查掌握情况，并把错词加入复习。同一浏览器中的在线和离线课程共用进度，也可以按等级单独备份。

**[V1.19.0](v1.19.0.md)** 支持保存完整词典或单个 JLPT 等级（N5～N1）。更新时复用通过校验的文件，在兼容浏览器中压缩保存。新版本完整校验通过之前，原离线词典仍可使用。

**[V1.18.0](v1.18.0.md)** 在「智能复习」中加入每日目标、最近七天的回忆率和薄弱词专项练习。支持 N5～N1 读音选择、例句填空、听力跟读、发音录制回放和十题 JLPT 模拟练习。练习结果不改变复习计划。

**[V1.17.0](v1.17.0.md)** 修订了 30 条中文译文，在搜索联想和结果中标明 AI 修订、未经人工审校的译文。新增「つなぐ」金融义的日中对照例句。编辑者可按 UniDic 是否存在表记和读音一致的记录筛选音调缺口。

**[V1.16.0](v1.16.0.md)** 新增英文释义检索、输入联想、简繁转换、当前标签页的搜索记录和分义项相关词推荐。

**[V1.15.0](v1.15.0.md)**，支持按中文释义检索日语词条、按释义语言查看带例句的义项数，并提供离线审校工具。以下数据于 2026 年 12 月 12 日核验，后续可能随数据快照更新而变化。

| 等级 | 目标词条数 | 有例句的可读义项 / 全部可读义项 | 义项例句覆盖率 |
| --- | ---: | ---: | ---: |
| N1 | 3,054 | 5,387 / 5,390 | 99.94% |
| N2 | 1,737 | 3,232 / 3,240 | 99.75% |
| N3 | 1,648 | 3,901 / 3,916 | 99.62% |
| N4 | 646 | 1,861 / 1,865 | 99.79% |
| N5 | 692 | 2,304 / 2,313 | 99.61% |
| 合计 | 7,777 | 16,685 / 16,724 | 99.77% |

- 全部 7,777 个目标词条均至少有一条例句，但并非每个义项都有例句。
- 39 个存在来源或义项对应疑点的义项继续保留为未解决状态，并计入覆盖率分母。
- UniDic 音调覆盖 7,152 / 7,777 个目标词条（约 91.96%），其余 625 个词条不使用推测值补齐。
- 2026 年 12 月 10 日的补充新增 N3～N5 原创日中例句 3,279 组，以及 N2 动词「茹でる」一组经确认的历史义项例句。
- 项目原创学习说明与例句均标明 AI 辅助及人工审校状态；该次发布的原创学习记录中，人工审校完成数为 0。

JLPT 等级依据本项目的资料与学习分类，不代表官方完整 JLPT 词汇表。

详见：[正式发布凭据](../validation/sense-examples-n3-n5-20261210-release.json) · [例句补充与验证](sense-example-n3-n5-20261210.md) · [音调数据说明](pitch-accent.md)。

## 数据设计

- 使用 JMdict 的稳定词条标识 `ent_seq`；义项、表记、读音序号仅在同一数据快照内有效，不直接视为跨版本稳定标识。
- 保留完整 XML、DTD 实体代码、读音与义项限制及 NG 格式已知的交叉引用属性。候选检索使用 NFKC 和假名归一化，不在缺乏依据时合并同音异义词或推断活用、词性及义项对应关系。
- 日文释义以独立、可验证的分片发布。未确认的参考释义与匹配候选独立展示，不强行绑定为已确认义项。
- 保留中文释义原文、修订记录、来源绑定，以及学习补充的来源和审校状态。
- 公开数据附有完整性清单，仅将符合公开许可要求并通过核验的数据发布至 GitHub Pages；私有研究数据和学习记录与词典主体分离。

详见：[数据模型](data-model.md) · [开发路线](roadmap.md) · [初始版本验证](../validation/v1.0.json)。

## 快速开始

### 1. 构建本地词典

需要 Python 3.10 或更高版本。请在仓库根目录执行以下命令，将合法取得的原始资料放入 `data/raw/`，有权使用的评估样本放入 `data/private/`。

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/vocab.py build data/raw/JMdict_NG.gz data/processed/dictionary.sqlite
python scripts/vocab.py stats data/processed/dictionary.sqlite
python scripts/vocab.py lookup data/processed/dictionary.sqlite 間柄 --reading あいだがら
python scripts/vocab.py lookup data/processed/dictionary.sqlite --id 1215660
python scripts/vocab.py coverage data/processed/dictionary.sqlite data/private/sample.csv
```

仅针对已验证的 2026 年 12 月 6 日 NG 1.10 快照，可在构建命令中使用 `--expected-entries 219410`，在覆盖率命令中使用 `--expect-c 578 579`。更新数据快照时，不应沿用旧版词条数断言。

默认拒绝覆盖现有数据库；显式指定 `--replace` 后，新数据库通过完整性检查才会原子替换旧数据库。学习记录需单独保存，并预留充足的临时磁盘空间（该初始构建示例约 374 MiB）。

覆盖率 CSV 需要 `word_id, lemma, reading_hiragana, sample_A, sample_B, sample_C` 字段；组标记为 0/1，ID 唯一。存在匹配候选与存在多个候选分别统计。固定评估样本不代表完整的历年 JLPT 试题集。

### 2. 日文释义与例句数据

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.japanese_sources inspect --directory data/raw/japanese
python scripts/catalog.py export data/processed/dictionary.sqlite data/public \
  --examples data/processed/examples.sqlite --tomoshi data/raw/tomoshi.db \
  --japanese-sources data/raw/japanese
python -m scripts.japanese_review queue data/public data/private/japanese-review.json --kind all --limit 200
```

正式发布使用 `scripts.production_build` 完成构建、完整性核验与封存。本地服务可通过 `--japanese-catalog` 加载同一快照中已封存的公开词库目录。

[日文释义维护](japanese-definitions.md) · [审校批次指南](japanese-review-batches.md) · [固定评估集与统计口径](japanese-review-evaluation.md) · [例句覆盖率](examples.md)

### 3. Web 前端

`web/` 使用 React 19、TypeScript 和 Vite 开发。推荐使用与 CI 一致的 Node.js 24。

```sh
cd web
npm ci
npm test
npm run build
npm run dev
```

本地真实数据的配置方式及公开发布限制，参见 [Web 使用指南](v1.6-web.md)。

## 数据来源与许可

项目代码采用 [MIT License](../LICENSE)。第三方词典、语料库及学习资料分别遵循其自身许可与署名要求，不适用本项目的代码许可证。

| 数据来源 | 用途及参考资料 |
| --- | --- |
| JMdict / JMdict examples | EDRDG 提供的词汇、释义和例句。[官方网站](https://www.edrdg.org/jmdict/j_jmdict.html) · [原始数据](https://ftp.edrdg.org/pub/Nihongo/JMdict_NG.gz) · [许可说明](https://www.edrdg.org/edrdg/licence.html) |
| Japanese WordNet 2.1 / 基本動詞ハンドブック | 日文释义及来源匹配候选。[数据来源与许可](japanese-sources.md) |
| Tomoshi | 中文释义与用法补充。[中文数据说明](chinese.md) |
| BCCWJ | 在本地使用 LUW/SUW 词频数据。[词频数据说明](frequencies.md) |
| JEV / Shikken / 考试证据 | 学习等级与优先级参考。[学习优先级](priority.md) · [考试证据](exams.md) |
| UniDic 2025.12 | 辞书形音调，保留固定数据摘录及许可声明。[来源、BSD-3-Clause 等许可详情](pitch-accent.md) |

请勿向公开仓库提交未经许可的词典、语料库、真实考试题目或私有研究数据。GitHub Pages 仅发布通过许可白名单和完整性检查的数据。使用或重新分发第三方数据前，应核查相应许可及署名要求。

## 关联项目

以下学习服务以本数据库为共用词汇数据基础：

| 项目 | 服务 |
| --- | --- |
| 日语综合词汇数据库 | [在线词典与词汇学习](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) |
| Japanese N1 Immersive Sparring Partner | [N1 沉浸式陪练](https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/) |
| Japan IT & AI Daily | [日本 IT 与 AI 日报](https://kai987.github.io/japan-it-ai-daily/) |

[共享 SDK](shared-sdk.md) · [跨项目统一词汇标识](cross-project-registry.md) · [共享复习](shared-review.md) · [联合验收](cross-project-acceptance.md)

## 开发历史与技术资料

| 版本 | 主要更新及文档 |
| --- | --- |
| V1.0 | [词典基础设计](data-model.md) |
| V1.2 | [BCCWJ 词频](frequencies.md) · [验证](../validation/v1.2.json) |
| V1.3 | [JLPT 考试证据](exams.md) · [验证](../validation/v1.3.json) |
| V1.4 | [学习优先级](priority.md) · [验证](../validation/v1.4.json) |
| V1.5 | [中文释义与义项匹配](chinese.md) · [验证](../validation/v1.5.json) · [AI 辅助复核记录](chinese-source-review-20261208.md) |
| V1.6 | [词汇检索与学习 Web UI](v1.6-web.md) |
| V1.7 | [FSRS-6 复习、学习记录及数据更新](v1.7-study.md) |
| V1.8～V1.8.9 | [共享 SDK](shared-sdk.md) · [词汇关联与核查](lexical-resolution.md) |
| V1.9～V1.9.3 | [日文释义](japanese-definitions.md) · [覆盖率](japanese-coverage.json) · [发布说明](v1.9.3-release.md) · [学习说明规范](japanese-learning.md) |
| V1.9.3 之后 | [N1 例句补充](sense-example-n1-20261209.md) · [N2 例句补充](sense-example-n2-20261209.md) · [N3～N5 例句补充](sense-example-n3-n5-20261210.md) · [音调数据](pitch-accent.md) |

2026 年 12 月 11 日的 CI 优化，在保留全部 9 个构建场景与 8 次候选独立审计的前提下，将最终组装整合至最终验收任务。单次完整 CI 实测由 20 分 58 秒缩短至 15 分 43 秒，其中包含 runner 调度等待的波动，不保证每次运行均获得相同的提速幅度。

[CI 优化与验收记录](ci-inline-assembly-20261211.md) · [GitHub Actions](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions)

原中文版 README 的逐版本详细开发记录已单独归档：[历史开发记录（中文）](README.zh-CN.history.md)。

## 参与贡献

欢迎通过 [GitHub Issues](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/issues) 反馈错字、释义、例句、音调问题及功能改进建议。反馈词汇内容时，请尽可能附上表记、读音、义项编号和来源，以便准确核查。来源不明或未经确认的义项匹配不会作为已确认数据录入。

[日本語（主 README）](../README.md) | [English](README.en.md)

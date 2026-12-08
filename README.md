# Comprehensive Japanese JLPT Vocabulary Database

独立的日语词汇数据基础设施。以 N1 为首期学习场景，面向 N1–N5、通用日语、其他学习应用。当前版本 V1.9.2：独立词汇库、IT 日报及 N1 沉浸式陪练共享词汇服务，并提供可追踪的日文释义审校流程。

## 快速开始

Python 3.10+。将自行取得的原始文件放在 data/raw/，将有权使用的固定测试样本放在 data/private/。不要将原始或衍生词典、语料库、考试数据提交到公开仓库。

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

代码沿用仓库 LICENSE；第三方数据不受代码许可证覆盖。JMdict 由 Electronic Dictionary Research and Development Group (EDRDG) 提供：https://www.edrdg.org/jmdict/j_jmdict.html 。原始文件：https://ftp.edrdg.org/pub/Nihongo/JMdict_NG.gz 。使用及分发前应遵循 EDRDG 当前许可、署名及更新要求：https://www.edrdg.org/edrdg/licence.html 。例句、BCCWJ、等级库和考试材料的许可须分别审查。公开仓库只保存代码、合成测试、文档和汇总验证指标；不公开第三方原始/派生数据或试题。公开 Pages 仅发布经许可白名单与完整性核验的词汇分片；本地研究数据仍不公开。

## V1.2 BCCWJ 词频侧库

已实现 LUW/SUW 独立本地导入、词条候选查询及固定样本回归；使用方法见 [docs/frequencies.md](docs/frequencies.md)，验收见 [validation/v1.2.json](validation/v1.2.json)。不公开语料库数据。

## V1.3 JLPT 考试证据侧库

实现冻结样本、考试记录、缺失题位与证据等级的本地管理，见 [docs/exams.md](docs/exams.md) 和 [validation/v1.3.json](validation/v1.3.json)。不公开真实试题或私有记录。

## V1.4 等级与优先级

本地整合 Tomoshi、JEV、Shikken 与考试证据、BCCWJ 频率代理，生成可追溯学习评分。见 [docs/priority.md](docs/priority.md)、[validation/v1.4.json](validation/v1.4.json)。

## V1.5 中文释义与辨析

保守对齐 Tomoshi 中文源义项，保留原始使用说明及数据许可。见 [docs/chinese.md](docs/chinese.md)、[validation/v1.5.json](validation/v1.5.json)。

2026-12-08 完成既有中文的全量格式筛查及 N1–N5 逐项 AI 复核，修订保留原文和精确来源绑定。检查范围、逐条修改及未完成人工审校的说明见 [中文释义复核记录](docs/chinese-source-review-20261208.md)。

## V1.6 词汇检索与学习界面

提供公开分片数据学习网页、本地六层数据 API，以及 GitHub Pages 构建配置。参见 [使用说明与许可边界](docs/v1.6-web.md)。

## V1.7 智能复习与数据更新

浏览器 IndexedDB 学习历史、FSRS-6 复习、备份合并、保守词条版本迁移、数据库快照对比和考试审核迁移。见 [V1.7 使用及维护说明](docs/v1.7-study.md)。

## V1.8 跨项目共享词汇服务

[词汇数据库](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) · [IT 日报](https://kai987.github.io/japan-it-ai-daily/) · [N1 陪练](https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/)

共享 SDK 固定源码版本，按需读取经校验的公开词库。参见 [SDK](docs/shared-sdk.md)、[联合词汇身份](docs/cross-project-registry.md)、[统一复习](docs/shared-review.md) 与 [联合验收](docs/cross-project-acceptance.md)。

## V1.8.6–V1.8.9 历史词汇关联与核查

独立解析器、正文/原形读音证据、39 组扩展项及 25 条限定语境的歧义候选。参见 [词汇解析与回归口径](docs/lexical-resolution.md)。


## V1.9 日文释义与多语言显示

正式版本、三站部署和核验记录见 [V1.9.0 发布说明](docs/japanese-definitions-release.md)及[机器可读验收报告](validation/v1.9.0-japanese.json)。

引入 Japanese WordNet 2.1 和国立国语研究所《基本動詞ハンドブック》开放数据。来源许可、下载校验和导入边界见 [日文来源说明](docs/japanese-sources.md)；固定 N1 样本的来源覆盖与实际发布覆盖分开记录于 [覆盖率汇总](docs/japanese-coverage.json)。

日文释义以独立、可校验的分片发布。网页默认日文优先，可切换中文和英文；未确认义项对应的来源参考独立展示，原创补充保留 AI 辅助与人工审校状态。表记、读音限制、词条指纹和原复习记录继续沿用。

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.japanese_sources inspect --directory data/raw/japanese
python scripts/catalog.py export data/processed/dictionary.sqlite data/public \
  --examples data/processed/examples.sqlite --tomoshi data/raw/tomoshi.db \
  --japanese-sources data/raw/japanese
python -m scripts.japanese_review queue data/public data/private/japanese-review.json --kind all --limit 200
```

完整发布仍使用 `scripts.production_build` 的核验和 seal；本地服务可通过 `--japanese-catalog <同快照已seal的公开词库目录>` 加载日文资料。操作、审校、SDK 兼容说明见 [日文释义维护说明](docs/japanese-definitions.md)。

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

优先级规则见[维护说明](docs/japanese-definitions.md)，批次和报告见[批次指南](docs/japanese-review-batches.md)，固定评估集及指标口径见[评估说明](docs/japanese-review-evaluation.md)。合成契约测试、公开词例的 AI 辅助判断与人工基准分别统计；通过测试不代表人工确认了词义匹配准确率。真实词库正文、批次和 HTML 报告保留在本地，公开仓库保存工具、合成案例、最小评估元数据及聚合结果。

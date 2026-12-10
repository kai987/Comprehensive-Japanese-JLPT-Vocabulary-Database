# CI 来源解析与日语生成优化 — 2026-12-10

本轮优化生产导出与独立审计共同使用的 XML 来源解析，以及生产侧的日语词条匹配。完整日语层的三对同机、新进程测量全部输出一致；生成耗时中位数 **39.178480 → 37.167101 秒，减少 5.13%**。这是完整 `write_layer()` 组件的实测，不是整条 GitHub Actions 工作流的提速比例。

基线为 [`76498a7`](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/76498a7d9515741d463b815c529adde4a9bdb0fe)，即 PR #78 后的 main。候选实际测量代码由两份机器报告的实现文件 SHA-256 绑定；原始来源和代码在测量前后再次核验。

## 改动与适用范围

1. `scripts/japanese_sources.py` 的 WN-LMF 解析只请求 `Lexicon`、`LexicalEntry`、`Synset` 的 start/end 事件。它们恰好覆盖既有处理分支；完整 XML、子元素内容、语言与词典身份、归档摘要、许可证、实体限制和原有子树清理继续执行。lxml 的 [iterparse 官方说明](https://lxml.de/apidoc/lxml.etree.html#lxml.etree.iterparse)明确区分事件筛选与 XML 解析。
2. `scripts/japanese_layer.py` 为每个词条创建一个短生命周期上下文。在同一词条的多个来源匹配及编辑记录处理中，复用义项英文集合、目标指纹与已经构造的限制范围；一个匹配来源的 POS 集合只构造一次。英文与指纹字典按需创建，以 sense 对象身份区分记录，沿用原有词性继承及指纹函数。来源记录保持原样。
3. 义项限制仍在匹配过程中对全部 sense 提前检查，包括无来源命中的词条。每个词条和每次调用重新建立上下文。新增测试检查重复来源、继承 POS、限制、跨调用修改、重复 numeric ID、空 sense 与上下文身份。

工作流依赖图和场景集合没有修改。完整 CI 仍实际执行九个场景、八次候选独立审计、同 runner 的历史冷构建对照和连续 `missing → corrupt` 恢复。原有质量、真实浏览器、完整证明汇合及发布资格检查继续作为门禁。

## 完整日语层：三对同机测量

[完整机器报告](../validation/ci-source-parser-matching-20261210/japanese-layer.json)包含每次 wall、CPU、峰值 RSS、全部 258 个文件的字节长度与 SHA-256、manifest extras、数据库与来源身份、全部 production 输入文件摘要。方法是 B→C、C→B、B→C，每个样本新建 Python 进程，使用 `PYTHONHASHSEED=0`、默认 GC；计时包含整个 `write_layer()`，排除模块导入及输出证明计算。前置文件检查预热了操作系统文件缓存。

| Pair | 顺序 | Baseline / s | Candidate / s | 节省 / s |
| --- | --- | ---: | ---: | ---: |
| 1 | B → C | 39.178480 | 36.043700 | 3.134780 |
| 2 | C → B | 39.389885 | 39.212624 | 0.177261 |
| 3 | B → C | 38.425392 | 37.167101 | 1.258291 |

- 三对均更快，配对差值并不相同；没有作统计显著性或 hosted runner 稳定提速声明。
- CPU 时间中位数为 39.117005 → 37.114991 秒。
- Linux 单进程峰值 RSS 中位数为 **673.562 → 667.395 MiB**，减少 6.168 MiB。它是整个进程的高水位，不是瞬时存活对象或 PSS。
- 原始 master 包含 **219,427** 个词条。生成的日语层为 **68,524** 个词条、**261,073** 个说明记录、**62,537** 个候选、**7,122** 个项目补充说明和 **0** 个人工审定记录。
- 六次 manifest extras 与全部 **258** 个文件的文件集、长度和 SHA-256 精确相同。该对照没有修改学习例句、音调或中文数据。

## 来源解析：独立测量与收益边界

[来源解析报告](../validation/ci-source-parser-matching-20261210/source-parser.json)单独测量 tag-only 的完整 `_load()`；全部来源字段、完整 credits 与统计共 **90,958,350 bytes** 的 canonical JSON 始终具有相同 SHA-256：`1d1a9d85d8c0a6f41c2324739d13be3378cf232501b6a44201560be4a6727dbe`。六次均产生 **150,123** 条来源记录和三份 credits。

| Pair | Baseline / s | Candidate / s | 节省 / s |
| --- | ---: | ---: | ---: |
| 1 | 18.475541 | 15.860152 | 2.615389 |
| 2 | 15.405514 | 13.720272 | 1.685242 |
| 3 | 15.836383 | 15.721331 | 0.115052 |

来源加载两组中位数为 15.836383 → 15.721331 秒，减少 0.73%；配对节省中位数为 1.685242 秒。两种统计口径不同，均保留，不能选择最大单对差值作为稳定收益。来源加载已包含在完整日语层计时内，两者的百分比或秒数不能相加。

## 回归与复现

源码测试新增五项，覆盖完整子文本、重复/嵌套词典、后续身份变化、忽略尾部的畸形 XML、后代实体；这些新增测试也在旧解析器上通过。匹配测试新增六项。本机启用真实来源包的完整 Python 3.12 回归 **505 项全部通过，62.837 秒，无跳过**；compileall、Ruff F821/F822/F823、shell 语法与 diff whitespace 检查通过。Hosted CI 的最终结果见本次 PR 的 checks 与验收记录。

原样保存两份测量脚本：[来源解析](../validation/ci-source-parser-matching-20261210/benchmark_source_parser.py)、[完整日语层](../validation/ci-source-parser-matching-20261210/paired_layer_benchmark.py)。它们是本次 Linux/Python 3.12 测量的证据脚本，不加入日常 CI 的重复性能负载。

```bash
python validation/ci-source-parser-matching-20261210/benchmark_source_parser.py --baseline /path/to/baseline --candidate /path/to/candidate --sources /path/to/verified-japanese-sources --output /path/to/new-source-report
python validation/ci-source-parser-matching-20261210/paired_layer_benchmark.py --baseline /path/to/baseline --candidate /path/to/candidate --master /path/to/verified-master.sqlite --sources /path/to/verified-japanese-sources --output /path/to/new-layer-report --pairs 3
VOCAB_JA_SOURCE_DIR=/path/to/verified-japanese-sources python -m unittest discover -s tests -v
```

这两处 production 代码进入现有 producer 指纹，完整公开 catalog 的版本目录及构建身份会相应变化。局部 258 文件字节一致不等于旧、新 manifest 或 inventory 字节一致；最终版本与发布状态由完整 CI 和 Pages 验证。

## Hosted CI 完整验收

[PR #79](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/79) 的 head 为 `565c0598b79722aae8cf724d969d50f0b93d979f`，实际测试 merge 为 `230f1245a503e3686b1162c2ed5862fe8fca8d6b`。通过全部门禁后合并到 `e0d8fa475561352f4d40adbc4244c3a1407e99ae`，合并树与测试树均为 `ab6a3e9c79dd3b98a4dd173d1d662f47fc77378c`。

- [完整构建运行 48538855217](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48538855217)：**12/12 jobs 成功**，完整执行九个构建场景和八次候选独立审计；质量、真实数据浏览器、证据汇合、发布资格门禁均成功。
- [基础设施运行 48538855232](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48538855232)：Python 3.10 与 3.12 各发现 505 项，**503 项通过、2 项条件跳过**。两项是需要 `VOCAB_JA_SOURCE_DIR` 的既有真实来源测试；本机启用来源包时已全部运行通过，完整 CI 另执行真实来源独立审计。
- 下载的 `production-build-comparison` ZIP 为 **16,760,391 bytes**，GitHub artifact ID 为 `16405345270`。重新计算 SHA-256 与 GitHub metadata 中的 `26fe4334905a424309119901e3f483fbc5738100ca73f9d6034879587bac8e06` 一致。
- 复核脚本重新绑定 run、attempt、实际测试 merge、cold stage、checkout 输入与九份完整结果记录，并调用仓库现有的 `verify_pair()` 和 `verify_result()` 核对审计声明及缓存状态。八份候选完整证明相同；八份 Chromium／Node 报告和十三个明确的 `pageErrors` 数组核对通过。
- 与 PR #78 的完整审计清单比较，**3,040 个公开正文文件、558,234,150 bytes 的文件集、大小和 SHA-256 全部相同**。此口径排除根 manifest 和 integrity inventory 自身；包含 manifest 为 3,041 个文件，包含 inventory 为 3,042 个。根 manifest 仅 `version` 从 `f7f875e940c47e04ed7e` 变为 `f48927e913e1f8181703`，数据库内容与日语来源证明相同。

保存的证据：[验收 receipt](../validation/ci-source-parser-matching-20261210/hosted-acceptance.json)、[GitHub artifact metadata](../validation/ci-source-parser-matching-20261210/hosted-artifact.json)、[复核脚本](../validation/ci-source-parser-matching-20261210/verify_hosted_report.py)、[逐 job/step 的耗时与等待分解](../validation/ci-source-parser-matching-20261210/hosted-timing.json)。复核脚本检查下载报告和独立审计清单；没有再次下载全部 catalog 正文或大型缓存状态包，也没有重跑来源审计或浏览器。四项质量检查的成功由对应 GitHub job 记录确认，receipt 的范围说明保留了这些边界。

### 实际总耗时与局部收益分别记录

| 口径 | PR #78 | PR #79 | 差值 |
| --- | ---: | ---: | ---: |
| 触发至最后 job 结束 | 19 分 30 秒 | **21 分 34 秒** | +124 秒 |
| 关键依赖路径上的 job 执行 | 951 秒 | 1,047 秒 | +96 秒 |
| 依赖就绪至调度开始的等待 | 219 秒 | 247 秒 | +28 秒 |

关键路径均为 `route → db-seed → json-seed → json-recovery → assemble → full-source`。本次 JSON seed 在依赖就绪后等待 234 秒；恢复 job 执行 460 秒。等待由公开时间戳计算，包含调度开销，不能直接等同于 GitHub 内部 runner 队列测量；job 执行包括安装和产物传输。

**这次 hosted 运行没有体现整条 CI 提速。** 增加的 124 秒中，96 秒来自关键路径 job 执行，28 秒来自等待，不能把差额全部归因于排队。每版只观测一次、runner 条件不同，这些总时长不足以建立代码改动的因果结论。5.13% 的收益仅由前述同机、交替顺序、输出完全一致的日语层测量支持。

当前关键路径上耗时最大的 job 仍是连续 JSON 恢复，执行 460 秒。其中 missing/corrupt 的独立日语审计各约 59.7 秒；两次审计中的来源加载各约 17.3 秒、core reconstruction 各约 16.7 秒、结构验证各约 11.5 秒。这些是已经包含在审计和 job 总耗时中的分阶段观察值，不可再累加到总时长。后续应优先测量这些步骤内部的重复工作，继续保持九个构建场景与独立审计的覆盖范围。

## 合并后发布与线上核对

[Pages 运行 48542684299](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48542684299) 对精确合并 SHA `e0d8fa475561352f4d40adbc4244c3a1407e99ae` 成功，2026-12-10 **21:14:29 日本时间**完成，总耗时 4 分 48 秒。目录准备 16 秒、前端准备 20 秒；目录日志确认复用完整验收运行 `48538855217`、attempt 1、artifact `16405340246`，版本为 `f48927e913e1f8181703`。后续主要等待 GitHub Pages 文件同步。[main 基础设施运行 48542684303](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48542684303) 也成功，耗时 78 秒，两个 Python 版本各 503 项通过、2 项既有条件跳过。

[线上首页](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)与[线上 manifest](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/data/manifest.json)均返回 HTTP 200。manifest 为 **2,416 bytes**，SHA-256 为 `fd3f497db158713593b5830dbe8f02d5918a8f20332c9e15a47c42481ecdc19c`，与完整验收清单的文件证明精确一致。全部实际发布字段与验收结果一致；报告对象额外的 `bytes` 是 `catalog_export.export()` 写出 manifest 后返回的总文件字节数统计，并非线上 manifest 字段，已按源码区分且核对总和。

线上仍有 219,427 个主词条、68,524 个日语说明词条、261,073 条日语说明、7,122 条学习补充说明和 7,152 个音调词条。证据保存在[发布记录](../validation/ci-source-parser-matching-20261210/hosted-deployment.json)与[线上 HTTP/manifest 复核记录](../validation/ci-source-parser-matching-20261210/live-site.json)。本段与 hosted 验收证据通过单独的文档提交归档，不改变生产代码或触发重复的完整数据构建。

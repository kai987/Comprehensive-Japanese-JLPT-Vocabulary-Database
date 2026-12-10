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

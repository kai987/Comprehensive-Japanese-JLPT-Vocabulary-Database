# V1.5 中文释义与辨析侧库

本地构建：

```sh
python scripts/chinese.py build data/processed/dictionary.sqlite data/raw/tomoshi.sqlite data/processed/exams.sqlite data/processed/chinese.sqlite
python scripts/chinese.py lookup data/processed/chinese.sqlite 1215660
```

使用 Tomoshi 原库 entries、zh_defs、zh_variant_note、word_relations_analysis、verb_pairs_note、cn_contrast；逐表记录原始许可、来源和署名。第三方数据保留本地。本版不把整个私有研究库或源数据上传 GitHub。

词条 ID 必须同时有表记读音支持。按英文释义及类型、有效词性、领域和 misc 标记对齐主库义项，不沿用源义项序号。Tomoshi 缺少完整的义项限制，主库含 stagk/stagr 的候选不自动关联。多候选、未匹配及冲突保留原始记录。只有 aligned_candidate 在常规查询中显示；不是人工审校结果。原始中文例句译文保留在源 JSON，不以序号与日英例句强行关联。

notes 保存已有异写、近义/语体、中日辨析和自他动词搭配资料；entry-level 说明不视为具体义项结论。中日辨析子项要求明确的 ID、表记与读音匹配才建立关联；未链接的原始资料保留。全部初始 review_status=source_unreviewed。主词典和考试侧库必须使用同一快照。

本次实际导入 251,699 个源义项、60,846 条辅助资料，样本中 572/579 至少有一个带中文释义的候选，558/579 有唯一词条且有可对齐释义。详细限制和统计见 validation/v1.5.json。

## 既有译文的精确来源绑定修订

2026-12-08 对全部源中文做格式筛查，并逐项复核全部带 N1–N5 社区标签的中文义项。范围、原译/新译、词义依据、保留的边界用法与统计见 [本轮复核记录](chinese-source-review-20261208.md) 和 [机器可读报告](../validation/chinese-source-review-20261208.json)。这属于 AI 辅助复核，未标记为人工审校。

`scripts/chinese-corrections.json` 保存已有 Tomoshi 译文的修订，区别于为缺失中文新增内容的 `chinese-supplements.json`。每项包含 `id`、从 0 开始的 `sourceSense`、完整来源的 `sourceHash`、新 `glosses`、`reason`、`method: ai_assisted` 和 `reviewStatus: unreviewed`。来源哈希包括原词条表记/读音、原义项与原中文记录；不要把该源义项序号当作主库义项编号。

导入时只有词条身份已核实且完整来源哈希一致才应用修订，原 `source_json` 保留。`correction_audit` 逐条记录生效、来源变化、身份未解决或来源缺失；来源改变后不会将旧修订套到新义项。生效译文及参考译文显示 `ai_revised_unreviewed`，前端说明“AI复核修订，未人工审校”。登记变化同时进入中文数据库层和公开目录的缓存身份。

复现格式筛查：

```sh
python -m scripts.chinese_audit data/raw/tomoshi.sqlite /tmp/chinese-source-screening.json
```

完整生产验收独立验证每条登记、原文保留与发布位置；仅在比较副本中还原已验证的修订，再检查其余数据库和公开文件相等。完整真实证据仍用于冷缓存、热缓存、部分缓存的重复构建一致性检查。

## 分级候选匹配

2026-12-08 优化了未对齐中文的候选匹配。严格对齐的数据库记录不变；新增有证据的义项候选，并在页面按范围显示“待审校”。算法包含双向竞争、限定表记与读音组合核验、用法说明消歧，以及义项拆分／合并阻断。规则、真实反例、覆盖变化与独立验收方式见 [中文义项匹配优化记录](chinese-matching-20261208.md)，汇总数据见 [机器可读验证记录](../validation/chinese-matching-20261208.json)。

同日的 [v3 继续优化](chinese-matching-v3-20261208.md) 在保留全部 1,841 个旧候选的基础上新增 28 条：16 条完整英文相等的附加标记调整，以及 12 条携带完整原文对应证据的拼写形式候选。所有新增仍待审校。全量差异与规则证据见 [v3 机器可读验证记录](../validation/chinese-matching-v3-20261208.json)。

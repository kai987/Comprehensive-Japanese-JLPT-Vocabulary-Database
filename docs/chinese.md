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

## 既有中文释义质量检查

2026-12-08 对公开快照完成全量结构、文字及冻结源对应检查，并对分级样本及风险候选作语义复核。当前独立修订层含 208 条修订：34 条语义或精度修订、3 条乱码修复、171 条纯重复片段清理。原译文保留，详情页和复习卡片显示源绑定的修订；全部仍标为 AI 辅助、待审校。覆盖范围、限制、逐条理由与待核队列见 [中文质量检查 001](chinese-quality-audit-001.md)。

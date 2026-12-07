# 开发路线与验收

| 版本 | 任务 | 验收 |
| --- | --- | --- |
| V1.0 | JMdict NG 全量导入、统一词条 ID | 固定快照 219410 条；SQLite 完整性、外键、578/579 候选覆盖率；本地测试 |
| V1.1 | JMdict_e_NG_examp 例句 | 按 ent_seq、限制及语义对齐；对账例句、来源、重复和未对齐记录；复现既有例句覆盖基线 |
| V1.2 | BCCWJ 词频 | LUW 与 SUW 分表；记录表记、读音、POS、排名、频次和 pmw；分母和歧义明确 |
| V1.3 | 考试词汇与事件 | 固定 579 词测试不变；另建持续扩充的考点表；证据、复核、缺失题目与来源分开 |
| V1.4 | 多来源等级、学习优先级 | Tomoshi、JEV、Shikken 等标签与官方考试证据分离；留出考试样本验证排序 |
| V1.5 | 中文释义及辨析 | 保留来源与人工审核，区分原始译文和自编内容 |
| V1.6 | 查询 API / React + TS 学习前端 | 移动端、按需加载、许可审查后导出 |
| V1.7 | 学习进度与更新 | 个人记录隔离；快照变更、删除和合并迁移、回归测试；FSRS |

不将全量词典标记为 N1；S/A/B 由已核实考试证据决定，C/D 为等级与频率候选，分数不是预测出题概率。未完成的数据源、未知覆盖率和歧义不可当作零值或确定命中。后续版本独立开发、验收、提交；不自动 release/deploy。

## V1.8 cross-project integration

- V1.8.0: public read-only SDK and snapshot contract.
- V1.8.1: IT Daily optional lookup and audit.
- V1.8.2: N1 contextual lookup and dictionary discovery.
- V1.8.3: stable cross-project reference audit, retain original IDs.
- V1.8.4: explicit central review handoff; no automatic history merge.
- V1.8.5: joint validation of the three projects and online release.

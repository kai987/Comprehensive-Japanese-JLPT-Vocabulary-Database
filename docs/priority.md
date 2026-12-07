# V1.4 学习等级与优先级（私有侧库）

本地解压 Tomoshi 的 .zst 得到 SQLite，按 data/raw 中实际文件名替换下列参数：

```sh
python scripts/priority.py build data/processed/dictionary.sqlite data/processed/exams.sqlite data/processed/frequencies.sqlite data/raw/tomoshi.sqlite data/raw/goi.zip data/raw/shikken-jlpt-n1-en.csv data/processed/priorities.sqlite
python scripts/priority.py lookup data/processed/priorities.sqlite exam N1W0001
```

sources、level_records、level_candidates 保留第三方独立等级、候选映射、原始来源及许可。Tomoshi ID 必须同时存在匹配表记读音；JEV/Shikken 只对唯一候选关联；多候选不强选。不是 JLPT 官方分级。Tomoshi vocab_jlpt 的许可与归属取自原库 table_licenses；JEV 研究教育使用、请勿二次分发；Shikken 原 CSV 标注 CC BY-SA 4.0。整个含考试、JEV 和 BCCWJ 的衍生库不得公开发布。

priorities 分 exam（固定词汇 ID）与 dictionary（JMdict ID）；考试证据仅在单一候选时关联主词条，保留未命中及歧义词自身的评分。仅人工 verified 记录可进入 S/A/B。S 至少两次直接验证；A 一次；B 验证选项；P 未独立验证的考试重点；C 高级标签且词频代理每百万词至少 1；D 其余。P 是本版新增，防止证据夸大。当前原表未独立逐题验证，不能宣称 S/A/B 有实际样本。

评分：直接频次40、时间衰减20、选项15、词频15、等级10。证据权重 verified 1.0，reported_checked 0.8，catalog_inferred 0.4，inherited_unverified 0.25，unknown 0；被拒绝不计，需复核上限 0.25。直接次数与选项同题去重。时间衰减周期参数36个月，等级按最强来源取值，词频优先 LUW，缺失才使用 SUW，采用严格表记读音候选最大 pmw 作为代理，不相加、不当成已验证义项频率。缺失显式为 null。

留出诊断：2024-12 及以前的事件用于计算，2025-07 至 2026-07 的唯一候选直接事件用于测试；候选池只纳入等级映射或训练期事件。使用现代词表及非独立核实考点，不是真正前瞻实验，不估计未来出题概率。人工审核时间也未做历史回溯。本版参数为启发式初始值，不依据留出测试进行调参。

本次实际构建 28,728 条等级记录、17,826 个词典优先级、579 个考试词汇优先级，见 validation/v1.4.json。输入文件与输出快照必须保持一致；修改人工审核后需重新计算优先级。固定样本不变。

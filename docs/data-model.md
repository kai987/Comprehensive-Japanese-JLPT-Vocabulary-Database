# V1.0 数据字典

SQLite schema 实现在 scripts/vocab.py 的 SCHEMA 与 INDEXES。

| 表 | 粒度与用途 |
| --- | --- |
| metadata | 每个构建的快照、XML 版本、源文件 SHA-256、schema 版本 |
| entity_codes | DTD 实体代码与释义 |
| entries | ent_seq 主键；保留完整词条 XML（序列化，非字节级原文件） |
| forms | ent_seq + ordinal；原始表记 |
| readings | ent_seq + ordinal；原始读音、no_kanji |
| senses | ent_seq + sense_no；快照内义项身份 |
| glosses | ent_seq + sense_no + ordinal；语言、类型、释义 |
| annotations | ent_seq + scope + ordinal；多值标签、值及属性 JSON；含 ke_inf、ke_pri、re_restr、re_inf、re_pri、stagk、stagr、pos、field、misc、dial、lsource、info 等 |
| xrefs | ent_seq + sense_no + ordinal；类型、目标词典、目标序列、义项、表记、读音及标签 |
| search_pairs | ent_seq + form + reading；索引归一化表记与读音 |

注释 ordinal 是所属表记、读音或义项序号，不是独立注释 ID。实体代码保留为 &code;，不丢失源语义；可通过 entity_codes 解析。xref 目标可能来自外部词典或缺失，因此目标不设强制 FK。所有跨源匹配必须记录候选、证据与快照；仅词条身份相同也不能直接推断不同源的义项序号一致。

检索只生成候选，不筛选 POS 或 sense restrictions。消费者须使用原始注释中的 stagk/stagr，处理词性继承并复核义项。下一版需新增独立 examples/sense_examples 表、跨语言 sense 对齐策略及明确的未解析状态。

本地研究库与公开发布库隔离；默认拒绝任何未通过许可审核的数据导出。

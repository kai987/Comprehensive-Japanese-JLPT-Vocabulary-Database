# V1.3 历年 JLPT 考试证据侧库

本地研究使用用户已有固定 v1 CSV 和 Excel 工作簿；不公开试题、选项记录、考试衍生词表、审阅记录或私有数据库。

```sh
python scripts/exams.py build data/processed/dictionary.sqlite data/private/sample.csv data/private/sample.xlsx data/processed/exams.sqlite --expect-v1
python scripts/exams.py lookup data/processed/exams.sqlite N1W0001
```

人工核对具体事件后，使用 review 子命令录入：database、event_id、word_id、status（verified/rejected/needs_review）、evidence_url、note。verified 是人工提交的结论，不代表程序自动核实。必须先查看对应事件，实际检查有权使用的证据。重建或换快照前保留旧侧库；当前 --replace 不迁移人工复核。V1.7 增加显式迁移及冲突检测。

## 结构及证据

- words 保留固定 ID、原形/读音/词性、A/B/C 标记、原 CSV 字段。candidates 记录主库候选 ent_seq（允许 0 或多条），metadata 记录主库源哈希和两个样本源哈希。
- sessions 保留各场目标题数、直接记录、缺失数、选项数量和原表字段。
- events 保留题型等原始字段、年月、题号、选项位置（直接考点为 0）、角色、来源层、证据及来源 URL；题位唯一，直接与正确选项分别储存，不把后者重复加计为直接频次。
- catalog_inferred：目录顺序推算，未逐题确认；reported_checked：原表报告逐题核对；inherited_unverified：继承旧表，未全部复核；unknown：不认识的证据状态。event_reviews 独立记录人工核对状态。
- 本地验证逐词次数、场次计数、题位、缺失题号、样本集合与嵌套关系。原固定样本不变；下一批样本需要独立版本和新的验收基线。
- 32 场、800 个目标位置，已有 589 个直接记录、84 个选项位置、缺 211 个直接题位。原表报告核对的直接记录仅 16 条，本轮未重新逐题独立核实。证据状态不能因词典匹配而提升；后续评分必须考虑此差异。

详见 validation/v1.3.json。

# V1.1 — JMdict NG 例句侧库

本地构建（同一天的 NG 主库和例句快照）：

```sh
python scripts/examples.py build data/processed/dictionary.sqlite data/raw/JMdict_e_NG_examp.gz data/processed/examples.sqlite
python scripts/examples.py coverage data/processed/dictionary.sqlite data/processed/examples.sqlite data/private/sample.csv
python -m unittest discover -s tests -v
```

数据库分离：metadata 记录源 SHA-256 与主库源 SHA-256；examples 按 (source_type, source_id, Japanese, English) 去重；sense_examples 保留每条原始关联、源义项序号、目标义项候选、限制、ex_text 与原 XML。唯一英文释义（含类型）、继承词性和表记/读音限制组合匹配时才关联主库义项。拒绝跨快照、未知/重复词条、词条集合不完整；重复签名保留 ambiguous，不按义项序号猜测。--replace 原子替换侧库，不修改主库。当前按词条候选与源义项限制统计例句覆盖，并不保证与试题的语境一致。20 条歧义关联仍待审核，不计入确定的义项匹配。

原始 32,568 条关联与 26,490 条去重句对分别计数。详见 validation/v1.1.json。只提交代码、合成测试、文档及汇总指标；不公开原始例句、试题或数据库。例句来源和许可独立审查。V1.2 继续实现 BCCWJ SUW/LUW 分离导入。

## 公开学习页面的义项级覆盖统计

源例句侧库的历史统计不能代替当前页面的覆盖率。公开 manifest 的 `exampleCount`
统计的是**有原始例句的词条数**；一个词条有例句，不表示它的每个义项都有例句。

对完成 seal 的公开目录运行：

```sh
python -m scripts.example_coverage data/public --output validation/sense-example-coverage.json
```

工具先验证公开 inventory、日文来源层及学习层绑定，再按 `(entry.id, sense.id)`
对例句覆盖去重。报告分别保留结构义项、当前语言中可读义项、隐藏义项、原始
例句、精确绑定的日文例句、日中双语学习例句，以及全库和社区 N1–N5 标签范围。
等级标签属于词条，不能据此认定该词的所有义项都是相应等级的考试考点。

日文来源的 `reference` / `candidate` 例句没有确认到具体 JMdict 义项，不计入
已覆盖义项。已有可用例句和当前语言真正显示的例句也分别计数：日文优先模式
显示原始及绑定日文例句；中文模式显示原始例句及双语学习例句；英文模式显示原始词库例句。三种模式均额外显示已绑定的惯用表达日中例句。可用 `--language ja|zh|en` 指定显示口径。

需要下一批起草上下文时，显式输出到本地私有目录：

```sh
python -m scripts.example_coverage data/public \
  --output validation/sense-example-coverage.json \
  --queue data/private/missing-n1-examples.json --level N1 --limit 200 \
  --prefer-level N1 --priority-file scripts/japanese-review-priorities.json
```

`--level`、`--limit` 和优先词选项只筛选队列，不改变汇总报告的分母。默认不输出
队列；显式队列保留目标指纹、允许表记／读音、继承词性和中文上下文，仅允许
写入仓库外或被忽略的 `data/private/`。起草时仍须判断实际语义、语体及搭配，
结构验证不会把 AI 草稿变成人工审校资料。

历史产物可显式传入 `--frozen-lock ci/frozen-source-pair.json`，使用现有冻结快照
规则核对身份，同时保留完整校验和验证。正式生产构建等价工作流自动保存聚合
报告 `sense-example-coverage.json`，不会自动上传带词典正文的缺例句队列。

## 2026-12-09 的 N1 全量缺口处理

在第二批之后重新统计的 2,337 个缺口中，本轮补入 2,334 组原创日中例句。
目前 N1 为 5,387 / 5,390 个可读义项有例句，尚余 3 个来源疑点。
疑点保留在分母中；其他等级的覆盖计数未改变。
内容边界与逐项原因见[N1 补充记录](sense-example-n1-20261209.md)。

## 惯用表达的日中对照例句

[审阅指南与重建方法](../review/expressions/README.md)涵盖「惯用表达」筛选下的
15,137 个可见义项，含未分级词条。已有例句的 3,118 个义项沿用原文，其余
12,019 个义项各有一条待审日文例句和对应的简体中文整句译文。[独立审阅页](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/expression-review.html)保留意见导入和导出。[V3.0.2](v3.0.2.md) 起，主词典在对应义项下展示这些补充例句，保留待核对提示。覆盖统计单独记录 expressionExampleSenses 与 expressionExamplePairs。原例句计数、语境排名和学习记录不变。

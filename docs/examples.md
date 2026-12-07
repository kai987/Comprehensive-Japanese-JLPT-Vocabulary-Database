# V1.1 — JMdict NG 例句侧库

本地构建（同一天的 NG 主库和例句快照）：

```sh
python scripts/examples.py build data/processed/dictionary.sqlite data/raw/JMdict_e_NG_examp.gz data/processed/examples.sqlite
python scripts/examples.py coverage data/processed/dictionary.sqlite data/processed/examples.sqlite data/private/sample.csv
python -m unittest discover -s tests -v
```

数据库分离：metadata 记录源 SHA-256 与主库源 SHA-256；examples 按 (source_type, source_id, Japanese, English) 去重；sense_examples 保留每条原始关联、源义项序号、目标义项候选、限制、ex_text 与原 XML。唯一英文释义（含类型）、继承词性和表记/读音限制组合匹配时才关联主库义项。拒绝跨快照、未知/重复词条、词条集合不完整；重复签名保留 ambiguous，不按义项序号猜测。--replace 原子替换侧库，不修改主库。当前按词条候选与源义项限制统计例句覆盖，并不保证与试题的语境一致。20 条歧义关联仍待审核，不计入确定的义项匹配。

原始 32,568 条关联与 26,490 条去重句对分别计数。详见 validation/v1.1.json。只提交代码、合成测试、文档及汇总指标；不公开原始例句、试题或数据库。例句来源和许可独立审查。V1.2 继续实现 BCCWJ SUW/LUW 分离导入。

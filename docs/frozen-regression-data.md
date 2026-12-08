# 固定回归输入（2026-12-07）

此归档用于重跑既有完整构建、浏览器及 SDK 回归。文件身份由仓库中的
`ci/frozen-artifacts.json`、`ci/frozen-source-pair.json` 和
`ci/frozen-browser-catalog.json` 固定；下载后仍验证完整 SHA-256、大小、
来源日期、词库结构和完整性清单。它不替代生产词典更新。

## 归档内容及来源

- `JMdict_NG.gz`、`JMdict_e_NG_examp.gz`：EDRDG 于 2026-12-07 发布的原始
  NG 1.10 文件。原 XML 中的来源、版权、许可及致谢信息完整保留。
- `catalog-834854b66761feeff3bc.zip`：本仓库 Actions run `47893604585` 的
  原始公开词库 artifact `16092349372`，内部为已封存的 `catalog.tar.zst`。
  它只包含公开允许的词典、例句、Tomoshi 中文及社区等级派生 JSON，
  保留原 manifest 的来源、修改声明、许可与署名。
- `sdk-historical-evidence.zip`：既有公开项目历史词汇集成验收 artifact
  `16055368085` 的原始字节，用于固定 4,125 次词汇出现记录的历史对照。
  不包含个人复习数据库或私有考试文件。

JMdict 的日英部分由 Jim Breen 与 EDRDG 持有版权，按 CC BY-SA 4.0 提供；
使用和再分发须遵守 [EDRDG 词典许可声明](https://www.edrdg.org/edrdg/licence.html)。
其他语言译文、例句及 Tomoshi 内容分别保留原文件和词库 manifest 中的
版权、来源和许可声明。此归档没有改变上游许可，也不表示上游背书。

## 获取与维护

固定归档位于本仓库 release `regression-fixtures-2026-12-07-v1`。
`ci/frozen_artifacts.py` 优先验证本地缓存或下载 release；Actions artifact
只作为完全相同 SHA 的首次归档回退，不会自动改用较新的数据。

历史回归使用显式 `--frozen-lock`；线上 Pages 仍检查来源新鲜度。
历史输入过期或缓存清理不会改变基准内容。更换基准需要提交新 lock、
保留可复算的对照结果，并使用新归档身份。

归档工作流只在 main 运行，发布缺少的资产后重新下载验证；已有同名
资产不覆盖。若固定字节已无法取得，工作流会失败并保留现有归档。

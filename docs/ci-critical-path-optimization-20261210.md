# CI 关键路径优化验收 — 2026-12-10

**PR [#73](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/73) 已合并，完整 CI 验收通过。成功的第二次运行耗时 20 分 21 秒，上一轮为 25 分 35 秒，单次观察减少 5 分 14 秒（20.46%）。** 九个完整构建场景、八份候选完整审计证明和所有质量门禁均保留。测试提交与合并提交的 tree 完全一致。证据见 [本轮完整运行](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48493720816/attempts/2)及[独立离线验收](../validation/ci-critical-path-optimization-20261210.json)。

首次运行在真实构建开始前遇到上游 Japanese sources HTTP 502，正确失败；代码未改动即重跑完整依赖图。从首次创建到最后成功共 **24 分 34 秒**。20:21 是成功重跑的耗时，24:34 同时包含首次失败与重跑前间隔。以下具体时刻均使用日本时间 JST（UTC+9）。

## 实际改动

1. **质量检查独立运行。** 四项原有质量检查在冷构建候选验证成功后进入单独的必需 job，与后续缓存检查并行；最终门禁仍要求全部成功。
2. **DB seed 与冷构建对照并行。** baseline、candidate 仍在同一 runner 依次执行，保留对照条件。DB seed 使用另一个 runner，生成的结果先标为 pending；通过完整候选证明、输入、运行时和 SHA 的一致性合并后，才释放缓存分支。
3. **JSON seed 后拆分 warm 与连续恢复。** 全目录密封快照绑定执行身份、reference、code、每个文件的 bytes/SHA；消费分支获得可写的独立 inode 副本。warm 与 `missing → corrupt` 并行，缺文件恢复后的状态继续接受损坏注入，保留原有连续恢复覆盖。

## 时间结果与代价

| 口径 | 上一轮 | 本轮 | 解释 |
|---|---:|---:|---|
| 成功完整运行 elapsed | 25:35（1,535 秒） | **20:21（1,221 秒）** | 单次观察减少 314 秒 |
| 本次首次创建至最终成功 | — | **24:34（1,474 秒）** | 包含首次 502 失败和重跑前间隔 |
| 累计 job wall | 1,999 秒 | **2,145 秒** | 增加 146 秒，约 7.30% |
| 九次 subprocess 累计 | 1,649.093 秒 | **1,597.672 秒** | 跨 job 工作量累计 |
| 本轮审计 wall 累计 | — | **697.453 秒** | 并行成员由实际 group wall 替代，无重复相加 |

本轮第二次运行从 **16:17:06 到 16:37:27**。实际限制完成时间的链为 route → cold → seed → JSON seed → JSON recovery → assemble → full-source；这些 job 的窗口合计 **1,092 秒**，窗口之间等待 **129 秒**。累计 job/subprocess wall 与端到端 elapsed 分开记录，账单成本未在本轮测量。详见[任务时间与硬件记录](../validation/ci-critical-path-optimization-20261210.json)。

这不是同硬件重复实验：本轮 cold / JSON warm / recovery 使用 EPYC 7763，DB seed 使用 EPYC 9V74，DB cache 使用 Xeon 6975P-C，JSON seed 使用 EPYC 9V45，均可见 4 vCPU；上一轮 JSON job 使用 Xeon Platinum 8573C，DB job 使用 EPYC 9V45。runner、网络、队列和缓存条件均会影响耗时。**20.46% 只描述这两次观察，不能保证每次重现，也不能据跨 job 的 warm/seed 时间推导缓存提速。**

## 九场景、完整证明与恢复语义

| 实际场景 | subprocess 秒数 | DB 缓存 | JSON 缓存 |
|---|---:|---|---|
| baseline | 91.878 | 全部未命中 | 未使用 |
| candidate | 255.780 | 全部未命中 | 未使用 |
| db-seed | 197.908 | 全部未命中 | 未使用 |
| db-warm | 150.281 | 全部命中 | 未使用 |
| db-partial | 155.675 | 仅 examples 未命中 | 未使用 |
| json-seed | 129.122 | 全部命中 | 未命中 |
| json-warm | 204.117 | 全部命中 | 命中 |
| json-missing | 206.455 | 全部命中 | 未命中 |
| json-corrupt | 206.456 | 全部命中 | 未命中 |

八份候选完整 canonical proof 均精确为 `dfca6e8ae40fb0e2c98f6d50a9981c08d0db94e54e89a7c6042242df91f35882`；基线保持 `e8d16def9ffbbf36a1ddaf67341d6a702330b022199a10825e327125a7232a77`。逐项保留真实证据，无 runtime/version 归一化放宽。独立验收核对了八个 stage 原始 SHA、16 份所需小产物 ZIP、六份内部回执、27 次 catalog 检查，以及十二个成功 job 的实际依赖关系。**241,423 是离线证据断言次数，包含大量逐文件检查；它不是单元测试数量。**

同一 recovery job 的日志顺序为：16:29:43 缺文件拒绝 → 16:33:00 missing 完整恢复 → 16:33:10 checksum 拒绝 → 16:36:27 corrupt 完整恢复。DB partial 只有 examples 缺失；JSON warm 是唯一 JSON 命中。完整证据见[actual-dag-acceptance-attempt2.json](../validation/ci-critical-path-optimization-20261210.json)。

## 测试、质量与真实数据

| 验证 | 结果 |
|---|---|
| Python 3.10 基础 CI | 452 项：450 通过、2 条件跳过；测试执行 62.088 秒 |
| Python 3.12 基础 CI | 452 项：450 通过、2 条件跳过；测试执行 44.232 秒 |
| 四项迁出的质量检查 | 全部成功；报告内容与上一轮逐 JSON 精确相同 |
| 浏览器与学习回归 | 7 项 Chromium、1 项 Node 检查成功；8 份报告匹配本轮日志；13 处 pageErrors 数组为空，39 个 PNG 有效 |
| 最终聚合产物 | 67 文件完整；其中 55 个质量/浏览器文件与来源产物逐字节相同 |
| 最终 helper 的真实缓存兼容 | 2,649 文件、400,957,089 bytes；独立复制后用原生产恢复代码恢复并重验 2,648 payload；源缓存不变 |

两项单测跳过都要求显式设置 `VOCAB_JA_SOURCE_DIR` 才运行真实日语包验收；正式完整词库 workflow 中的日语完整审计仍实际执行。Python 基础 CI 见[运行 48493720660](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48493720660)及 [3.10 原始日志](../validation/ci-critical-path-optimization-20261210.json)、[3.12 原始日志](../validation/ci-critical-path-optimization-20261210.json)。质量/浏览器见[quality-browser-48493720816-attempt2-final-summary.json](../validation/ci-critical-path-optimization-20261210.json)。

真实 helper 验证使用最终 SHA `c12f64435e17b3cb621fca0f3f629ece3349ae220d352d2dc99c9223bbd75e0e`；它由先前已验收的实际 catalog 建立约 401 MB 缓存，未新增完整生产构建。此实验与本轮 hosted snapshot 分开：本机没有重新下载本轮大 JSON/DB state 实体，而是将本轮 descriptor 的全部 2,648 个 payload 路径、bytes/SHA 与旧可信完整 proof 对齐；正式消费者执行全量校验。详见[real-snapshot-acceptance.json](../validation/ci-critical-path-optimization-20261210.json)。

**随后重新下载的真实 PR catalog 已逐字节核对全部 3,042 文件、558,654,128 bytes，与旧实际发布完全一致。** 该口径包含 `catalog-integrity.json`；公开 inventory 自身覆盖 3,041 文件、558,236,566 bytes。版本仍为 `f7f875e940c47e04ed7e`，词条数 219,427；manifest 与完整 inventory 原始字节及 SHA 均未改变。此后续检查补齐了早先独立 DAG 验收未下载 catalog 正文的范围，详见[pr73-promoted-catalog-byte-verification.json](../validation/ci-critical-path-optimization-20261210.json)。

## 合并与 Pages

- PR head：`779736d0f1ff4db56d4b377cfec7b665dd6f4dcf`。
- 实际测试 merge：`27c36675e41747b6176c60ac5955c28a330ee7df`。
- 已合并 main：[`a842d20430a82c2ee268f8755c361b5f23211806`](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/a842d20430a82c2ee268f8755c361b5f23211806)。
- 测试与合并 tree：`d077c75fd21eea359b081fc42b8c12515826f625`。

[Pages 运行 48498325425](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48498325425) 实际成功，16:45:03–16:46:14，共 **71 秒**；合并后基础 CI 也成功，用时 **61 秒**。重新下载的 Pages catalog 全部 3,042 文件与旧实际发布逐字节相同。线上验证覆盖 **全部 14 个 UI 文件和 6 个 catalog 资源**，均与本次实际 Pages artifact 完全一致；其他线上 catalog 正文没有逐个重新下载。六个资源覆盖 manifest、inventory、核心 shard、日语 shard、学习例句和音调来源。详见[pages-pr73-published-file-verification.json](../validation/ci-critical-path-optimization-20261210.json)及[pages-pr73-catalog-transport.json](../validation/ci-critical-path-optimization-20261210.json)。

## UI 改动的快速路径

只增加两行 UI 注释的 [PR #74](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/74) 已验收并关闭，未合并。
[实际运行 48498400642](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48498400642) 为 **2 分 19 秒**（16:45:32–16:47:51），包含等待；scope=ui、full=false。
route、browser、full-source 三项成功，其余八个重任务 job ID 按预期跳过，JSON matrix 未展开。
七项 Chromium 与一项 Node 检查实际执行，13 处 pageErrors 为空，39 张 PNG 完整有效；最终聚合的 48 个浏览器文件逐字节保留。
完整产物列表无 full-source 发布资格目录，资格准备和上传步骤均跳过。

此探针实际复用旧 Pages run 48483280436 / attempt 1 / artifact 16371740582 的合格完整目录；版本和摘要与本轮目录相同。
这与主分支发布确实复用本轮 full-source 产物是两条不同证据链。
对应 Web CI 用时 83 秒，121/121 测试及 TypeScript、构建和导航/学习冒烟检查通过；Catalog performance 用时 81 秒，通过且 equivalent=true；SDK 专项在该 UI head 未触发。
此探针验证成功复用分支；复用失败转完整构建的路径没有在这次探针中实际触发。独立探针验收未重新下载 catalog-input 大压缩包，正式 browser job 自身完成了目录恢复和完整校验。

Pages 前端本次也实际运行 121 项测试，全部通过。主分支 Python 3.10/3.12 再次各执行 452 项（450 通过、2 项既有条件跳过）。

## 文档路径验收

[文档 PR #75](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/75) 的首个真实运行 [48499840051](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48499840051) 已成功：16:55:19–16:55:37，**18 秒**，包含 4 秒等待。
改动恰为本报告、机器可读记录和路由说明三个文件；scope=none、full=false。
route 与 full-source 最终门禁成功，另外九个 job ID 按预期跳过，未下载词库、运行浏览器或执行完整构建；产物只有改动分类记录，无发布资格目录。

本节记录上述首次文档运行，避免把后续回填提交冒称为同一个已测 head。回填后的最终提交也必须通过自己的 CI 才能合并；最终提交的确切结果保留在 PR #75 的检查记录中，不递归改写本报告。

机器可读结果见[完整验收记录](../validation/ci-critical-path-optimization-20261210.json)。该记录保留主要结果、运行链接、来源身份和原始证据文件的字节数/SHA；原始日志及产物仍按 GitHub Actions 保留期限提供。

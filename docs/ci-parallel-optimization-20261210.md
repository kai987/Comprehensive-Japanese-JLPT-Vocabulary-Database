# CI 并行、改动分流与发布复用：正式验收

**代码 PR #70 已合并，完整 CI、实际 UI 分流探针、Pages 发布和线上文件核对均通过。**

- [代码 PR #70](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/70) 的合并提交为 `038d699c7723598f64e7ead31ef8d94b5477905b`。
- 合并 tree 与实际测试 tree 均为 `4ba73aeb3f0c5a521fbc311db1e95c3d7d59ebd2`。
- [临时 UI 验证 PR #71](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/71) 只增加两行注释，验收后已关闭，未合并。
- [完整结构化验收记录](../validation/ci-parallel-optimization-20261210.json) 保留运行身份、完整证明摘要、产物 SHA、计时、来源及验证边界。

本轮修改 CI 编排、独立审计与产物传递。生产脚本、词条、中文释义、例句、音调 registry 和前端功能未改变。

## 实测结果

| 路径 | 本次实际耗时 | 结果与证据 |
| --- | ---: | --- |
| 完整九场景来源验收 | **25:35（1,535 s）** | [run 48479413586](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48479413586)，attempt 1，全部七个 job 成功 |
| UI 单独改动的验证 | **2:14（134 s）** | [run 48483343540](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48483343540)，完整目录复用、八项 Web/学习检查及最终 gate 成功 |
| Pages 整个发布流程 | **1:50（110 s）** | [run 48483280436](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48483280436)，实际发布成功 |
| Pages 目录准备 job | **0:16（16 s）** | 命中本次完整 PR 验收产物，来源下载与数据库重建步骤跳过 |
| 同环境日语独立审计中位数 | **47.581 → 44.617 s** | 三组交错对照，减少 2.964 s，约 **6.23%**，六次完整证明一致 |

上一轮完整来源工作流 [48407834520](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48407834520) 为 33:46（2,026 s）。
本次观测减少 **8:11（491 s，24.23%）**。这是两次真实运行的等待时间差；两轮硬件不同，不能将全部差值归因于本轮代码。

上一轮使用 AMD EPYC 9V74；本次 seed 使用 EPYC 7763，DB 分支使用 EPYC 9V45，JSON 分支使用 Intel Xeon Platinum 8573C，均为 4 vCPU。
UI 路径与完整路径承担不同检查范围，表中的耗时不用于计算同口径提速百分比。
Pages 的缓存条件和 GitHub 部署后台等待也会变化，本轮不据此宣称固定的发布提速比例。

### 计时口径

- 工作流实际经过时间为 1,535 s。
- 七个 job 墙钟时间合计为 1,999 s；并行 job 相互重叠。
- 九个构建子进程合计为 1,649.093 s，表示累计工作量。
- 审计组使用实际 group wall time，保留各进程 elapsed 作诊断，不把重叠时间重复相加。
- 历史 `a2e4f96` baseline 的扩展数据层少于当前候选，其同机 cold-build 比值继续保留作历史参考，不代表本轮 CI 修改前后的 A/B 性能。

## 已落地的优化

1. **按完整 Git diff 分流。** 明确的文档路径只保留路由与最终 gate；明确的 UI 路径尝试完整目录复用；数据、CI、依赖、审计及未归类路径执行完整验证。无法证明 diff 时执行完整验证。
2. **拆分两条缓存验证链。** 同机完成 baseline、candidate cold、DB seed 后，DB warm/partial 与 JSON seed/warm/missing/corrupt 在独立 runner 上并行，各自复制可写缓存。
3. **Web 检查提前运行。** seed 成功后即可开始八项 Web/学习回归，与缓存链并行。
4. **单次构建内的独立审计并行。** 封存后的日语释义、学习例句、音调审计最多使用两个新进程；每次候选构建仍完整重算证明。
5. **减少日语审计重复工作。** 复用 canonical JSON 编码器和相邻同词性规范化结果，同一份实际字节用于分片摘要与解析，保留完整义项、限制条件和非法输入检查。
6. **精确复用已验收发布目录。** Pages 仅接受同一 tree、成功完整 PR 验收、当前 producer/来源及正常新鲜度的目录，并重新核对完整库存。复用不可用时继续正常缓存或来源构建流程。

流程契约及故障处理见 [CI 分流说明](ci-verification-routing.md)。

## 完整来源与缓存验收

九个实际场景全部齐备，八份候选完整 canonical proof 都严格等于上一轮 hosted candidate：
`dfca6e8ae40fb0e2c98f6d50a9981c08d0db94e54e89a7c6042242df91f35882`。

| 场景 | 实际关键结果 |
| --- | --- |
| baseline | 历史完整证明与原正式结果相同 |
| candidate cold | 未缓存候选完整证明相同 |
| DB seed | 首次建立三库缓存，完整证明相同 |
| DB warm | master、examples、chinese 三层全部命中 |
| DB partial | master、chinese 命中；仅 examples 缺失并重建 |
| JSON seed | 三库命中，首次生成稳定 JSON 缓存 |
| JSON warm | 三库与 JSON 缓存均命中 |
| JSON missing | 缺失 JSON 文件被识别并重新生成，完整结果相同 |
| JSON corrupt | 损坏 JSON 文件被识别并重新生成，完整结果相同 |

独立复核验证了原始 seed/branch records、各阶段身份及外部 SHA、四个实际 ZIP 与 GitHub digest、九场景证明文件、所有命中矩阵及三次恢复。
另从实际可发布产物恢复目录，读取并核对 inventory 覆盖的 **3,041 个文件、558,236,566 bytes**，同时校验清单本身。
目录版本保持 `f7f875e940c47e04ed7e`，词条数保持 **219,427**。

## 自动测试与 Web/学习回归

| 检查 | 结果 |
| --- | --- |
| Python 3.10 / 3.12 | 每个环境 428 项，426 通过，2 项原有条件跳过 |
| Web 测试 | 121 / 121 通过 |
| Ruff F821/F822/F823 | 通过 |
| actionlint 1.7.12 | 两个修改工作流通过 |
| SDK 历史等价性 | 通过 |
| 实际目录传输集成 | pack / restore 通过 |
| 合并后 main 的基础、Web、Pages 工作流 | 全部成功 |

完整路径和 UI 探针均实际执行了 **7 项 Chromium 检查和 1 项 Node 调度检查**：中文引用布局、字典导航、学习可靠性、分页、日语释义、音调、JLPT 例句、学习调度。
每次的八份报告均与实际日志输出逐份精确对应；39 张 PNG 有效，13 个 `pageErrors` 数组全部为空。
导航含明确的局部 API fixture，其他检查包含声明的故障与生命周期事件注入；没有把这些检查描述成所有词条都经过自然浏览器操作。

## UI 分流的实际证据

PR #71 的文件 API diff 只有 `web/src/ci-route-verification.ts`，新增两行 `//` 注释，没有可执行语句。
路由实际返回 `scope=ui`，并成功恢复此前 main Pages run `48415008876` 的完整目录。

最终 gate 的实际结果为：

```json
{
  "passed": true,
  "scope": "ui",
  "full": false,
  "required_jobs": ["browser", "route"],
  "skipped_jobs": ["assemble", "cache", "seed"]
}
```

API job 状态与此完全对应，Web 和 memory/browser 辅助工作流也成功。
此探针没有生成完整来源验收的发布资格产物；它在取证完成后关闭，未合并。
本次实测覆盖复用成功路径；复用 miss 的回退由单测契约及另一次成功的完整路径支持，本次没有人为制造线上产物缺失。

## Pages 发布与线上核对

Pages 实际复用 run `48479413586` 的 artifact `16371491259`；日志明确记录 `reused=true`。
Pages 的 head 为已合并提交 `038d699c...`，tree 与完整 PR 测试完全相同。
catalog job 为 16 s，frontend 为 13 s，两者并行；deploy job 为 89 s，其中 Deploy action 为 65 s。

从实际 Pages artifact 下载并核对 ZIP 摘要后，完整重算目录及 UI 文件摘要：

- 清单覆盖的 3,041 个文件及清单本身与上一版字节相同，manifest/inventory 同时与本次已验收 CI 产物原字节相同。
- 14 个 UI 文件全部与上一版字节相同。
- 对全部 14 个 UI 资源及 6 个词典资源进行实际线上 GET，20 项全部与发布包原字节一致。

线上词典资源包含 manifest、完整 inventory、核心分片、日语释义分片、学习说明与音调数据。
其他线上数据正文未逐个下载；部署后的浏览器行为未重复执行，正式 CI 已对相同目录与 UI 完成回归。
GitHub assembled Pages 产物由 API 元数据与成功部署确认，没有额外再次下载其大归档。

## 复核中保留的两个事件

1. 本机 Clang/Python/SQLite runtime 与 hosted 不同，既有版本算法因此产生另一个目录版本。原始跨 runtime raw-proof 比较失败记录保留；3,040 个版本内数据文件完全一致，版本路径传播的八个摘要逐一解释。正式 hosted 的全部八份候选证明采用原样精确比较并通过，没有使用该映射放宽门禁。
2. 独立产物复核脚本最初把 exporter 报告额外的目录 `bytes` 总量当作磁盘 manifest 字段。修正后先验证其等于库存和实际读取文件的总字节数，再比较真正的 manifest；原始 manifest 的 2,416 bytes 与完整 SHA 仍严格匹配。原失败和修复记录保留，生产代码及证据未修改。

以上事件发生于额外复核工具与跨环境比较，正式六条 PR CI 均在 attempt 1 成功。
验收 JSON 保留具体边界与来源 SHA；临时构建状态保留 1 天，发布目录包保留 7 天，最终 CI 诊断报告保留 30 天。

# CI 提前准备 JSON 缓存与下载重试验收 — 2026-12-10

**优化代码 [PR #76](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/76) 已合并到 main，完整 CI 首次运行通过。实测从工作流开始到最后任务完成为 15 分 36 秒，上一轮成功运行是 20 分 21 秒；观察到减少 4 分 45 秒（23.34%）。** 九个构建场景、八份候选完整证明及全部质量检查保留。数据见[本轮完整运行](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48507556697)、[上轮运行](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48493720816/attempts/2)和[机器可读验收记录](../validation/ci-early-json-seed-optimization-20261210.json)。

这两次使用的 runner、排队和来源下载条件不同。本轮关键路径等待减少 117 秒，七个记录了硬件的任务中有六个 CPU 型号发生变化。依赖关系本身的作用单独列在下文，整体差值不作为同机代码提速结论。以下具体时刻统一使用日本时间 JST（UTC+9）。

## 本轮改动

### 提前准备，完整证据通过后消费

JSON seed 现在只等待 DB seed，可以与尚未完成的冷构建或严格汇合并行。它绑定 DB seed 原始结果的外部 SHA，生成 `json-seed-pending` 结果和完整密封缓存清单；阶段 schema 为 3，快照 schema 为 2。原始 `exact_evidence_matches_uncached` 始终为 `null`，没有正式 reference 或 baseline authority。

warm 与 recovery 仍等待正式 reference 和 JSON seed 都成功。它们验证执行身份、来源、代码、运行时、DB 父 SHA、快照清单以及完整候选证明，精确等同于独立冷构建后才接受缓存。接纳仅修改内存副本，原始 pending 文件的字节和 SHA 保持不变；最终 assemble 再次执行同样的接纳。连续 `missing → corrupt` 恢复仍在同一份私有可写缓存上完成。

成功运行的构建数和任务数保持原样。提前计算也意味着：若独立冷构建失败，已经开始的 JSON seed 可能成为无用工作；正式消费者和发布门禁仍然失败。

### 有总时限的来源下载重试

新增 CI helper 包装原有生产下载器，默认最多尝试 3 次，整个 acquisition 共用 180 秒实时时限，包含连接、读取、验证与退避。重试范围为 HTTP 429、5xx，以及明确的连接、超时和暂时 DNS 错误；SHA、字节长度、HTTPS、路径和证书错误立即失败。

完整缓存直接验证。缺缓存时只使用本次调用的私有 staging，已验证的新档案跨尝试保留，最终采用不能覆盖目标的原子 hard link 发布；并发出现的目标也须通过原 verifier。每次调用留下来源身份、尝试、总时限和结果诊断。生产脚本、来源锁和数据生成逻辑未修改。

## 实际耗时与归因

| 口径 | 上轮成功运行 | 本轮首次运行 |
| --- | ---: | ---: |
| 工作流开始至最后 job 完成 | 1,221 秒，20:21 | **936 秒，15:36** |
| 工作流开始至 API 状态更新 | 1,221 秒 | 937 秒，15:37 |
| 累计 12 个 job wall | 2,145 秒，35:45 | **1,961 秒，32:41** |
| 关键路径任务执行 | 1,092 秒 | **924 秒** |
| 关键路径派发与排队 | 129 秒 | **12 秒** |
| 九次构建 subprocess 累计 | 1,597.672 秒 | **1,467.347 秒** |

本轮工作流开始于 **17:44:56**，最后任务完成于 **18:00:32**，API 状态在 **18:00:33** 更新。15:36 包含派发和队列等待；它采用最后任务完成口径。累计 job/subprocess wall 是多个 runner 的工作量，不能用作端到端耗时或账单成本。

本轮实际关键路径为：

`route → db-seed → json-seed → json-recovery → assemble → full-source`

| 关键路径任务 | 本轮 wall |
| --- | ---: |
| route | 8 秒 |
| DB seed | 276 秒 |
| JSON seed | 183 秒 |
| JSON 连续恢复 | 422 秒 |
| assemble | 16 秒 |
| full-source | 19 秒 |

任务执行合计 924 秒，加上派发 1 秒和队列 11 秒，精确得到 936 秒。全部十二个任务的时间、依赖等待、CPU 和九场景审计计时保存在机器记录中。

### 本轮提前执行了多少

- cold 在 **17:49:34** 完成，DB seed 在 **17:49:44** 完成。DB seed 较晚，因此 JSON seed 与 cold 的实际 job 重叠为 **0 秒**。
- JSON seed 和严格汇合均于 **17:49:46** 启动；严格汇合于 **17:49:57** 完成，两者 job 窗口重叠 **11 秒**。
- JSON seed 的实际构建步骤于 **17:50:04** 开始，比正式 reference 完成晚 7 秒。本轮提前覆盖的是环境准备和输入恢复阶段。
- warm/recovery 均在正式 reference 与 JSON seed 完成后启动。

固定本轮每个任务的时长及就绪后的等待，仅还原旧依赖关系，静态模型为 **949 秒**，与新依赖相差 **13 秒**。固定上轮条件改用新依赖，模型差值为 161 秒。两者都是依赖重放模型，不包含 runner 竞争或调度变化，说明收益取决于 DB seed 与 cold 的完成顺序；预估的两分多钟没有作为本轮实测收益。

本轮关键路径等待比上轮少 117 秒，其中初始等待少 113 秒。cold 的 CPU 从 EPYC 7763 换为 EPYC 9V45，DB seed 从 EPYC 9V74 换为 Xeon Platinum 8573C，JSON seed 从 EPYC 9V45 换为 Xeon 6973P-C。只有 DB cache 两轮同为 Xeon 6975P-C。记录了硬件的任务均可见 4 逻辑 CPU；硬件差异与阶段时长均原样保留。

## 检查覆盖与实际产物

| 验证 | 结果 |
| --- | --- |
| 本地 Python 3.12.16 | 480 项：478 通过、2 条件跳过；40.363 秒 |
| PR Python 3.10 | 480 项：478 通过、2 条件跳过；57.588 秒 |
| PR Python 3.12 | 480 项：478 通过、2 条件跳过；65.387 秒 |
| Python 静态检查 | compileall、ruff F821/F822/F823、shell 语法均通过；workflow actionlint 通过 |
| 完整 CI | 12 个 job 全部成功；9 个构建场景和 8 份完整候选证明保留 |
| 四项质量检查 | 固定日语匹配、中文来源筛查、补译队列、义项例句覆盖报告均与上轮逐 JSON 精确相同 |
| 浏览器与学习检查 | 7 项 Chromium、1 项 Node 检查成功；13 处 pageErrors 为空，39 张 PNG 有效 |
| 最终诊断产物 | 69 个文件与各来源 artifact 逐字节一致，无覆盖冲突 |
| SDK 历史等价检查 | 4,125 occurrences、1,515 queries、1,230 reference checks、294 lexical cases；matchedOutputs=true |
| 新 catalog 实体 | **3,042 文件 / 558,654,128 bytes** 与上一轮完全一致；219,427 个词条保留 |

PR 基础检查见[运行 48507556567](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48507556567)，SDK 检查见[运行 48507556653](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48507556653)。两项 Python skip 都明确要求设置 `VOCAB_JA_SOURCE_DIR` 才执行真实来源包测试；完整词库 workflow 中实际来源与日语内容审计仍执行。SDK 使用固定历史 catalog，其结果与当前完整词库候选验收分开记录。

独立离线验收通过 **247,616 项文件、证明、身份和协议断言**，包括 16 份原始小 ZIP、6 份内部下载回执、3 次 pending 正式接纳、27 次 catalog 检查和连续恢复。这是证据断言数量，不是单元测试数量。

八份完整候选 canonical proof 均为 `dfca6e8ae40fb0e2c98f6d50a9981c08d0db94e54e89a7c6042242df91f35882`；原 baseline proof 为 `e8d16def9ffbbf36a1ddaf67341d6a702330b022199a10825e327125a7232a77`。没有忽略 runtime、来源、版本或文件字段来放宽比较。

本次实际下载并恢复了可复用 catalog artifact `16384014749`，外层 ZIP 为 119,046,103 bytes，其 GitHub SHA、内部 bundle、记录身份、正常新鲜度及完整正文都通过验证。公开 inventory 覆盖 3,041 个文件、558,236,566 bytes；加入 inventory 自身后为上述 3,042 文件。版本仍为 `f7f875e940c47e04ed7e`，manifest 和 inventory 的原始字节均未改变。

## 下载重试的实际验证范围

| 任务 | 实际来源路径 | Helper 用时 |
| --- | --- | ---: |
| cold | 三个档案均未缓存，首次下载成功 | 5.453520 秒 |
| DB seed | 三个档案均未缓存，首次下载成功 | 5.015664 秒 |
| quality | 三个档案全部缓存并验证 | 0.013814 秒 |
| DB cache | 三个档案全部缓存并验证 | 0.015643 秒 |
| JSON seed | 三个档案全部缓存并验证 | 0.016590 秒 |
| JSON warm | 三个档案全部缓存并验证 | 0.015037 秒 |
| JSON recovery | 三个档案全部缓存并验证 | 0.015378 秒 |

七份报告都与原始 ZIP 和日志事件匹配。**本轮 hosted 实际重试为 0 次**。20 项 retry 专项测试覆盖瞬时错误后成功、耗尽、完整性立即失败、真实阻塞 socket、阻塞退避和 CLI 截止，以及旧缓存/partial 保留与并发目标冲突。上轮发生过真实 HTTP 502；本轮没有把未发生的重试描述为已修复一次线上 502。

## 合并、发布与证据边界

- PR head：`1461e4b90d5546ad5adcef1c4875b4ed3496ca25`。
- 实际测试 merge：`37344626ae5744575c956acaa27c9cf910e48fd1`。
- 已合并 main：[`06859b27c0d6f025948ce0964f9dd9f9c5726ca3`](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/06859b27c0d6f025948ce0964f9dd9f9c5726ca3)。
- 测试与合并 tree 相同：`937492bc758a147d11d460c95c082e6d9d93b15d`。
- 合并后的基础 CI：[运行 48511031362](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48511031362) 成功，用时 72 秒；Python 3.10/3.12 各 478 通过、2 条件跳过，测试执行分别为 50.699/54.738 秒。compileall、ruff 名称检查和 shell 语法检查再次通过，原始结果存于机器记录。

本轮仅改变 CI，所改路径未触发 Pages。本次验收的是 PR 可复用 catalog，不是一次新部署，也未重做线上 HTTP 检查；线上应用内容没有在本轮修改。

本机没有下载本次大型 DB state 或 JSON state 正文。其完整清单、SHA 父链和消费者的完整验证通过已核对的代码、日志和成功结果绑定。约 401 MB、2,649 文件的独立缓存复制兼容实验使用上一轮真实 catalog，原生产恢复代码成功恢复 219,427 个词条，来源文件保持不变；它明确属于本机兼容验证，不代替新 hosted 状态实体。本次完整 catalog 正文则已经实际下载并逐文件重算。

机器记录保留各验收结果、时间线、运行链接、原始日志/报告/产物的字节数和 SHA。Actions 原始产物仍按原有保留期限提供。当前关键路径中最长的任务是连续恢复，耗时 422 秒；后续若继续缩短时间，应以每次构建和审计的实际耗时为依据，再做单独受控验证。

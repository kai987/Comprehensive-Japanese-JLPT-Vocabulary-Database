# CI 完整验证优化验收（2026-12-10）

**PR #68 已合并；完整 CI、实际 Pages 产物和六项线上文件核对均已通过。**

[代码 PR #68](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/68) 减少重复校验计算，并将构建阶段、独立审计和子进程墙钟时间分别记录。
九次构建、八次候选独立审计、缓存缺失／损坏恢复及完整数据比较全部保留。
结构化证据、文件 SHA 和原始验证报告见[验收凭据](../validation/ci-validation-optimization-20261210.json)。

## 实际耗时与归因边界

以下比较上一轮[正式来源构建 48388259768](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48388259768)
与本轮[正式来源构建 48407834520](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48407834520)。本轮为 **attempt 1，success**。

| 观察范围 | 上一轮 | 本轮 | 实测减少 | 相对减少 |
| --- | ---: | ---: | ---: | ---: |
| 工作流墙钟 | 43:26（2,606 s） | 33:46（2,026 s） | 9:40（580 s） | 22.256% |
| 完整构建比较步骤 | 39:54（2,394 s） | 30:48（1,848 s） | 9:06（546 s） | 22.807% |

**这是两次运行的观察结果，不能解释为补丁单独造成约 22% 提速，也不能保证后续运行同样快。**
两次 runner 都提供 4 vCPU，但 CPU 型号从 **AMD EPYC 7763** 变为 **AMD EPYC 9V74**。
同一脚本中未改动的历史基线构建也从 **70.062 s** 降至 **52.601 s**，因此不能把跨运行差值全部归给本次代码优化。
原始硬件记录、起止时间和历史基线值均保存在凭据的 `crossRunObservations` 与输入 SHA 中。

### 同环境组件对照

| 组件 | 旧实现 | 新实现 | 统计口径 |
| --- | ---: | ---: | --- |
| 三库行指纹 | 13.022 s | 10.293 s | 每个数据库旧／新交错各 3 次，取各库中位数后相加 |
| 完整日文结构验证 | 9.309 s | 7.526 s | 同一封存目录旧／新交错各 3 次的中位数 |
| 独立日文审计 | 53.535 s | 47.549 s | 一组顺序对照；独立进程，固定旧版 production validator |

这些测量分别覆盖组件自己的工作，不相加推算整个 CI 收益。三库 **4,682,509 行**逐行 JSON 字节无差异；
日文结构验证仍处理全部 **261,073 条定义**；独立审计完整 proof 与基线一致。
独立审计只有单组测量，不能作为稳定的统计性能保证。完整原始测量嵌入凭据的 `localMeasurements`。

### 本轮时间分解

九次构建的 `cold_build_total` 合计 **961.136 s**；另行记录的 `audit_seconds` 合计 **873.661 s**；
实际子进程墙钟合计 **1,841.327 s**。比较步骤的实际墙钟为 **1,848 s**。
构建阶段数包含原有封存工作；审计数已包含在子进程墙钟内，不应再次加到墙钟上。
子进程计时不含父进程比较／清理和远端缓存传输。旧报告未记录这两类新字段，摘要显示缺失值，不将它们当成零。

## 实现和保留的检查

- 数据库指纹在一次调用内复用同配置 JSON 编码器；逐行 `list(row)`、UTF-8、LF、排序、schema、行数与摘要规则保持，FK／integrity 检查完整执行。
- 日文结构验证在当前条目内复用解析结果；独立日文审计仍为每个义项重建完整上下文，只在候选／编辑授权实际使用时计算目标哈希。没有跨审计复用 proof。
- 未使用义项中的非有限数值和孤立 Unicode surrogate 继续拒绝；有效 surrogate pair 和普通反斜杠文本保留。
- `audit_seconds` 和 `subprocess_wall_seconds` 位于确定性 evidence 之外；原有 `Completed` 日志格式保留，失败仍直接抛出。
- 历史 baseline、candidate cold、DB seed／warm／partial、JSON seed／warm／missing／corrupt 共九种场景全部执行；完整 evidence 比较与每场景三次 catalog check 保留。

上述实现及测试属于[合并提交](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/eb1b0c4b908f8f1256e3be529eb21b93274e3906)，该提交 tree 与正式测试完全一致。
九条实际完成日志和已审阅比较器绑定八次完整候选审计；产物每层保留一份一致的规范 proof，不宣称保存了八份独立 proof 文件。

## 内容等价和测试结果

本轮属于代码优化。与已发布目录 `59cbbe80307dc641b4f6` 相比，**3,040 个数据文件、558,234,150 B 全部保持原始字节和 SHA-256 一致**。
仅 producer 身份变化引起目录版本改为 `f7f875e940c47e04ed7e`；旧 release → CI 的 manifest 只允许唯一版本值变化，数据路径只允许版本前缀映射。
完整 evidence 中依赖路径的摘要经过独立重算；中文修正中间摘要由原审计器和原始数据重新生成，没有丢弃未知差异或使用语义 JSON 兜底。

| 验收 | 实际结果 |
| --- | --- |
| [Python 3.10 / 3.12](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48407834471) | 每个版本 382 项：380 通过、2 项条件跳过；静态检查通过 |
| [SDK 对照](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48407834480) | success |
| 完整来源构建与缓存矩阵 | 九次构建、八次候选独立审计通过 |
| Chromium 回归 | 中文布局、导航、学习／调度、分页、日文释义、N1–N5 音调和四个精确例句场景全部通过 |
| 数据与学习层 | 219,427 词条；7,122 条学习记录／日中例句；7,777 个音调目标保持；人工审校数仍为 0 |

验证器核对了浏览器报告和截图字节／尺寸，本凭据不额外声称执行截图人工视觉审阅。
正式 CI ZIP 为 **12,996,960 B**，GitHub digest 与本地完整 ZIP SHA 一致：
`437e8515dbc23e1af0b7d844fe3b57b06fb49fa6955210ce926035b01393f836`。
正式产物独立验证报告 SHA：`4503a775af21b1fd95ac578c620bcd2dc3068479e4b068df44b85187469f219e`。

## 验证器事件记录

CI 本身在 attempt 1 成功后，独立的产物验证器首次因正常重复的 `actions/checkout@v4` 步骤名称而拒绝，未写入成功凭据。
问题限于“全部步骤名称必须唯一”的过严假设。修正后要求步骤编号为唯一正整数，并仅要求关键必需步骤名称各出现一次；普通重复 checkout 标签允许保留。
该限定修正经过独立审阅，重新验证同一 CI 产物通过。仓库源代码没有因此修改，CI 不需要重跑。
初次失败记录和最终验证器／报告 SHA 均保留在结构化凭据中。

## 发布身份与线上验收

- 已审阅 PR head：`8669786a9bcfabdd50c9a412226445b4e9071495`。
- CI 实际 checkout：`cc6abfaddcb3afa432fa77a275c3bc8d49172811`。
- 正式测试及 merge tree：`1082ea11f4e21f44979f67aed16980d3baa24787`。
- 合并提交：`eb1b0c4b908f8f1256e3be529eb21b93274e3906`。

[Pages 运行 48415008876](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48415008876) 已成功完成，实际 head 为 `eb1b0c4b908f8f1256e3be529eb21b93274e3906`，tree 与正式测试一致。
完整目录产物的 **3,041 个清单文件**均重新校验，producer、manifest 和完整 inventory 与 CI 原始字节完全一致。
全部 **14 个界面产物文件**与上一发布版逐字节一致。

线上核对于 **2026-12-10 07:08:58 JST** 完成：manifest、完整 inventory、一个非空核心分片、一个日文分片、入口 HTML 及其 JavaScript，
共 **6 次 HTTPS GET**，全部 HTTP 200 且响应体与已验证产物一致。公开版本为 `f7f875e940c47e04ed7e`。
完整文件校验来自实际 Pages 产物；本轮未重新运行部署后的 SDK／浏览器行为，也未声称下载了全部线上数据正文。

本次 Pages 工作流实测 **8:05（485 s）**；catalog job **2:40（160 s）**，frontend job **0:23（23 s，与 catalog 并行）**，
deploy job **5:16（316 s）**，其中 Deploy action **4:42（282 s，包含于 deploy job）**。
工作流时间采用 `run_started_at` 至成功状态元数据的 `updated_at`；作业与步骤采用各自起止时间。
前文约 22% 的跨运行差异仅属于完整来源 CI；没有将它套用于 Pages 发布，也没有作旧／新 Pages 耗时对照。

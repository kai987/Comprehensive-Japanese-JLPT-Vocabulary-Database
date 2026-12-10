# 完整词库 CI：改动分流、独立审计与发布复用

本轮优化只改变验证与产物传递，不改变词条、释义、例句、音调或前端展示。
实际性能数字与验收结果另外记录；这里说明工作流契约和故障处理。

最新 [日语独立审计与诊断验收](ci-japanese-audit-derived-data-20261210.md)已通过并合并。完整 CI 实测 **19 分 30 秒**，较前轮增加 234 秒，其中关键路径等待增加 207 秒、执行增加 27 秒；本地审计组中位数改善 2.88%，但尚无稳定整体提速证据。

此前 [提前 JSON seed 与下载重试验收](ci-early-json-seed-optimization-20261210.md)完整运行耗时 **15 分 36 秒**。
其中 JSON seed job 的运行窗口与严格汇合实际重叠 11 秒，按本轮任务时长重放旧依赖的模型差值为 13 秒；报告分别记录依赖作用、硬件与排队差异。

此前完整 CI、实际 UI 分流、Pages 发布及线上核对的结果见[关键路径优化正式验收](ci-critical-path-optimization-20261210.md)。
该轮完整成功运行实测为 20 分 21 秒，较[更早一轮验收](ci-parallel-optimization-20261210.md)的 25 分 35 秒减少 5 分 14 秒。
这是一轮实际运行的观测差异；runner 硬件不完全匹配，且累计 job wall 增加，不能据此推算同机代码增益或费用节约。

## 按改动范围选择检查

`Production dictionary build equivalence` 对每个 main PR 都运行 `route` 和最终的 `full-source`。
`ci/impact.py` 从两个精确提交的完整 Git diff 分类，并将删除和重命名前后的路径都计入判断。

| 改动范围 | 验证路径 |
| --- | --- |
| 仅 README、docs、validation 等明确列出的说明文件 | 记录原因，最终 gate 检查其它作业均按预期跳过 |
| 明确列出的 UI、SDK、浏览器检查文件 | 尝试恢复成功 main Pages 的完整词库，再运行全部八项真实数据浏览器检查；对应独立 Web/SDK CI 继续按原规则执行 |
| 数据生产脚本、来源锁、依赖、独立审计、CI 配置，以及未归类文件 | 完整九场景验证 |
| 无法读取完整 diff、空 diff、手动或其它非 PR 调用 | 完整九场景验证 |

UI 恢复必须通过 producer、完整扩展能力、原字节 ZIP 摘要、完整文件清单、正常新鲜度和线上快照比较。
它不使用旧 SDK 的小型历史目录。目录过期、缺失、不匹配或恢复步骤失败都会转入完整路径。
最终 gate 必须看到明确的 `full=true/false`，逐项确认应运行的 job 成功；失败、取消、遗漏及非预期跳过均不能通过。

## 完整验证的依赖关系

`cold` 在同一台 runner 顺序执行历史 baseline 与 candidate cold，保留同机对照条件。
`db-seed` 在另一台 runner 同时执行首次数据库缓存构建，生成待比较的完整证据和三库缓存的六文件清单。
它不能使用自己的结果作为未缓存候选的比较基准。

`seed` 是两者的严格汇合点。它核对执行标识、来源、代码、producer、Python/SQLite 运行时，
将 DB seed 的完整证据与 cold candidate 比较，并验证六文件缓存清单的结构与绑定。
只有这些检查全部通过才形成完整参考记录；下游消费者仍需核对实际缓存文件的字节数和 SHA-256。

`json-seed` 在 `db-seed` 成功后即可开始，不等待 `cold` 或 `seed`。
它读取 `db-seed-pending` 记录及该 job 输出的外部 SHA-256，核对执行、来源、代码和运行时身份，
验证实际三库缓存并复制到自己的可写目录，再从空 JSON 缓存执行完整构建与独立审计。
阶段 schema 为 3，结果类型为 `json-seed-pending`；其证据仍待独立 cold candidate 接受，不能自证等价或取得发布资格。

JSON warm 与 recovery 同时依赖正式 `seed` 和这个 pending JSON seed。
开始恢复前必须将 pending 的完整规范证据与正式 reference 中的 cold candidate 精确比较，
并确认 pending 绑定的 DB seed SHA-256 等于 reference 的 `stage_inputs['db-seed']`。
来源、代码、producer、运行时、执行标识或完整 proof 任一不符都会失败。

```mermaid
flowchart TD
    route[改动分类] --> cold[同机冷构建对照]
    route --> dbseed[首次数据库缓存构建]
    cold --> seed[完整证据汇合]
    dbseed --> seed
    cold --> quality[质量检查]
    cold --> browser[浏览器检查]
    seed --> dbcache[数据库缓存验证]
    dbseed --> jsonseed[待核验 JSON 缓存构建]
    seed --> warm[JSON 正常命中]
    seed --> recovery[缺文件后连续损坏恢复]
    jsonseed --> warm
    jsonseed --> recovery
    jsonseed --> assemble[九场景汇总]
    dbcache --> assemble
    warm --> assemble
    recovery --> assemble
    assemble --> gate[最终检查与产物资格]
    quality --> gate
    browser --> gate
```

图中展示主要数据依赖。最终 gate 还显式检查所有选中 job 的结论，不依靠间接依赖推断通过。

后续分支各自复制可写缓存，不使用 hardlink 或共享可写目录：

| 分支 | 顺序执行的场景 | 必须证明 |
| --- | --- | --- |
| `db-cache` | DB warm、DB partial | 全命中；仅 examples 层缺失时只重建该层 |
| `json-seed` | JSON seed | 从空 JSON 缓存首次生成完整、已封存的缓存；保留 pending 证据等待独立 cold candidate 接受 |
| `json-cache (json-warm)` | JSON warm | 独立副本完整命中 |
| `json-cache (json-recovery)` | JSON missing、JSON corrupt | 缺文件修复后，继续在同一份缓存上注入损坏并再次恢复 |

JSON warm 成功时只读取缓存，不调用缓存保存操作，因此可以独立执行。
两个故障恢复场景保持顺序，继续覆盖同一路径连续恢复，不能将它们改成独立副本后仍声称保留该覆盖。
JSON seed 的完整目录通过 schema 2 的单独快照绑定：包括文件集合、各文件字节数与 SHA-256，
以及 `core-cache.json` 的 key、identity、summary 和文件清单。
快照明确绑定本次执行和父 `db-seed-pending` 的 SHA-256，pending JSON 结果再绑定快照摘要。
消费者通过正式 reference 的 DB seed 输入摘要核对这条关系，并继续绑定外部 JSON seed 与快照 SHA-256；
拒绝符号链接、额外文件和不匹配的数据，复制后再次核验。缺文件后连续损坏恢复仍使用同一份私有可写缓存。

每次候选构建都重新执行完整独立审计；提前生成的 pending 结果在消费者和最终汇总处与未缓存的候选完整证据比较。
`assemble` 必须收齐恰好九个场景和八次候选审计，核对 run/attempt 执行标识、代码输入、producer、原始来源、Python/SQLite 运行时、缓存命中情况和全部 proof。
分支结果 ZIP 的 GitHub digest 不匹配会直接失败，不只显示下载警告。

`quality` 在 `cold` 完成后恢复并核对实际候选目录，独立执行固定日语匹配评估、中文释义筛查、
缺失义项翻译队列检查和义项例句覆盖检查。检查命令与原有阈值保留；任一失败均阻止最终通过和发布资格。

真实数据浏览器检查在 `cold` 完成后与质量检查、缓存准备和缓存链并行。
中文布局、导航、学习可靠性、分页、日语释义、音调、精确义项例句和学习调度八项检查全部保留。

## 单次构建内的审计并行

分页和数据库等已有审计按其依赖关系执行。封存后的日语释义、学习例句和音调审计使用最多两个新的 Python 进程。
每个进程读取当前候选目录，独立计算自己的证据；不跨构建复用通过结论。
任一进程失败都会使整个审计组失败。

日语独立审计还在一次调用内复用相同配置的 canonical JSON 编码器和相邻相同词性的规范化结果，并让核心分片的哈希校验与解析针对同一份实际字节。
所有词条与义项仍检查身份、字段和限制条件；只有实际比较英文释义或核对候选／编辑授权时，才构造对应的规范化英文集合与目标投影。
来源的词性集合和规范化英文集合只在本次审计的局部映射中复用，不修改带来源指纹的原记录，也不跨构建复用派生数据或通过结论。
来源英文派生值以紧凑的不可变 tuple 保存；规范化后相同的原字符串直接复用，减少缓存容器和重复字符串的长期占用。
原来立即构造投影时隐含执行的字段访问仍显式保留；没有来源匹配的义项也不能隐藏缺失字段、非有限数值或非法 Unicode。

`audit_profiles.japanese_catalog` 单独保存十个互不重叠阶段：文件认证、结构检查、来源加载与索引、编辑记录、sidecar／core JSON 读取、
核心重建、最终来源复核和编排，以及实际遍历范围和派生计算次数。
核心重建包含义项上下文、匹配、编辑授权和逐条比较；各词条立即处理并释放派生上下文，计时只在分片边界切换。
不用每词条读时钟，也不为细分计时把整片上下文留存到后续多个遍历。
八个候选构建场景都必须提供类型、阶段总和、完整覆盖与独立 proof 计数相符的诊断。
这些诊断不进入 canonical proof；审计失败不会返回旧的成功诊断。

## 时间口径与产物

- `cold_build_total`：原有生产构建阶段，包括封存。
- `audit_seconds`：各审计自身的经过时间；并行阶段可能重叠，不能直接相加当作墙钟时间。
- `audit_groups.optional_layers.wall_seconds`：整个并行审计组的实际经过时间。
- `audit_profiles.japanese_catalog.phases_seconds`：日语审计内部互不重叠子阶段，已经包含在该审计的经过时间中，不能再次加到总耗时上。
- `audit_wall_seconds`：用审计组实际时间替代重叠成员后得到的互不重叠审计总时间。
- `subprocess_wall_seconds`：单次构建子进程的实际经过时间，已经包含构建和审计。
- 多 job 的九次子进程时间之和表示累计工作量，不能当作整个 workflow 的等待时间。

报告保留同 runner 的 baseline/candidate 冷构建比较。分布到不同 runner 的缓存场景只报告正确性与各自计时，不计算跨机器的缓存提速百分比。

最终 `production-build-comparison` 诊断产物包含：

| 文件 | 内容 |
| --- | --- |
| `full-build.json` | 全部场景的计时、身份、命中情况与摘要 |
| `full-build-evidence.json` | baseline 与 candidate 的完整规范证据 |
| `full-build-scenarios.json` | 九次实际执行各自的完整证据，文件摘要及逐场景摘要由主报告绑定 |
| 浏览器报告、截图、质量诊断及来源检查结果 | 与当前实际候选目录相对应的回归证据 |

默认 CLI `--stage all` 保留在同一 runner 顺序执行九场景的方式；`--audit-workers 1` 可用于受控串行对照。
分布式工作流使用 `--stage cold`、`db-seed`、`seed`（汇合）、`db-cache`、`json-seed`、
`json-warm`、`json-recovery`、`assemble`，输入结果必须提供外部绑定的 SHA-256。
`early-json-seed` 拓扑下，`json-seed` 使用 `--db-seed-result`、`--db-seed-result-sha256`、
`--db-state-dir` 和 `--json-state-dir`，不读取正式 reference；warm/recovery 继续使用 `--state-dir` 和
`--state-sha256`，正式参考核验通过后才消费 pending JSON 快照。
新增 runner 的排队、环境准备、产物上传下载、解包与完整校验也计入工作流实际时间。
阶段耗时的可重叠部分只是规划依据，不能直接相加当成已实现的总提速。

## 历史回归传递与生产发布

`ci/verified_catalog_transfer.py` 只在本次运行内传递已经完整检查过的目录。
历史数据锁明确绑定日期、snapshot、producer、版本和完整 inventory；锁本身与压缩包的摘要分别通过 job outputs 传递。
因此，固定历史快照可以长期用于回归，但这一步不会赋予它生产发布资格。

只有完整路径的冷构建、数据库种子、证据汇合、质量检查、全部缓存分支、汇总和真实浏览器检查全部成功后，
最终 gate 才调用 `ci/catalog_reuse.py prepare`。
超过正常新鲜度的历史目录返回 `eligible=false`，不生成可发布目录包。

Pages 的 `publish` 恢复路径还必须独立验证：

- 同仓库成功的完整 PR 工作流、准确 run/attempt，以及当前完整编排中的全部必需 job 成功（包含两个 JSON 消费者）。
- 已合并到 main 的实际 PR 关联、测试合并提交的两父关系，且本次发布的 tree 与测试 tree 完全一致。
- 当前来源锁、producer、manifest、完整 inventory 和压缩包身份一致。
- 正常生产新鲜度，并且来源日期不早于线上；同日但不同 snapshot 不能假定更新。

没有合格产物时继续现有缓存和来源构建流程。定时刷新和显式 `refresh_catalog` 不尝试这条复用路径。
发布任务内仍完整校验实际恢复目录。临时状态和浏览器输入保留 1 天；可发布完整目录和 Pages catalog 包保留 7 天；最终验收报告保留 30 天。

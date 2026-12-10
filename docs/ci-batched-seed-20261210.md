# CI 种子阶段合并 — 2026-12-10

本轮目标是缩短完整工作流从触发到通过的时间。基线为 PR #79/#80 后的 `850de820cb4fa73f9b9bf9b11c8499d79a39b884`，上一轮完整生产验证运行 [48538855217](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48538855217) 耗时 21 分 34 秒。前一轮的局部 5.13% 收益不作为本轮整条 CI 的验收结果。

## 改动依据

上一轮关键路径为 `route → db-seed → json-seed → json-recovery → assemble → full-source`。数据库种子 job 执行 300 秒，JSON 种子 job 执行 239 秒，两者之间额外等待 234 秒。独立的严格种子汇合 job 也有一次 runner 分配，但其等待与其他分支重叠，不能再把它完整累加到关键路径上。

本轮将原来的 `db-seed`、`json-seed` 与严格 `seed` 汇合放入同一个 `seed` job。这个 job 在 route 完成后与 cold 并行启动，依次运行原有三个阶段命令：

1. 从空缓存构建数据库种子并完成独立审计，保留原始 pending 结果和数据库快照。
2. 校验数据库快照，并按原有路径复制到独立工作目录，构建 JSON 种子、封装快照并完成独立审计。此时仍是 pending，不能自称已经与冷构建等价。
3. 读取本次 run/attempt 的 cold 结果，通过 GitHub artifact metadata、ZIP 大小、SHA-256 与允许的成员文件验证，再执行原有严格 cold/DB seed 汇合。
4. 发布原有 reference、数据库快照、JSON 快照和结果文件，交给下游独立分支。JSON 与冷构建的完整证明比较仍在原有分支加载和最终汇合中执行。

这消除了 DB seed → JSON seed 的跨 job 调度和内部数据库快照下载，以及一次重复的执行环境／来源准备。供下游使用的数据库快照仍正常上传。标准完整运行的实际 Actions job 数从 12 减为 10；实际构建场景仍为 9，候选独立审计仍为 8。

## 保留的验证与失败处理

- 历史 baseline 与 candidate 的冷构建仍在同一个独立 runner 顺序执行。
- DB warm → partial 和 JSON missing → corrupt 的原有连续恢复顺序不变；每个分支继续使用独立的已验证快照副本。
- 原有 source/code/runtime/execution 身份、文件摘要、数据证明、快照校验与最终完整比较继续执行。生产代码、来源文件和 benchmark 阶段实现没有改变。
- cold 结果只有在本次 run/attempt 的唯一 artifact 通过验证后才能输入严格汇合。只对尚未出现的 artifact 等待；错误身份、重复产物、失败的 cold 任务、错误 ZIP 等均失败退出。
- 等待有明确时限，不创建额外的轮询 runner，不回退到旧运行或未经核验的文件。cold 本身仍是最终必须成功的任务。
- 发布资格验证要求新的十个实际 job 精确匹配并全部成功，拒绝缺失、重复、额外、失败、取消或跳过的必要 job。

benchmark 报告的 `early-json-seed` 是原有“JSON seed 可以先于严格 cold 汇合生成”的逻辑协议名称，仍然适用。Actions 的物理 job 布局则变为本轮的 batched seed；不能把少两个 job 误解为少两个构建场景。

## 性能验收口径

直接确认的结构变化是少两次 runner/job 切换及少一组重复准备/内部传输。上一轮 234 秒等待提供了优化依据，但它不是下一次必然节省的时间；GitHub 调度与机器条件仍会波动。

完整验收应记录本次实际 Actions 从触发到最终 job 结束的耗时、关键依赖路径、job 执行与就绪后等待，并核对九个场景的完整证明。单个步骤提速、被消除的旧等待时间或理想化时间线均不能代替实际完整运行结果。

本文件随实现提交；以下追加章节记录实际完成的 GitHub 验收、数据一致性、完整耗时、合并与发布结果。

## 提交前验证

本机 Python 3.12 设置真实 `VOCAB_JA_SOURCE_DIR` 后，完整回归 **526 项全部通过，61.005 秒，无跳过**。Ruff F821/F822/F823、修改过的 Python 文件语法解析、actionlint 1.7.12 与 `git diff --check` 均通过。

新增回归覆盖 combined seed 阶段顺序、独立工作目录、原有输入摘要和产物名称、精确最终 job 集合，以及缺失→可用、固定超时、传播延迟、失败 producer 残留产物、错误 run/attempt/head、无效 ZIP、下载后身份变化、失败时无成功输出等场景。新 metadata 检查也在保存的 PR #78/#79 真实 GitHub run/jobs payload 上核对通过。

## GitHub 完整验收与合并

[PR #81](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/81) 已通过完整验收，并合并为 [`02dfa437ba88564d92468ee6eb75cd9efaf82cbb`](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/02dfa437ba88564d92468ee6eb75cd9efaf82cbb)。最终合并提交与 CI 测试的临时合并提交具有相同的 Git tree。

### 实际完整耗时

按 workflow 触发时间到最后一个 `full-source` job 完成时间计算，本轮 [完整运行 48549376371](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376371) 耗时 **20 分 58 秒（1,258 秒）**。相对 [PR #79 完整运行](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48538855217) 的 21 分 34 秒（1,294 秒），缩短 **36 秒，约 2.78%**。本轮仍比更早的 [PR #78 完整运行](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48525334018) 的 19 分 30 秒（1,170 秒）多 **88 秒**；不能据此宣称已经超过该历史结果。

| 关键路径指标 | PR #79 | PR #81 | 变化 |
| --- | ---: | ---: | ---: |
| 完整运行耗时 | 1,294 秒 | 1,258 秒 | −36 秒 |
| job 执行时间之和 | 1,047 秒 | 1,022 秒 | −25 秒 |
| 就绪到启动的等待时间之和 | 247 秒 | 236 秒 | −11 秒 |
| 初始等待与 route → 首个 seed 的等待之和 | 6 秒 | 228 秒 | +222 秒 |
| DB seed → JSON seed 的跨 job 等待 | 234 秒 | 0 秒，同一 job 顺序执行 | −234 秒 |
| 构建与独立审计命令时间之和 | 906 秒 | 888 秒 | −18 秒 |

关键路径从 `route → db-seed → json-seed → json-recovery → assemble → full-source` 变为 `route → seed → json-recovery → assemble → full-source`。DB seed 到 JSON seed 的跨 job 调度被消除，实测两个构建命令首尾相接；但本轮初始等待与 route 到 seed 的等待合计增加 222 秒，抵消了大部分收益。cold 结果在 helper 启动前已经可用，下载与核验步骤耗时 3 秒，计入 seed 执行时间。

构建与独立审计命令合计减少的 18 秒，由 DB seed 减少 22 秒、JSON seed 不变、JSON 恢复增加 4 秒构成。本轮没有改变生产或 benchmark 算法，因此不能把这些执行时间差全部归因于合并 job。两个版本各观察了一次 hosted 运行，runner 和调度条件不同；**2.78% 是本次完整运行的实测差值，不是稳定提速承诺**。

这里的“等待”由公开 job 时间戳与依赖完成时间计算，不是 GitHub 内部队列指标。各并行 job 的总时间不能相加作为完整耗时，报告也没有用 workflow `updated_at` 代替最终 job 完成时间。详细分解见 [hosted-timing.json](../validation/ci-batched-seed-20261210/hosted-timing.json)。

### 检查覆盖与数据一致性

[完整构建工作流](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376371) 的 **10 个实际 job 全部成功**：`route`、`cold`、`seed`、`quality`、`db-cache`、两个 `json-cache` 分支、`assemble`、`browser`、`full-source`。仍实际执行 9 个构建场景与 8 次候选独立审计；历史 baseline 与 candidate 仍在同一个 cold runner 上顺序构建，JSON missing → corrupt 仍在同一份已恢复缓存上连续执行。

本机启用真实来源包后，526 项回归全部通过、无跳过。[基础 CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376353) 的 Python 3.10 与 3.12 各发现 526 项测试，均为 **524 项通过、2 项因真实来源包条件而跳过**；这里没有将 hosted 结果写成“526 项全部通过”。真实来源的构建与审计由上述完整工作流另外执行。[PR 阶段 Pages 配置验证](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376332) 也通过，该运行不代表合并后的实际部署。

与上一轮已接受的 PR #79 报告相比，**本轮完整 candidate proof 与历史 baseline proof 各自精确相同**，九个场景的证明均通过校验。生产与 benchmark 代码身份、来源摘要及运行时身份保持一致。各场景独立审计的完整逐文件长度／SHA-256 清单证明，**3,041 个公开文件、558,236,566 bytes 均未改变**；此计数包含根 manifest，不包含 `catalog-integrity.json` 清单文件自身。本次验收复核的是经摘要绑定的完整审计清单，没有将它描述为重新下载了全部公开文件。

目录版本保持 `f48927e913e1f8181703`。根 manifest 仍为 2,416 bytes，SHA-256 为 `fd3f497db158713593b5830dbe8f02d5918a8f20332c9e15a47c42481ecdc19c`，所有字段均未变化。基础验收与本轮补充验收分别记录于 [hosted-acceptance.json](../validation/ci-batched-seed-20261210/hosted-acceptance.json)、[batched-seed-acceptance.json](../validation/ci-batched-seed-20261210/batched-seed-acceptance.json)；后者还将 helper 收据中的当前 run/attempt、cold artifact 身份和 `cold.json` 摘要与正式报告绑定。合并提交、测试 tree 与十个 job 的核对记录于 [merge.json](../validation/ci-batched-seed-20261210/merge.json)。

### 合并后的部署核验

精确关联合并提交 `02dfa437ba88564d92468ee6eb75cd9efaf82cbb` 的 [Pages 运行 48553546771](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48553546771) 已成功。从 2026-12-10 22:11:39 触发至 22:12:38 deploy 完成（JST，对应 13:11:39–13:12:38 UTC），共 **59 秒**。其中 catalog 17 秒、frontend 18 秒、deploy 35 秒；前两者存在并行，不能将三项相加作为总耗时。

部署复用本次完整构建运行 `48549376371` 已验收的 catalog artifact `16407754733`，没有重新构建词库。合并后的 [main 基础 CI 运行 48553547113](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48553547113) 也已成功，耗时 113 秒。详细记录见 [deployment.json](../validation/ci-batched-seed-20261210/deployment.json)。

**现场 HTTP 核验通过。** 2026-12-10 22:14:56 JST（13:14:56 UTC）完成的查询确认，[首页](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) 与 [manifest](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/data/manifest.json) 均返回 HTTP 200；manifest 原始 2,416 bytes 及 SHA-256 与已验收报告精确相同。比较实际 JSON 前，已核对报告额外 `bytes` 字段的汇总值，并仅排除该报告字段；其余字段全部相同。[live-site.json](../validation/ci-batched-seed-20261210/live-site.json) 记录了实际查询时间、合并提交和 Pages run，且 `exact_merge_pages_run_success_verified` 为 `true`。本轮版本未变化，新部署身份由精确提交的成功 Pages 记录确认，HTTP 核验则独立确认线上内容符合已接受的报告。

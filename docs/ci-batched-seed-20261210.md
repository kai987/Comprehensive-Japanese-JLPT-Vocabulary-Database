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

本文件随实现提交；完整 GitHub 验收、数据一致性、实际耗时与合并结果在运行结束后追加。

## 提交前验证

本机 Python 3.12 设置真实 `VOCAB_JA_SOURCE_DIR` 后，完整回归 **526 项全部通过，61.005 秒，无跳过**。Ruff F821/F822/F823、修改过的 Python 文件语法解析、actionlint 1.7.12 与 `git diff --check` 均通过。

新增回归覆盖 combined seed 阶段顺序、独立工作目录、原有输入摘要和产物名称、精确最终 job 集合，以及缺失→可用、固定超时、传播延迟、失败 producer 残留产物、错误 run/attempt/head、无效 ZIP、下载后身份变化、失败时无成功输出等场景。新 metadata 检查也在保存的 PR #78/#79 真实 GitHub run/jobs payload 上核对通过。

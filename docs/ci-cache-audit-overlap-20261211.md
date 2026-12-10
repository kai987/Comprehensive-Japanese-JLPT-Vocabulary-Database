# CI 连续缓存恢复的构建／审计重叠 — 2026-12-11

本轮基线为 `943b16d5baf342704b1cd9aa3627f82f2d770bde`。上一轮 [PR #81 完整 CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376371) 耗时 20 分 58 秒；关键路径上 JSON missing → corrupt 恢复任务耗时 7 分 44 秒。单纯合并任务只带来 36 秒的实际总时长改善，因此本轮测量减少串行等待计算结果的机会。

## 最小改动范围

只在两个原有 distributed 分支显式启用 `--overlap-cache-audits`：

- DB warm → partial：warm 完成构建与数据库检查后，继续审计自己的公开输出，同时允许 partial 在同一份缓存上删除 examples 层并开始恢复。
- JSON missing → corrupt：missing 完成构建、缓存保存与数据库检查后，继续审计自己的公开输出，同时允许 corrupt 对刚恢复的同一份缓存注入下一次损坏并开始构建。

冷构建 baseline/candidate 对照、数据库和 JSON 种子、JSON warm 及 `--stage all` 的默认串行执行保持原有顺序。原有十个实际任务、九个构建场景、八次候选独立审计，以及每次候选构建的三次完整 catalog check 均保留。

## 可以开始下一构建的边界

只有 `production_build.build()` 完整成功返回后，子进程才能发出 ready 通知。此时已经完成公开目录 seal、必要的 JSON cache store、全部数据库 observer 检查与连接关闭，以及私有公开目录的最终移动。

ready 不表示该场景通过审计。它只表示此场景不再读取或写入共享恢复缓存；剩余审计读取自己的 `work/<scenario>/public`、已经保存的内存数据，以及固定的原始来源和仓库注册表。两个场景仍分别执行全部原有审计，最终都须通过 `verify_result()` 和完整 evidence 比较。

不会重新 clone seed 来代替第二次连续恢复，不会通过硬链接让前一公开目录受到后续损坏注入影响。任何场景失败、超时或父进程取消，均须终止并回收其进程组及 worker；前一场景完成前不得清理它的公开目录，失败分支不能输出成功结果。

最多允许两个场景进程处于运行状态，保留每场景 production workers=2 和 audit workers=2。实际活跃 worker 数与等待中的协调进程数分开理解，资源占用通过真实对比记录，不将单个子进程最大 RSS 当作所有并发进程的内存峰值。

## 计时口径

上一轮报告中，位于完整 build 返回边界之后、可尝试与下一场景重叠的审计尾部分别为 DB warm 54.438 秒、JSON missing 67.789 秒。这只是观察到的工作区间；CPU、内存和文件缓存竞争会影响收益。两条恢复分支并行运行，这两个数不能相加作为整条 CI 的预期提速。

每个场景内部的生产构建和审计计时区间仍不重叠。`scenario_pipeline` 诊断单独记录同一 runner 上两场景的相对 start／ready／completion 时间与 pair elapsed，不进入 deterministic evidence。累加两个 subprocess wall 值得到的是累计工作量，不能作为有重叠时的分支壁钟时间，也不能与 pair elapsed 再次相加。

本地筛选使用同一机器、固定四个逻辑 CPU 亲和、相同原始来源和相同初始缓存；每次对比从独立、经过清单验证的副本开始。串行与重叠的完整场景证明必须逐字相同。由于本地 Python／SQLite 构建身份与 GitHub runner 不同，合法生成的本地 catalog version 可能不同；不会伪造版本或 runtime 来满足远端摘要。跨环境正文比较只在明确移除版本路径前缀后进行，保留真实 manifest 和 runtime 差异。

最终是否缩短整条 CI，以新的真实 GitHub 运行从触发到最后一个必需任务完成的时间为准，包含调度等待；同时保留执行时间、分支耗时、较慢的单项以及全部数据证明。完整验收与实际结果在测量完成后追加。

## 合并前验收

启用固定真实日语来源的完整单元回归已通过：550 项，61.191 秒。新增进程调度测试覆盖前后场景失败、伪造或缺失 ready、审计失败、超时、SIGINT／SIGTERM、子进程启动登记窗口、同一缓存连续恢复，以及诊断不得进入内容证明。工作流 actionlint、Python 未定义名称检查和 `git diff --check` 均通过。

本地性能验收预先限定为：先执行 JSON 串行 → 重叠筛选，若通过再执行重叠 → 串行独立确认；两组均须改善，两组 wall 的中位数改善至少 5%。DB 分支另做一组受控对照，允许的回退上限为 5%，该阈值在 DB 测量开始前固定。每组都须保留完整 proof 相等和最终缓存清单恢复的结果，并记录 CPU 与整个子进程树的采样 RSS；不能只记录较快的一次。

本地结果通过后仍须完成真实 GitHub 全量 CI。运行时间同时报告实际执行与依赖就绪后的调度等待；这次机器环境和调度条件不同，不能把一次远端运行的全部变化归因于本次代码。

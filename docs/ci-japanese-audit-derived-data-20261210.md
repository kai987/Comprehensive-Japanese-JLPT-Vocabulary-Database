# 日语独立审计派生数据优化与正式验收 — 2026-12-10

**优化代码 [PR #78](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/78) 已合并到 main，修复后的完整 CI 与独立产物验收均通过。** 本轮完整流程实际为 **19 分 30 秒**，比上一轮 15 分 36 秒增加 **3 分 54 秒（25%）**；关键路径等待增加 207 秒，执行增加 27 秒。本地两个 worker 审计组的中位数减少 2.88%，但样本小且有回退，尚无稳定整体提速证据。

本文保留方案、被拒绝的实验、最终 12 个本地样本、两类实际故障及修复、完整 hosted 验收、合并身份和测量边界。详见[机器可读验收](../validation/ci-japanese-audit-derived-data-20261210.json)、[完整 CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48525334018)与[原始测量附件](../validation/ci-japanese-audit-derived-data-20261210/README-paired-audit-benchmark.md)。原始证据中的 UTC 字段不改写，正文实际运行时间采用日本时间 JST。

## 1. 当前能够支持的结论

**最终本地 12 个样本的内容证明全部一致，但尚未证明稳定提速。** 日语单审计的三对样本中一对更快、两对更慢；两个 worker 的完整可选审计组中两对更快、一对更慢。单审计的组内中位数略降，但均值上升，不能只选较好的统计量作为收益结论。内存代价已从中间方案约 42 MiB 收敛到最终两种模式的峰值 RSS 中位数差约 7 MiB，仍未消除。[最终配对报告](../validation/ci-japanese-audit-derived-data-20261210/paired-final/comparison.json)和[独立复核](../validation/ci-japanese-audit-derived-data-20261210/verification/paired-final-review.json)分别保留原始结果与重算结果。

本轮可以确认的改进是：减少单次审计内重复派生工作、恢复逐条释放的对象生命周期、压缩局部英文缓存，并加入与内容证明严格分离的诊断。它们不等于已经证明 CI 总耗时缩短。首个 hosted 运行暴露了父协调进程的导入错误，已修复并通过本地回归；修复后的正式运行及独立产物验收现已完成；其整体耗时增加，详见第 7 节。

| 验收范围 | 当前状态 | 结论边界 |
| --- | --- | --- |
| 最终本地 12 次内容证明 | PASS | 日语单审计和完整可选审计组均精确等于既有真实 catalog 的对应证明 |
| 最终性能 | 混合结果 | 每种模式只有三对，不宣称稳定或统计显著提速 |
| 最终内存 | 有额外代价 | RSS 中位数差约 +7 MiB；不能表述为零内存成本 |
| 最终生产实现的本地测试 | PASS，具体口径见第 6 节 | 494 项全套；隔离回归 fixture 最后加强后，66 项相关测试再跑通过 |
| 首个 hosted CI | FAILURE | 父协调进程导入路径错误；失败证据保留 |
| 修复后的 hosted CI、完整 9/8 证明及合并 | PASS | 12 个 job 全部成功；实际 catalog 全部字节相同；测试与合并 tree 一致 |

## 2. 实际方案与代码身份

最终实现保留每次审计从本次实际文件执行完整验证的责任，没有跨审计缓存通过结论，也没有修改生产构建脚本。

- 目标 sense 的 projection/hash 和规范化英文按需构造；未匹配 sense 原先会被 eager 路径访问的必要字段、gloss 和约束仍显式检查。少做派生对象不等于跳过输入验证。
- 源 POS 和英文派生值只在一次 audit 调用内复用。英文缓存采用不可变 tuple，完整 normalize 和 dedup；规范化结果等于原文本时保留原始不可变字符串引用，避免长期持有重复字符串。原 source records 与 credits 不被修改。
- 每个 core entry 依次完成上下文构造、匹配、editorial 授权、比较和计数，然后释放该条派生对象。只保留当前 core shard，不再积累一整个 shard 的所有派生上下文。GC 保持默认配置。
- `audit(..., *, profile=None)` 提供独立诊断；生产 `validate_layer()` 与独立重建都保留。可选审计组仍由两个 worker 完成日语、学习与音调三项审计。


| 身份 | 确切值 |
| --- | --- |
| 基线 main | `a10613293ff194ea65713215ac09405e27c5f28e` |
| 12 样本测量 head | `c5743acbe8859b3bbb9ca5029f6b19880aa1c52b` |
| 12 样本测量 tree | `076440712cc09b7988fd3d085c957e6f9a944957` |
| 测量 head 对应 tested merge | `7a9ed53e81a5bc661138cd8592bee194189e9d2c` |
| 导入修复后的 head | `92a6a100d497e88beb091fc882a23a2a2a56fad7` |
| 导入修复后的 tree | `02123a73f0dfe4151201430fadef893ad82c6302` |
| 修复 head 对应 tested merge | `d4b5feaa93e53f566f00ca94f5f40570670ab9b2` |
| 最终 audit 文件 SHA-256 | `112c26bb0ef548e8c105e3937bb9d74b929fcf8bd247299b2a39d58b6f478720` |
| 最终 audit 文件长度 | 30,354 bytes |


测量工作目录的 checkout HEAD 当时仍为基线，候选改动已暂存。独立复核逐字节核对了两套各 77 个 production/benchmark 文件，确认候选实际测量内容对应上表的 `c5743ac...` / `076440...`，没有把 checkout 名称当成源码身份。

随后 `92a6a100...` 仅修复 worker 模块内诊断 validator 的 CLI 导入依赖，并添加隔离回归测试；audit 文件 SHA 未变。[独立导入修复复核](../validation/ci-japanese-audit-derived-data-20261210/verification/profile-import-fix-review.json)确认其他 worker 函数 AST 不变、validator 除删除来源模块导入外不变。原 12 样本没有在修复后的整棵 tree 上重跑，因此性能数据仍标记其真实测量 head，不改写为最终 head 的实测。

## 3. 两个中间方案及拒绝原因

### 3.1 初稿：分 shard 批量派生导致实测回退

初稿为减少细粒度计时，将一整个 shard 的上下文、匹配及比较分批处理，延长了大量派生对象的存活时间。首对结果如下；虽然证明完全一致，wall 与 CPU 都明显增加，因此立即中止后续样本，保留原始进度文件、源码和拒绝回执。[初稿拒绝回执](../validation/ci-japanese-audit-derived-data-20261210/verification/initial-experiment-decision.json)未把未完成样本算入结果。


| 样本 | audit wall / s | 进程树 CPU / s | 采样峰值 RSS / MiB |
| --- | --- | --- | --- |
| baseline | 49.149999 | 49.084078 | 457.894531 |
| candidate | 75.666396 | 75.588316 | 500.140625 |


首对 wall 增加 26.516397 秒，CPU 增加约 26.504238 秒，说明这次回退主要表现为额外计算，而非等待。初稿 audit 源码 SHA-256 为 `9178c1e05ca82a7299124034088798b5a7078808e86a67cf247d8031ef433125`。

另做了一对独立 GC 观察，保持 GC 开启、阈值 `[700, 10, 10]` 不变，没有显式触发收集，也没有 RSS 轮询；仅记录已有 GC 回调区间。它用于检查原因，不与前一对直接拼接为性能样本。[GC 诊断报告](../validation/ci-japanese-audit-derived-data-20261210/gc-initial/comparison.json)


| GC 观察版本 | audit wall / s | user + system CPU / s | 已包含在 wall 内的 GC / s | gen0 / gen1 / gen2 次数 | gen2 / s |
| --- | --- | --- | --- | --- | --- |
| baseline | 46.948966 | 46.646749 | 6.557482 | 6919 / 629 / 34 | 4.228353 |
| initial | 56.016345 | 55.971664 | 16.689459 | 10997 / 1000 / 58 | 12.593703 |


这对诊断中，初稿 GC 区间比基线多 10.131977 秒，wall 多 9.067379 秒，支持“对象存活期变长带来更多 GC 扫描成本”的解释。它不能精确解释前一对全部 26.5 秒差异：这是另一次运行，含少量回调开销。GC 区间已经包含在 audit wall 中，不能再次相加；报告中的 PASS 只说明诊断执行及证明核对通过。

### 3.2 中间版：恢复逐 entry 流式处理，但 set 缓存仍占内存

恢复逐条处理，并把四个重建相关 phase 合并为 `core_reconstruction` 后，完成了下列三个样本。首对耗时改善，但候选采样 RSS 比基线约多 42 MiB，因而停止这组实验，改用 tuple 和原始字符串引用。[中间版观察回执](../validation/ci-japanese-audit-derived-data-20261210/verification/streaming-set-cache-observation.json)


| 样本 | audit wall / s | 进程树 CPU / s | 采样峰值 RSS / MiB |
| --- | --- | --- | --- |
| 01-japanese-pair1-baseline | 46.504042 | 46.472334 | 458.269531 |
| 02-japanese-pair1-candidate | 44.934259 | 44.898759 | 500.230469 |
| 03-japanese-pair2-candidate | 45.325748 | 45.300909 | 500.597656 |


该中间版 SHA-256 为 `9d069af3bc3fa6a1c94f94c97f31e4b992a7f63500068904e9aea0be3ce2b347`。其第二对缺少完整 baseline，原始进度 JSON 保留中断时的状态，不被改写为实验完成。这三个样本与初稿两样本都不并入最终 12 样本统计。

## 4. 最终 12 样本：完整数据与统计口径

### 4.1 方法、环境和输入

两种模式分别运行三对，顺序均为 B→C、C→B、B→C，B 为基线，C 为最终 tuple 候选。每个样本使用新 Python 进程，`PYTHONHASHSEED=0`；候选启用 profile，基线没有 profile API。测量前完整校验输入字节，文件系统缓存因此已被预热，没有人为丢弃页缓存。

本机为 Intel Xeon Platinum 8573C，可用 affinity 为 0–8，共 9 个逻辑 CPU；Python 3.12.16 / Clang 23.1.3，Linux 6.18.64 / glibc 2.41。实验开始和结束的 load average 分别为 0.13/0.44/0.43 和 1.33/1.15/0.82。这是本机重复审计既有真实 catalog 的实验，不能外推到 hosted runner 或整个 CI。

输入为前一轮 PR76 已验收的真实 catalog：3,042 文件、558,654,128 bytes、219,427 core entries，version `f7f875e940c47e04ed7e`；原始日语源也固定。运行前后重新核对了输入、实现及 driver，全部字节身份保持一致，本实验没有新建生产 catalog。

| 指标 | 范围 |
| --- | --- |
| audit wall | 模块导入及 manifest/inventory 解析后开始，测量审计调用；不含 proof 文件序列化 |
| subprocess wall | 包含解释器启动、导入、JSON 读写及控制器 RSS 轮询 |
| 进程树 CPU | 父进程与已结束子进程 user + system CPU，不是 wall |
| 采样峰值 RSS | 每 50 ms 对同一进程组同时存活进程求和；共享页会按进程重复计入，是采样峰值下界，不是 PSS |
| `rusage` self / children max RSS | self 为单进程历史高水位；children 为最大已结束子进程高水位，不是所有子进程之和 |

### 4.2 按实际执行顺序列出全部样本

下表秒数与 MiB 保留六位小数；未舍入数值、CPU 分量、原始 RSS bytes、缺页和上下文切换等在每个原始 sample JSON 中完整保留。MiB = 1,048,576 bytes。


| 序号 | 模式 | pair | 版本 | audit wall / s | subprocess wall / s | 进程树 CPU / s | RSS / MiB |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01 | 日语 | 1 | B | 48.118717 | 48.429139 | 48.070228 | 458.148438 |
| 02 | 日语 | 1 | C | 46.239375 | 46.455756 | 46.195812 | 465.070312 |
| 03 | 日语 | 2 | C | 52.977080 | 53.170187 | 52.914227 | 465.468750 |
| 04 | 日语 | 2 | B | 50.190536 | 50.447566 | 50.144098 | 457.816406 |
| 05 | 日语 | 3 | B | 45.835887 | 46.032638 | 45.774588 | 457.914062 |
| 06 | 日语 | 3 | C | 47.441823 | 47.640096 | 47.403578 | 464.996094 |
| 07 | 可选审计组 | 1 | B | 47.548271 | 47.699764 | 59.870346 | 660.062500 |
| 08 | 可选审计组 | 1 | C | 46.194073 | 46.339772 | 58.284727 | 668.820312 |
| 09 | 可选审计组 | 2 | C | 47.230727 | 47.352272 | 59.265402 | 670.968750 |
| 10 | 可选审计组 | 2 | B | 52.574649 | 52.717770 | 66.458815 | 681.660156 |
| 11 | 可选审计组 | 3 | B | 48.631394 | 48.803473 | 61.468077 | 661.578125 |
| 12 | 可选审计组 | 3 | C | 49.389965 | 49.582373 | 66.409506 | 663.890625 |


### 4.3 配对差值及汇总

“节省秒数”定义为 B−C，负值表示候选更慢；RSS 差为 C−B，正值表示候选多用内存。


| 模式 | pair | 实际顺序 | wall 节省 / s | wall 变化百分比 | CPU 节省 / s | RSS 增量 / MiB |
| --- | --- | --- | --- | --- | --- | --- |
| 日语 | 1 | B→C | 1.879341 | +3.905635% | 1.874416 | 6.921875 |
| 日语 | 2 | C→B | -2.786545 | -5.551932% | -2.770129 | 7.652344 |
| 日语 | 3 | B→C | -1.605936 | -3.503666% | -1.628990 | 7.082031 |
| 可选审计组 | 1 | B→C | 1.354198 | +2.848048% | 1.585619 | 8.757812 |
| 可选审计组 | 2 | C→B | 5.343922 | +10.164446% | 7.193413 | -10.691406 |
| 可选审计组 | 3 | B→C | -0.758571 | -1.559838% | -4.941429 | 2.312500 |


| 模式 | 更快 / 更慢对数 | wall 均值 B→C / s | wall 中位数 B→C / s | 两组中位数之差 / s | 配对差值的中位数 / s | RSS 中位数差 / MiB |
| --- | --- | --- | --- | --- | --- | --- |
| 日语 | 1 / 2 | 48.048380 → 48.886093 | 48.118717 → 47.441823 | 0.676894 | -1.605936 | 7.156250 |
| 可选审计组 | 2 / 1 | 49.584771 → 47.604922 | 48.631394 → 47.230727 | 1.400667 | 1.354198 | 7.242188 |


日语单审计两组中位数差约为 +1.406716%，但均值从 48.048380 增至 48.886093 秒，且三对中两对回退。可选审计组的中位数差约为 +2.880170%，均值从 49.584771 降至 47.604922 秒，仍有一对回退。“两组中位数之差”和“配对差值的中位数”是不同统计量，本文同时保留，避免只呈现其中较有利的一项。

单审计采样 RSS 中位数为 457.914062→465.070312 MiB，可选组为 661.578125→668.820312 MiB。组内时序和进程重叠会影响同时存活的 RSS，不能从某对 group RSS 下降推断单个日语 worker 降内存。最终候选与基线相比仍有额外常驻派生值。

### 4.4 可选审计组：并行耗时不相加

三项 worker 由两个 worker 槽执行。采样时最多观察到四个进程，包括协调进程及 resource tracker；这不表示有四个审计 worker。各 worker 秒数与组 wall 如下，原记录按毫秒舍入。


| 样本 | 日语 worker / s | 学习 worker / s | 音调 worker / s | optional group wall / s | workers |
| --- | --- | --- | --- | --- | --- |
| 07 | 47.355 | 7.361 | 4.895 | 47.548 | 2 |
| 08 | 46.006 | 7.138 | 4.884 | 46.194 | 2 |
| 09 | 47.041 | 7.210 | 4.761 | 47.231 | 2 |
| 10 | 52.365 | 7.948 | 5.879 | 52.574 | 2 |
| 11 | 48.415 | 7.909 | 4.835 | 48.631 | 2 |
| 12 | 49.168 | 9.829 | 7.114 | 49.390 | 2 |


CI 总审计耗时使用 group wall 代表这一重叠区间，不把三项 worker 耗时相加，也不再加上 profile 各阶段。CPU 时间可大于 wall，因为不同进程同时计算。

## 5. 诊断与内容证明的隔离

`profile` 的 schema 为 1，含十个互斥 phase、九个非负整数 counter 和 `total_seconds`。无 profile 时不读计时时钟；有 profile 时按文件或 shard 计时，不对每个 entry 读取时钟。输入 dict 在审计开始时清空，只有成功时写入完整诊断，失败不会留下旧的成功 profile。

诊断记录于结果的 `audit_profiles.japanese_catalog`，不写入 canonical evidence，也不参与 proof SHA。validator 检查字段集合、有限非负秒数、phase 总和、counter 与证明的关系；基线兼容缺少诊断，候选必须提供。内容证据校验另拒绝把这些诊断字段混入 evidence。

`total_seconds` 的范围从 profile 初始化的时钟采样起，至 proof/counter 组装完成后结束。最终诊断 dict 更新、返回及局部对象清理在外层 worker wall 中，未计入该 total。因此 profile phase 加总约等于 profile total，profile total 小于外层 worker wall；两者不应被要求逐位相等。

六个候选样本的十个 phase 如下，秒数保留六位小数。表中样本号对应第 4 节；所有行互不重叠。


| phase | 02 | 03 | 06 | 08 | 09 | 12 |
| --- | --- | --- | --- | --- | --- | --- |
| input_file_proof | 0.156898 | 0.154545 | 0.154880 | 0.145032 | 0.148176 | 0.184819 |
| structural_validation | 8.639312 | 8.206704 | 8.807985 | 8.586730 | 7.317167 | 11.504412 |
| source_loading | 14.257105 | 17.435813 | 14.747410 | 15.032130 | 14.345060 | 15.380144 |
| source_index | 3.866231 | 4.824567 | 3.870785 | 3.979079 | 3.897502 | 3.573133 |
| editorial_loading | 0.079746 | 0.100647 | 0.080850 | 0.076423 | 0.080292 | 0.079573 |
| sidecar_reads | 1.556108 | 1.788158 | 1.623365 | 1.472716 | 1.752541 | 1.533670 |
| core_reads | 5.176778 | 6.113748 | 5.344732 | 5.020216 | 5.839271 | 5.069937 |
| core_reconstruction | 12.309863 | 14.164207 | 12.606934 | 11.483640 | 13.431700 | 11.626744 |
| provenance | 0.015688 | 0.014392 | 0.015037 | 0.016844 | 0.022510 | 0.016633 |
| orchestration | 0.002274 | 0.002687 | 0.002777 | 0.002313 | 0.002510 | 0.002469 |
| total_seconds | 46.060001 | 52.805468 | 47.254755 | 45.815122 | 46.836729 | 48.971533 |


六份 profile 的覆盖 counter 完全一致：


| counter | 实际数量 |
| --- | --- |
| core_entries | 219,427 |
| core_files_read | 1,024 |
| core_senses | 680,123 |
| japanese_buckets | 256 |
| source_english_computations | 121,984 |
| source_pos_computations | 150,123 |
| source_records | 150,123 |
| target_english_computations | 340,403 |
| target_projection_computations | 43,997 |


较少的 projection/English 派生次数表示按需计算；结构检查仍遍历全部 core entries/senses，生产结构验证仍保留。source English 只对实际需要英语匹配的来源记录派生，缓存有效期止于该次审计。

## 6. 正确性、测试与已知 CI 导入故障

### 6.1 完整证明一致性

独立复核从每个原始 sample 重算 canonical digest，并与前一轮真实 CI 的相应 proof 比较。12 个样本全部一致，六份候选 profile 的 counter 也完全一致；对原始数据和实现的前后校验全部通过。


| 证明范围 | canonical SHA-256 |
| --- | --- |
| japanese | `ac3de7e03a151c346645fe631bbae3201c689191fa6915b20267c7052bb67214` |
| optional | `5127ebc748b983b1227fcfb319d8a6bfcdbbc48c08b0df0f6a6325e29c1d2ba8` |


这些是日语审计及可选审计组合的局部证明 digest，不冒充整个 full-build evidence digest。日语证明覆盖 219,427 core entries、150,123 source records 和 258 个日语发布文件（144,092,415 bytes）；内容计数为 68,524 entries、261,073 definitions、62,537 candidate、7,122 supplement、0 reviewed。文件 hashes、raw source provenance、editorial registry 与 credits 均仍在完整证明中。

专项回归覆盖未被匹配的 sense/gloss 异常、合法有限 JSON 的非英文文本和 notes、NFKC/空白规范化与 POS 继承、editorial 组合、同长度且保留 mtime 的文件篡改、跨两次调用复用同一个 records 对象后修改 English/POS/pair、输入文件及对象不变。组合 fixture 的 canonical proof 与旧实现精确相同；上述覆盖没有把逐文件校验数量冒充单元测试数量。

### 6.2 本地测试证据的版本边界

| 验证 | 结果 | 适用范围 |
| --- | --- | --- |
| 初稿全套 | 493/493，59.404 秒 | 被拒绝的初稿版本，不能作为最终版本全套通过的依据 |
| 最终 tuple 专项 | 65/65，5.655 秒 | 最终 audit SHA；为工具返回执行回执，未保存独立 stdout/stderr 原日志，不声称有日志 SHA |
| 导入修复后全套 | 494/494，61.410 秒，0 skip | 生产实现与最终 tree 一致；运行期间仅隔离 subprocess 测试 fixture 被加强以直接复现旧错误 |
| 最终变更相关套件重跑 | 66/66，4.541 秒，0 skip | 上述 fixture 加强完成后，三个变更相关测试模块全部重跑 |
| 独立隔离导入复现 | PASS | 旧 validator 在隔离 CLI 环境失败，修复后通过；不等同重跑原 12 个性能样本 |

[最终本地验证回执](../validation/ci-japanese-audit-derived-data-20261210/verification/fixed-local-validation.json)保留 full-suite 与最终 targeted 原日志的长度和 SHA。`git diff --check` 及变更导入文件的 Ruff F821/F822/F823 检查通过。正式 hosted 运行已在确切最终 tree 下通过 Python 3.10／3.12 的完整测试及九场景构建。

### 6.3 真实 CI 故障与修复

首个完整运行 [48522753335](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48522753335) 的结论是 **failure**。实际 worker 完成后，父协调进程在 `verify_result → validate_japanese_profile` 中为读取 profile 常量而导入 `japanese_catalog_audit`，继而间接导入 `scripts`。CLI 父进程的 `sys.path` 仅含 benchmarks 路径，导致 `ModuleNotFoundError: scripts`，阶段交接失败。此运行不具备完整成功证明，原始 run/jobs/artifacts metadata 和失败日志均保留。

修复将十个 phase、九个 counter 的诊断协议常量在 worker validator 中独立声明，使 validator 不再依赖生产 audit 导入；常规测试检查两个声明一致，并增加 `python -I`、临时 cwd、只含 benchmarks 路径的 fresh-process 回归。独立复核确认没有借修复改变审计算法、proof 或 worker 调度。



修复后的运行 [48525334018](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48525334018) 已完整成功，对应 head `92a6a100d497e88beb091fc882a23a2a2a56fad7`、tested merge `d4b5feaa93e53f566f00ca94f5f40570670ab9b2`。原失败运行保持 failure，未通过重写日志或跳过检查取得通过结论。

### 6.4 离线验收工具的摘要字段读取修复

首次离线验收已通过九份完整证明、原始阶段绑定和缓存恢复矩阵，随后读取诊断时出现 `KeyError: evidence`。原因是汇总 metrics 的完整 proof 存放在单独 SHA 绑定的 sidecar；新增诊断检查错误地假定 metrics 对象仍内嵌 proof。修复仅在调用处以新视图组合原 metrics 和已经独立逐条验证的 `scenarios[name]`，未修改原件或降低任何断言。独立 AST 复核确认其余 37 个函数不变；失败回执、旧脚本摘要和通过结果均保留在机器记录中。

## 7. 正式 hosted 验收与合并

### 7.1 实际耗时：本轮整体增加 234 秒

本轮日本时间 **19:28:24–19:47:54**，共 **1,170 秒（19:30）**。API 状态更新时间另晚一秒，不计入该口径。上一轮 PR76 为 936 秒（15:36）。两轮拓扑和关键路径相同，均为 `route → db-seed → json-seed → json-recovery → assemble → full-source`。

| 口径（秒） | PR76 | 本轮 PR78 |
| --- | ---: | ---: |
| 工作流开始至最后 job 完成 | 936 | 1170 |
| 关键路径执行 | 924 | 951 |
| 关键路径派发与就绪后等待 | 12 | 219 |
| 累计 12 个 job wall | 1961 | 2011 |
| 九次 subprocess 累计 | 1467.347 | 1529.814 |
| 九场景非重叠审计 wall 累计 | 635.671 | 659.594 |

| 关键任务 | 旧执行／秒 | 新执行／秒 | 旧等待／秒 | 新等待／秒 |
| --- | ---: | ---: | ---: | ---: |
| route | 8 | 15 | 2 | 3 |
| db-seed | 276 | 234 | 2 | 2 |
| json-seed | 183 | 221 | 2 | 169 |
| json-cache (json-recovery) | 422 | 441 | 2 | 40 |
| assemble | 16 | 21 | 2 | 3 |
| full-source | 19 | 19 | 2 | 2 |

执行增加 **27 秒**，派发与就绪后等待增加 **207 秒**，两者合计 **234 秒**。其中 JSON seed 等待由 2 秒增至 169 秒，连续恢复由 2 秒增至 40 秒。metadata 能证明这些时间区间，不能进一步确定是 runner 容量、账户并发限制还是其他原因。累计 job、subprocess、audit 各有自己的范围，不能相加当作工作流耗时或账单成本。

八次日语审计 worker 累计为 **398.776→400.375 秒**，整个 optional group wall 为 **401.029→402.729 秒**，也未在这次 hosted 对比中整体变快。六个构建任务的 CPU 型号均与前轮不同；所有记录为 4 个逻辑 CPU。各场景时长、全部步骤、硬件、八份十阶段诊断及独立时间复核均保留在机器记录。旧版未记录的内部 phase 没有补零。单次跨 runner 对比不能确定算法的固定增益或回退幅度。

### 7.2 检查与原始产物

| 验收 | 实际结果 |
| --- | --- |
| PR Python 3.10／3.12 | 各发现 494 项；492 通过、2 个既有真实来源条件 skip；50.551／69.076 秒 |
| 静态检查 | 两版本 compileall、Ruff F821/F822/F823、shell 语法全部通过 |
| 完整构建 | 12 个 job 全部成功，9 个真实场景、8 份候选完整证明、27 次 catalog 检查 |
| 协议和证据 | 241,714 项独立身份、原始 ZIP、完整 proof、日志及阶段绑定断言通过；该数不是单元测试数 |
| 四项质量检查 | 四份 JSON 与 PR76 精确一致，原阈值保留 |
| Web／学习检查 | 7 项 Chromium、1 项 Node；8 份报告均与日志唯一对应，13 处 pageErrors 为空，39 张 PNG 的文件名／尺寸覆盖一致 |
| 最终诊断汇总 | 69 个文件、41,355,576 解压 bytes，按 workflow 原复制顺序与来源逐文件相同，0 覆盖冲突 |
| SDK 历史等价 | matchedOutputs=true；4,125 occurrences、1,515 queries、1,230 reference checks、294 lexical cases；batch 929≤1,414，warm 请求为 0 |
| 实际 catalog 实体 | 3,042 文件、558,654,128 bytes 与 PR76 的路径集合、字节数及逐文件 SHA 完全一致 |

八份候选完整 canonical proof 仍为 `dfca6e8ae40fb0e2c98f6d50a9981c08d0db94e54e89a7c6042242df91f35882`；历史 baseline 为 `e8d16def9ffbbf36a1ddaf67341d6a702330b022199a10825e327125a7232a77`。诊断字段未进入证明，也没有忽略 runtime、来源、版本或文件字段来放宽比较。

quality/browser 在完整流程尚未结束时已单独验收，原回执仍明确为 workflow pending；后续独立 finalization 将同一 run/attempt 的 job IDs、完整 job metadata、日志 SHA 和原 ZIP 身份绑定到最终十二项成功结果，没有重写早期状态。两条条件 skip 要求 `VOCAB_JA_SOURCE_DIR`；本机配置了真实来源的全套测试为 494 通过、0 skip。

实际下载的 catalog artifact 为 `16398072853`，外层 ZIP **119,046,274 bytes**，SHA-256 `da957d14812b4ace8c9bdba1d3f7510e82178702a4cdec57e533a4862722f8b9`。安全两成员 ZIP、内部 bundle、promotion record、正常新鲜度、producer、来源与还原验证通过；当前和前轮目录均重新读取并计算每个文件 SHA。版本仍为 `f7f875e940c47e04ed7e`，词条数 219,427。

### 7.3 合并与验证边界

- 代码 PR：[78](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/78)；实际 main merge：[`76498a7d9515741d463b815c529adde4a9bdb0fe`](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/76498a7d9515741d463b815c529adde4a9bdb0fe)。
- 测试与合并 tree 均为 `02123a73f0dfe4151201430fadef893ad82c6302`。
- 合并后的 [main 基础 CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48529635748)再次成功，实际耗时 **106 秒**；原始 run/jobs、完整测试日志与单独验收回执保留。
- 仅 CI／审计及相应测试和说明发生变化；本轮没有触发 Pages、创建 release 或执行新的站点部署，未将 PR catalog 资格描述为线上更新。

协议验收 invocation 没有读取 catalog body；独立的 catalog 验收已对本次实际下载实体补齐逐文件比较。本机未下载本次大型 DB state／JSON state 正文；它们的清单、父 SHA、消费者实际检查、测试代码身份、原始日志及九份完整证明均已绑定。上述边界没有在最终报告中隐藏。

## 8. 局限与后续 P2 候选

本轮每种模式只有三对；运行顺序做了交替，但环境负载和缓存仍可能波动。候选 profile 开销已包含在样本中，基线没有该 API。RSS 是采样求和，不是精确物理内存占用；源缓存使最终内存中位数仍增加约 7 MiB。完整内容一致性与性能接受是两个判断，本文不以任何一个 PASS 字段掩盖时间回退的样本。

后续可评估把当前 production `validate_layer()` 的结构遍历与独立 audit 重建合并，减少对相同 core/Japanese 文件的重复读取。六份 profile 中 `structural_validation` 约为 7.3–11.5 秒；这是现有结构验证工作量，不是可直接兑现的净节省。P2 **本轮未实施**。

未来实现必须从本次实际文件保留所有结构约束：row/id/key 类型与唯一性、顺序、index 与 manifest 计数、credits、来源字段及完整 provenance。现有的按 id/key 建字典和 expected-row 比较会折叠部分重复项，不能单独代替这些检查，也不能只信任 seal。尤其重复 core pairs、空白 restrictions 等边界不能全局收紧：在没有 targetHash 或没有发布日语 definitions 的路径上，旧实现的接受条件可能不同；必须按条件做旧新 differential tests，同时保留旧版合法的非英文有限 JSON/notes 接受域。维护两套验证语义的复杂度和新增检查成本都需先评估，再决定是否值得做。

## 9. 原始证据索引

下列原始实验文件已归档到持久验收附件，SHA 对原始文件字节计算；没有改写原始结果。新增正式验收、合并和时间记录的完整索引见机器记录及附件 archive-manifest.json。原始 sample/proof 文件的逐个摘要已列在独立配对复核 JSON，不在本文重复整份文件清单。


| 证据文件 | bytes | SHA-256 |
| --- | --- | --- |
| [paired-final/comparison.json](../validation/ci-japanese-audit-derived-data-20261210/paired-final/comparison.json) | 427924 | `4189325295cbb0da3dbb5d1f722afedf2b47f49fc90e588023fcd867788b03e8` |
| [verification/paired-final-review.json](../validation/ci-japanese-audit-derived-data-20261210/verification/paired-final-review.json) | 21589 | `ad7797755cee18979d8b993cb4ee5d7f9c55cd3109e3fe50499e998ffade7a25` |
| [verification/initial-experiment-decision.json](../validation/ci-japanese-audit-derived-data-20261210/verification/initial-experiment-decision.json) | 1057 | `ce7b74cc380d8dcc9691fb4608e2397f5fa9865769b07827a7654330be90a2a7` |
| [gc-initial/comparison.json](../validation/ci-japanese-audit-derived-data-20261210/gc-initial/comparison.json) | 49442 | `eb1e9a8e612becf08132098fda8cdc1e494d0bf35cb8a144ae94e7b46d287b94` |
| [verification/streaming-set-cache-observation.json](../validation/ci-japanese-audit-derived-data-20261210/verification/streaming-set-cache-observation.json) | 60106 | `2cd820b845bf835285b67f95f86f38adb1fa04f0c5ffd0d57df70aa4e94159c3` |
| [verification/tests-65-tuple-cache-agent-receipt.json](../validation/ci-japanese-audit-derived-data-20261210/verification/tests-65-tuple-cache-agent-receipt.json) | 2437 | `6ffec9e64b34c54f9252ec40cba36b799135ec350bae2e479bad84c8914c6323` |
| [verification/fixed-local-validation.json](../validation/ci-japanese-audit-derived-data-20261210/verification/fixed-local-validation.json) | 2220 | `82ca558c7f7af03fa0b1ed8fb2f1501f8b8bab2ed08854e6dab4d579b1c70678` |
| [verification/profile-import-fix-review.json](../validation/ci-japanese-audit-derived-data-20261210/verification/profile-import-fix-review.json) | 3579 | `78c58fc38b0a546d6dc6f35e23d848a16b6d3e1b9492ac8f9330b58f2ceb9ac9` |
| [verification/failed-attempt1-run.json](../validation/ci-japanese-audit-derived-data-20261210/verification/failed-attempt1-run.json) | 17376 | `0251d3423f13991a3f289534c2f381f89541bc783a9bba405207d9228b289e0b` |
| [verification/fixed-head-commit.json](../validation/ci-japanese-audit-derived-data-20261210/verification/fixed-head-commit.json) | 1704 | `5cbb3c43cf3262230ba3c0ec322faacc0b8001ba9b487430d34c7891f040ce1c` |
| [verification/fixed-tested-commit.json](../validation/ci-japanese-audit-derived-data-20261210/verification/fixed-tested-commit.json) | 3090 | `a1ba798c8c16ebeae710313d42e4025646aeb49b2f2fd66997340b0bde739187` |
| [verification/run-48525334018-initial.json](../validation/ci-japanese-audit-derived-data-20261210/verification/run-48525334018-initial.json) | 17546 | `e37acdd51b445905846841f8b9e275ab11af1eb7ad3ccd4e1914b3fbf94a0503` |


### 附录：12 样本内存原始整数

采样 RSS 与 `rusage` 高水位是不同测量，不相加。保留原始 bytes/KiB 有助于重算 MiB，并避免舍入隐藏小差异。


| 样本号 | 进程组采样峰值 / bytes | self 高水位 / KiB | 最大 child 高水位 / KiB |
| --- | --- | --- | --- |
| 01 | 480403456 | 469144 | 0 |
| 02 | 487661568 | 476232 | 0 |
| 03 | 488079360 | 476640 | 0 |
| 04 | 480055296 | 468804 | 0 |
| 05 | 480157696 | 468904 | 0 |
| 06 | 487583744 | 476156 | 0 |
| 07 | 692125696 | 25548 | 469516 |
| 08 | 701308928 | 25548 | 474460 |
| 09 | 703561728 | 25548 | 475308 |
| 10 | 714772480 | 25548 | 469176 |
| 11 | 693714944 | 25548 | 469048 |
| 12 | 696139776 | 25548 | 474448 |

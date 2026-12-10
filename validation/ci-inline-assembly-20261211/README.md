# 2026-12-11 CI 验证记录

本目录记录本轮 CI 改进及未通过筛选的候选。解释和最终 hosted 结果见 [方案与验收说明](../../docs/ci-inline-assembly-20261211.md)。

## 缓存恢复／审计重叠：未采用

`overlap-screen-acceptance.json` 为 `REJECTED_SCREEN`，其数据完整性核对为 `PASS`。它保留实际 A1、B1 的 plan、preflight、全部阶段时间、CPU、采样 RSS、重叠 trace、清理收据、两份分析、原文件 SHA/bytes 和测量备注；没有后续 BA 或 DB 结果。

为避免重复保存同一份多 MB 的内容证明，归档脚本先逐项核对 seed 及四个恢复场景的完整 evidence 完全相等，再将 evidence 替换为合法 seed 的 canonical SHA/bytes 指针。这个文件是明确的归档摘要，不冒充未经改动的原始 result JSON。全部原始 result 的 SHA/bytes 另行保留，指标与失败结论未删减。

`recovery_screen.py` 是该次测量的实际冻结 driver；`archive_local_results.py` 是生成摘要的实际脚本。脚本中的绝对路径描述本次环境，复现时须先准备相同固定来源、相同历史 checkout 和一次正常生成的本地 seed，不得将旧 runtime、producer 或 catalog version 改写为新环境的值。执行任何新的性能对照都应使用新目录与新标签，保留本次未通过的记录。

`driver-preparation.log` 保留取消清理修复前后的 driver 身份；`measurement-notes.jsonl` 保留一次约 0.54 秒、仅目录和文件大小元数据的扫描干扰，未用它筛选或重跑成绩。

## 来源解析诊断

`source-loader-profile.json` 是一次 cProfile 的恢复报告，原始文本报告完整保存为 `source-loader-profile.txt.base64`，解码即得到原始 `.txt` 字节（包括末尾空行）。来源读取正常完成，包装器的后置摘要核对混用了两种摘要口径，因此原调用退出失败；报告保留这个事实，也将未保存的 GC 明细明确记为缺失。

`source-loader-profile.pstats.base64` 完整保存原始 pstats 的 Base64 编码。解码后的文件必须为 53,503 bytes，SHA-256 为 `735f2bdf9bdb42db0e286cccde71eca3b1e5b9009b15a6bf5b47f5e10979eb69`。例如：

```python
import base64, hashlib
from pathlib import Path

raw = base64.decodebytes(Path('source-loader-profile.pstats.base64').read_bytes())
assert len(raw) == 53503
assert hashlib.sha256(raw).hexdigest() == '735f2bdf9bdb42db0e286cccde71eca3b1e5b9009b15a6bf5b47f5e10979eb69'
Path('source-loader-profile.pstats').write_bytes(raw)
```

`source-loader-gc-diagnostic.json` 与 `source-loader-gc-summary.json` 是随后另一次正常、不带 cProfile 的读取诊断。它没有修改 GC 策略，并在任何后置处理前保存完整收据。其时间不能直接与带 cProfile 的时间比较为提速，也不能当作完整 CI 的节省时间。

两个实际包装器分别保存在 `source-loader-profile.py` 和 `source-loader-gc-diagnostic.py`。前者的失败口径属于历史记录，未在归档时悄悄改正为一次成功的测量。

## Hosted 验收

本轮最终方案没有采用上述并发或 GC 改动。它只合并最终组装与发布门禁的 runner；实际 GitHub 运行、内容等价、合并与部署证据将在完成后追加。

# PR83：inline assembly 的 hosted 验收

本子目录保存 PR83 的真实 GitHub 元数据、时序分析、三张内容／门禁验收收据、main 部署与线上检查证据，以及实际使用的复核脚本。上一级的本地筛选记录保持原样；本轮没有采用审计与构建重叠、GC 阈值或生产算法改动。

## 执行与合并身份

| 项目 | 已验证身份 |
| --- | --- |
| PR | [#83](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/83) |
| 完整 CI | [48624317474 / attempt 1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48624317474) |
| PR head | `46ea0910312171a2932a42de0f156c2c3e429ddc` |
| 基线 main | `943b16d5baf342704b1cd9aa3627f82f2d770bde` |
| CI tested merge | `f3393408eddefd75c69f46baeef51e7f4d5be05d` |
| 实际合并 commit | `8e3570f850ee3986ec4a03d1e4d20a5847e51070` |
| head、tested merge、实际 merge 的共同 tree | `9b042134a00b593642add896a95adc2f1eb07360` |

[tested-merge API](pr83-tested-merge-api.json) 与 [实际 merge API](pr83-actual-merge-api.json) 保留相同的有序 parents：上述 main，然后是 PR head。[合并响应](pr83-merge.json)、[合并前 PR](pr83-premerge-pr.json) 和 [合并前 main](pr83-premerge-main.json) 也按原字节保存。PR 的 infrastructure 与 Pages 路由运行分别为 [48624317305](run-48624317305-final.json)、[48624317410](run-48624317410-final.json)；PR 上的 Pages 路由成功本身不等同于 main 的实际部署。

## 完整 CI 的实测时间

以下秒数来自 [原始 final run](run-48624317474-final.json)、[原始 final jobs](jobs-48624317474-final.json) 和 [时序报告](hosted-timing.json)。API 时间戳为 UTC，精度为一秒；本次从 `2026-12-10T19:07:14Z` 至 `2026-12-10T19:22:57Z`，对应日本时间 **2026-12-11 04:07:14–04:22:57**。

| 指标 | PR81 对照 | PR83 | PR83 − PR81 |
| --- | ---: | ---: | ---: |
| workflow 开始至最终 job 完成 | 1,258 s（20m58s） | 943 s（15m43s） | −315 s |
| 实际关键路径 job 执行 | 1,022 s | 934 s | −88 s |
| 关键路径依赖就绪至启动的间隔 | 236 s | 9 s | −227 s |
| 物理 job 数 | 10 | 9 | −1 |
| 全部 job 执行时间之和 | 2,097 s | 2,017 s | −80 s |

两个关键路径均严格满足“执行 + 就绪／启动间隔 = 完整经过时间”。PR81 为 `route → seed → json-cache (json-recovery) → assemble → full-source`；PR83 为 `route → seed → db-cache → full-source`。并行 job 的累计执行秒数不等于 workflow 经过时间。

观察到的完整 CI 缩短为 **25.04%**。其中 227 秒来自就绪／启动间隔变化；这些间隔是根据公开 API 时间戳推导的，不是 GitHub 内部调度队列指标。每个版本只有一次 hosted 运行，runner 和调度状态不同，不能将全部 315 秒认定为本次代码改动造成的稳定收益。更早的 PR78 参照为 1,170 秒，本次比它短 227 秒；主要对照仍是 PR81。

### 与本次 job 合并直接对应的末段

| 同一组上游全部结束后的末段 | PR81：assemble + full-source | PR83：full-source |
| --- | ---: | ---: |
| 上游就绪至最终完成 | 43 s | 28 s |
| 末段 job 执行之和 | 38 s（18 + 20） | 26 s |
| 末段就绪／交接间隔 | 5 s | 2 s |
| 单独调度的 job 交接数 | 1 | 0 |

该次末段经过时间减少 15 秒，执行减少 12 秒。旧运行实际 job 间隔为 2 秒；本次删除了该调度边界，报告没有把旧间隔当作未来固定节省。组装步骤完成到 catalog restore 开始的实测间隔为 18 → 1 秒，该指标包含其间实际工作及旧 job 交接，不等于纯调度等待。

未修改的重计算命令也有明显运行波动：DB warm/partial 步骤 347 → 344 秒，JSON warm 150 → 163 秒，JSON recovery 434 → 303 秒。完整结果见 `branch_step_comparisons`；这些差异不能归因为未发生的生产算法优化。

## 内容与发布门禁

三份相互绑定的验收收据均为本次精确 run/head/attempt/tested merge 的 `PASS`：

- [pr83-acceptance.json](pr83-acceptance.json)：绑定下载 ZIP 与 GitHub artifact metadata；重新验证九个场景、八次候选独立审计声明、缓存转移和八份浏览器／Node 报告；十三组 browser page-error 数组通过。
- [pr83-content-acceptance.json](pr83-content-acceptance.json)：以 PR81 为上一次已接受报告，要求完整候选与历史基线 proof、生产／benchmark／固定来源身份、版本和 manifest 完全一致，并检查精确 cold helper receipt。
- [pr83-inline-gate-acceptance.json](pr83-inline-gate-acceptance.json)：使用已提交的 `catalog_reuse.validate_jobs` 核对精确九个成功 job、所有 job 的 run/head/attempt 绑定、唯一 inline assembly、步骤编号与时间顺序、显式 publication 条件，以及两张内容收据与实际 verifier 文件的 SHA 绑定。

固定 catalog version 为 `f48927e913e1f8181703`。完整候选 proof SHA-256 为 `a9df7eea0412eb8eee7a0ae2a9f380dacdf6062b1e42fe867f32d7bb84b1bbf5`；根 manifest 为 2,416 bytes，SHA-256 为 `fd3f497db158713593b5830dbe8f02d5918a8f20332c9e15a47c42481ecdc19c`。

**3,041 个公共文件（含根 manifest）、558,236,566 bytes 的独立审计 SHA／长度清单与 PR81 全等。** 其中非 manifest 正文为 3,040 个文件、558,234,150 bytes。此数量不包含 `catalog-integrity.json` 自身。九个构建场景、八次候选独立审计、各场景三次完整 catalog check 继续保留。

实际 `full-source` API 步骤如下，全部成功，时间均为 `2026-12-10` UTC：

| API number | 工作 | 开始 | 完成 |
| --- | --- | --- | --- |
| 13 | 九场景完整组装与等价检查 | 19:22:42 | 19:22:45 |
| 14 | 下载已接受的 catalog 输入 | 19:22:45 | 19:22:46 |
| 15 | restore 并核验 catalog | 19:22:46 | 19:22:49 |
| 16 | 验证可发布资格并打包 | 19:22:49 | 19:22:51 |
| 17 | 上传符合条件的 catalog artifact | 19:22:51 | 19:22:53 |

[冻结 workflow](pr83-data-build-performance.yml) 的 assembly 使用 `id: assemble`。后面四个步骤都显式要求 `steps.assemble.outcome == 'success'`，upload 还要求 `steps.publish.outputs.eligible == 'true'`。数字位置与 YAML 顺序共同区分了 catalog upload 和后续同名诊断 upload；本次实际 catalog upload 为成功。

## 保存范围与 GitHub artifact 到期

本目录持久保存原始小型元数据、实际脚本和验收收据；**没有复制完整 ZIP、大型 `full-build*.json`／`cold.json` 证明正文，也没有复制约 558 MB 的公共 catalog 正文。** 已接受的 SHA／长度证明不等于这些正文已经归档在本仓库。

五份完整 job 日志以 `.log.base64` 保存。原日志带有时间戳后的空格和末尾空行；Base64 编码保留每一个原始字节，避免为满足差异格式检查而改写证据。`hosted-evidence-manifest.json` 的 `files` 记录编码文件摘要，`encoded_original_files` 记录解码后原日志的文件名、长度和 SHA，与部署收据完全相同。原始日志仍可完整还原。

[artifact 原始 metadata](artifact-16444249498.json) 标明：

| 项目 | 值 |
| --- | --- |
| GitHub artifact ID / 名称 | `16444249498` / `production-build-comparison` |
| ZIP 大小 | 16,762,100 bytes |
| ZIP SHA-256 | `f1ac8d3760bb50d43c18eac688fdb94fdadb81658ba57d4dd13f2f6431debd13` |
| 创建时间 | `2026-12-10T19:22:54Z` |
| metadata 标示到期 | `2027-01-09T19:22:53Z`，即日本时间 **2027-01-10 04:22:53** |
| workflow retention | 30 天 |

原始下载入口为 [GitHub archive API](https://api.github.com/repos/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/artifacts/16444249498/zip)，需相应 GitHub 访问权限。metadata 记录的是取得时 `expired: false`；到期或提前删除后不保证仍可下载。完整内容验收的复现还需要已验证的 PR81 报告目录，其 artifact 身份保存在[前轮 metadata](../../ci-batched-seed-20261210/hosted-artifact.json)。

## 原始证据 SHA-256

原始复制件未改写内部绝对路径、API 时间戳或任何结论。下表列主要证据；[最终文件清单](hosted-evidence-manifest.json) 连同 README、其他原始 API 对象、部署证据和五份完整 job 日志覆盖本子目录全部归档文件，清单自身除外。清单还记录直接引用的旧 verifier、历史输入及绑定代码的路径、长度和 SHA。

| 文件 | bytes | SHA-256 |
| --- | ---: | --- |
| `run-48624317474-final.json` | 15,800 | `700657b0e6867ee9f1325fc9b7538f9c4f5b6ed9f6c867661044d86be5514ec6` |
| `jobs-48624317474-final.json` | 33,233 | `dd8c758f2afb2ade2032a2c1bcd559d6fae5316f6855e36fd9d9f1bcc4ec7d52` |
| `artifact-16444249498.json` | 828 | `ed62f1ad31e9169802843de3df631416dc5323ad6f0e0f146cae223b78935873` |
| `pr83-tested-merge-api.json` | 3,090 | `a6bf34a305a13b53681639ff9d97edefbe91053fb2250cd6ac48c31f3b885778` |
| `pr83-actual-merge-api.json` | 3,172 | `5a98d4b914c14fa131577f8fb50d92e84f68ae99be8df4d70065562cee7af743` |
| `pr83-data-build-performance.yml` | 35,279 | `de297be00e1027c45b953af3685e4bafffd4c58e6d0c4e73a846828d03b5a42a` |
| `hosted-timing.json` | 121,741 | `d4b5f008664f1776016e883273ee8ec73c121f8ec4ed121e5c6c66da2c641b2e` |
| `analyze_timing.py` | 30,245 | `4f99ad3b7b3943708fb46c84a37415aa7e7f958a00b853ec7d30cc5749cbf028` |
| `pr83-acceptance.json` | 11,705 | `07c8760ab65290b9740f94f713e9c8f0ddced3c9c9759bce610a8fa210fc3bd5` |
| `pr83-content-acceptance.json` | 5,320 | `6efdbcc105ed483e56cd82712c32afce87ce7176885c6cfa3fff86a73e9744a3` |
| `pr83-inline-gate-acceptance.json` | 5,292 | `e6afbc96f9b974c3a254480a40588d60c162454faa9be261b0875bb6691bf8d2` |
| `verify_inline_gate.py` | 16,645 | `0482f7515babfdb15c6f38ba5b4ed283f2bc8a58b2161874824576d586a88645` |
| `pages-main-final.json` | 28,218 | `60f24492738b5f91fb7f3587df163c13dcff8e64e77a7d1be77cddda299acb67` |
| `infrastructure-main-final.json` | 20,411 | `99b4f9ddd561476bcc874202152987d808fc04537c0a96801ff443975235015a` |
| `catalog-artifact-16445926408.json` | 802 | `7ecb16ad531eaa8dcb5a74b1688627b7249df2cce274f71d3fb84928c8d63d41` |
| `pr83-live-site.json` | 8,036 | `dadd98cc3d80fc0c0759e83c3ef76362e2ebd5e23ce7f25aae12b603482d43cc` |
| `pr83-deployment.json` | 11,013 | `13f76c8d5d9a32900d75c6cc01a5f1dbf8b47cb962587fb453425f3b6b3a6e6f` |

基础、批次与线上 verifier 的实际字节均与旧归档一致，直接引用以下文件：

| 复核工具 | bytes | SHA-256 |
| --- | ---: | --- |
| [verify_hosted_report.py](../../ci-source-parser-matching-20261210/verify_hosted_report.py) | 21,078 | `a371f97a7ea2aeff45099665f767a61cba5fe45a28484e62d53d480218dc6951` |
| [verify_batched_seed.py](../../ci-batched-seed-20261210/verify_batched_seed.py) | 16,398 | `6b9e54b6a35446ae0e5926c707260b74cfbdc33afbf2a6de633dda1201bb86f3` |
| [verify_live_site.py](../../ci-batched-seed-20261210/verify_live_site.py) | 11,806 | `6aadc05c1cb61ca73768021de94f5cf4c927924b193d8c9471fab44aafe2b687` |

## 复核方法

在仓库根目录使用 Python 3.12、项目依赖和 PyYAML，输出到新的临时目录以保留原始收据。时序和 inline 门禁可以仅用这里的小型证据重算；内容验收需要先取回并按已记录 SHA 验证完整 PR83 ZIP 与 PR81 报告目录。

先核对归档文件及引用文件的字节清单：

```bash
python - <<'PY'
import base64
import hashlib
import json
from pathlib import Path

repo = Path('.')
archive = repo / 'validation/ci-inline-assembly-20261211/hosted'
manifest = json.loads((archive / 'hosted-evidence-manifest.json').read_text())
for root, group in ((archive, 'files'), (repo, 'referenced_files')):
    for name, expected in manifest[group].items():
        raw = (root / name).read_bytes()
        assert len(raw) == expected['bytes'], name
        assert hashlib.sha256(raw).hexdigest() == expected['sha256'], name
for name, expected in manifest['encoded_original_files'].items():
    raw = base64.decodebytes((archive / expected['encoded_file']).read_bytes())
    assert len(raw) == expected['bytes'], name
    assert hashlib.sha256(raw).hexdigest() == expected['sha256'], name
print('Archived, referenced and decoded original file hashes match')
PY
```

```bash
evidence_dir=validation/ci-inline-assembly-20261211/hosted
recheck_dir=$(mktemp -d)

python "$evidence_dir/analyze_timing.py" \
  --run "$evidence_dir/run-48624317474-final.json" \
  --jobs "$evidence_dir/jobs-48624317474-final.json" \
  --workflow "$evidence_dir/pr83-data-build-performance.yml" \
  --pr81-timing validation/ci-batched-seed-20261210/hosted-timing.json \
  --pr78-timing validation/ci-source-parser-matching-20261210/hosted-timing.json \
  --run-id 48624317474 --run-attempt 1 \
  --head 46ea0910312171a2932a42de0f156c2c3e429ddc \
  --output "$recheck_dir/timing.json"

python "$evidence_dir/verify_inline_gate.py" \
  --run "$evidence_dir/run-48624317474-final.json" \
  --jobs "$evidence_dir/jobs-48624317474-final.json" \
  --base-acceptance "$evidence_dir/pr83-acceptance.json" \
  --batched-acceptance "$evidence_dir/pr83-content-acceptance.json" \
  --workflow "$evidence_dir/pr83-data-build-performance.yml" \
  --base-verifier validation/ci-source-parser-matching-20261210/verify_hosted_report.py \
  --batched-verifier validation/ci-batched-seed-20261210/verify_batched_seed.py \
  --tested-merge-api "$evidence_dir/pr83-tested-merge-api.json" \
  --repo-root . --repository kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database \
  --base 943b16d5baf342704b1cd9aa3627f82f2d770bde \
  --head 46ea0910312171a2932a42de0f156c2c3e429ddc \
  --tested-merge f3393408eddefd75c69f46baeef51e7f4d5be05d \
  --tested-tree 9b042134a00b593642add896a95adc2f1eb07360 \
  --run-id 48624317474 --run-attempt 1 --receipt "$recheck_dir/inline-gate.json"
```

重新执行基础内容验收时使用 `verify_hosted_report.py` 的 `--archive`、`--metadata`、`--output`、`--previous`、`--repo-root` 和相同执行身份；随后执行 `verify_batched_seed.py`，传入新生成的基础收据、同一 ZIP／解包目录、PR81 目录，并显式指定：

```text
--expected-previous-execution-id 48549376371-1-0e4ce18ba2905dc1ad0ecacc7ce7e707c1da4fe7
```

重算结果中的本机路径可能改变；应比较身份、指标和验收断言，保留这里的原始文件。两个旧时序输入也已原样保存在各自的 validation 目录，并与实际分析时输入的 SHA 相等。

## main 与线上部署

实际合并 commit `8e3570f850ee3986ec4a03d1e4d20a5847e51070` 的两个 main 工作流均已成功，原始 run 与 jobs 一并保存：

- [Pages 48627931164 / attempt 1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48627931164)：[完整 API 记录](pages-main-final.json)。`frontend`、`catalog`、`deploy` 三个发布 job 成功；只面向 PR 的 `validate` 按条件跳过。
- [Infrastructure 48627931404 / attempt 1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48627931404)：[完整 API 记录](infrastructure-main-final.json)。Python 3.10 和 3.12 两个 job 均成功，从 workflow 开始到最后一个 job 完成为 59 秒。

[部署收据](pr83-deployment.json) 将原始 API、五份完整 job 日志、完整 CI 输入和历史对照的 SHA 连接起来。两版 Python 各发现 534 项测试，532 项通过、2 项按预期跳过；这些 hosted infrastructure 结果与先前使用真实来源、无跳过的本地全量回归分开记录。

Pages 的 `Reuse exact successful full-source PR catalog` 步骤成功，复用了本次已通过九场景完整验收的 catalog，后备构建步骤按条件跳过。[catalog artifact metadata](catalog-artifact-16445926408.json) 绑定完整 CI run `48624317474`、head 和 tree 对应的 artifact 名称；ID 为 `16445926408`，ZIP 大小 119,051,254 bytes，metadata digest 为 `sha256:fa06e1181b68eced013f53ed3d33646ee203f71df58cfe2fa39c23ffa94a1af3`。此 catalog ZIP 也未归档；其 metadata 到期为 `2026-12-17T19:22:51Z`，即日本时间 **2026-12-18 04:22:51**。

### Pages 耗时增长与整体自动阶段口径

Pages 从 `2026-12-10T19:25:25Z` 到最后一个 job 在 `19:29:51Z` 完成，共 **266 秒（4m26s）**。其中 `Deploy` 步骤从 `19:26:18Z` 到 `19:29:49Z`，占 **211 秒**，前轮该步骤为 11 秒。这些时间对应日本时间 2026-12-11 04:25:25–04:29:51。它比 PR81 的 59 秒 Pages 运行慢 207 秒，因此不能只报告前面完整 CI 节省的 315 秒。

| 自动阶段耗时之和 | PR81 | PR83 | PR83 − PR81 |
| --- | ---: | ---: | ---: |
| 完整 CI | 1,258 s | 943 s | −315 s |
| main Pages | 59 s | 266 s | +207 s |
| 两阶段相加 | 1,317 s（21m57s） | 1,209 s（20m09s） | −108 s（−8.20%） |

PR81 的 Pages 时间来自[前轮 deployment 收据](../../ci-batched-seed-20261210/deployment.json)及其[原始 Pages run/jobs](../../ci-batched-seed-20261210/pages-run.json)。这里的相加口径排除了验收、人工合并以及两个工作流之间的间隔，也未另加与 Pages 并行的 main infrastructure；它**不是一次直接测得的“触发到上线”经过时间**。同样只有一对 hosted 运行，既不能据此承诺稳定的 8.20% 收益，也不能仅凭 `Deploy` 步骤时长确定其内部等待原因。

### 线上内容验证范围

[pr83-live-site.json](pr83-live-site.json) 在日本时间 **2026-12-11 04:31:02** 完成，结果为 `PASS`。它先将保存的 Pages 成功元数据绑定到实际 merge 和 run，再分别请求[站点首页](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)与[公开 manifest](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/data/manifest.json)，两者均为 HTTP 200。

线上 manifest 的 2,416 bytes、原字节 SHA-256、JSON 字段和版本均与已接受的 PR83 完整审计证据一致；manifest 相等本身不证明部署新鲜度，部署身份另由精确 merge 的 Pages 成功记录支持。这次 HTTP 复核没有重新下载 3,041 个公共文件正文；完整正文清单一致的结论仍来自前述八次独立审计与内容验收。

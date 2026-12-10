# 完整 CI 种子阶段合并验收

PR [#81](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/81) 的完整运行 [48549376371](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48549376371) 已通过：从触发到最后一个 job 完成为 **1,258 秒（20 分 58 秒）**，比 PR #79 的 1,294 秒缩短 **36 秒（2.78%）**，但仍比更早 PR #78 的 1,170 秒多 **88 秒**。这三次均为不同修订的单次实际运行，包含不同 runner 和调度条件，不能据此保证以后每次都节省相同时间。

本轮只改变 CI 编排、同次运行产物等待和成功门禁。生产代码与 Python benchmark 没有变化；九个构建场景、八次候选独立审计、历史 baseline 对照和完整浏览器检查均保留。

## 证据文件

| 文件 | 内容 |
|---|---|
| `local-validation.json` | 本地真实日语来源下 526 项全部通过，以及未变生产文件的 SHA/长度清单 |
| `hosted-workflows.json` | PR 的三个工作流结果、十个完整任务结果与基础设施测试数量 |
| `hosted-timing.json` | 两轮完整 job/step 时间、实际依赖关键路径和就绪后等待分解 |
| `hosted-artifact.json` | 完整报告 artifact `16407819139` 的 GitHub metadata、ZIP SHA 和字节数 |
| `hosted-acceptance.json` | ZIP 身份、九场景、八审计、完整证明及八个浏览器/Node 报告的基础验收 |
| `batched-seed-acceptance.json` | 本轮更严格的完整 candidate/baseline 相等、生产身份相等、版本与 manifest 不变及 cold receipt 绑定 |
| `cold-artifact-verification.json` / `cold-artifact-listing.json` | 同次 cold artifact 的 API metadata、helper receipt 和实际 cold 文件摘要交叉核对 |
| `merge.json` | PR head、已验证 merge tree 与实际合并 tree 的相等确认 |
| `deployment.json` / `live-site.json` | 对应合并提交的 Pages/main CI 状态及线上 HTTP/manifest 验证 |

`hosted-workflows.json` 保留原始下载日志的文件名与摘要，日志本身未重复提交；可在所列 GitHub run/job 中查看。`hosted-timing.json` 中所有任务执行时间之和与等待之和含并行重叠，不应相加当作整条 CI 总时长。

公开文件相等的口径是完整独立审计清单中的 SHA-256／长度证明：含根 manifest 共 **3,041 文件、558,236,566 bytes**。本地报告验收未再次下载这全部正文，也没有重新运行构建、来源审计或浏览器。词库版本保持 `f48927e913e1f8181703`。

## 复核完整报告

需要两个完整 Actions 报告 ZIP：本轮 artifact `16407819139`，上一轮 artifact `16405345270`。可用已授权的 GitHub Actions artifact 下载接口取得；ZIP 摘要分别见本目录和 `../ci-source-parser-matching-20261210/hosted-artifact.json`。上一轮解压目录必须是已经验收的 PR #79 报告。

使用 PR #81 合并提交 `02dfa437ba88564d92468ee6eb75cd9efaf82cbb` 对应的生产代码（或仅追加验收文档的后续提交）。在仓库根目录执行下列命令，将占位路径替换为实际的下载文件和解压目录。当前报告的输出目录和新 receipt 必须不存在。

```bash
python validation/ci-source-parser-matching-20261210/verify_hosted_report.py \
  --archive /path/to/current-report.zip \
  --metadata validation/ci-batched-seed-20261210/hosted-artifact.json \
  --output /path/to/current-report \
  --previous /path/to/accepted-pr79-report \
  --receipt /path/to/current-base-acceptance.json \
  --repo-root . \
  --run-id 48549376371 --run-attempt 1 \
  --head a6867cca7cba35f017037f07f3d24e5d81574997 \
  --tested-merge 0e4ce18ba2905dc1ad0ecacc7ce7e707c1da4fe7

python validation/ci-batched-seed-20261210/verify_batched_seed.py \
  --base-verifier validation/ci-source-parser-matching-20261210/verify_hosted_report.py \
  --archive /path/to/current-report.zip \
  --report-dir /path/to/current-report \
  --previous-dir /path/to/accepted-pr79-report \
  --acceptance-receipt /path/to/current-base-acceptance.json \
  --receipt /path/to/current-supplement.json \
  --repository kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database \
  --run-id 48549376371 --run-attempt 1 \
  --head a6867cca7cba35f017037f07f3d24e5d81574997 \
  --tested-merge 0e4ce18ba2905dc1ad0ecacc7ce7e707c1da4fe7
```

两个脚本核对报告内容，不替代 Actions 状态和合并身份核对。基础脚本容许其他轮次只改变版本，本轮补充脚本明确禁止任何 manifest 字段或公开文件证明变化。它将实际读取的五个报告文件重新绑定到认证 ZIP，包含新增的 `seed-join/cold-artifact.json`。

`verify_live_site.py` 接受 `--accepted-report-dir`、`--merge-sha`、`--pages-run-id`、`--pages-run-metadata` 和 `--receipt`；先确认精确提交的成功 Pages metadata，再请求首页和 manifest。由于本轮版本不变，单凭线上 manifest 相同不能证明新提交已部署。

# 稳定 JSON 导出缓存

公开词条和浏览索引由 `scripts/catalog_core.py` 生成；中文候选、未对应参考和
补充译文由当前规则重新生成。更新动态匹配规则时，完整公开版本仍会改变，
但可以复用已验证且内容不受影响的稳定 JSON 文件。

## 身份与恢复

缓存 key 绑定原始来源对应的 master、examples、Chinese 三个数据库层身份，
以及稳定导出的代码、依赖和实际运行时。新加入的 scripts 输入默认计入。
`scripts/export_cache.py` 的 `DYNAMIC_INPUTS` 只排除每次重新执行的动态导出模块；
正式对齐译文、修订登记和稳定序列化逻辑的变化仍会使缓存失效。

恢复前检查身份、完整文件集合、路径、大小、SHA-256 和元数据摘要。文件复制到
临时目录，通过后才整体替换目标；不使用 hardlink。缺文件、文件损坏或身份
不一致都按 cache miss 重建。总量上限 750 MiB，单文件上限 32 MiB。

每次构建都会重新生成中文参考、补充及其分桶，并执行完整 public seal。
仅 seal 成功的产物能保存为稳定 core。复用缓存不会跳过生产新鲜度或最终封存。

## 生产接入

```bash
python -m scripts.export_cache SOURCE_PAIR TOMOSHI_DB --github-output OUTPUT_FILE
python -m scripts.production_build SOURCE_PAIR TOMOSHI_DB WORK PUBLIC PRODUCER \
  --layer-cache DB_CACHE_ROOT --export-cache JSON_CORE_CACHE_ROOT
```

Pages 对 JSON core 使用独立的精确 Actions key，不使用前缀恢复其他 core。
`export_cache_reuse` 和 `export_cache_key` 只进入构建报告，不进入公开 manifest。
每次代码改动仍由完整 producer 指纹产生新的公开版本。

## 验收方法

完整生产基准在相同冻结原始输入上执行 seed、warm、missing、corrupt，后三类
共享已验证的暖数据库层。每次比较全部数据库指纹、原始公开文件大小和 SHA、
中文审计以及独立分页证明；缺失和损坏场景必须拒绝缓存并恢复完全相同的输出。

2026-12-08 本机配对验证使用 219,427 个真实词条、2,780 个公开文件：

| 场景 | 完整构建 | 导出阶段 | 完整 seal |
| --- | ---: | ---: | ---: |
| 三层 DB 和 JSON core 首次建立 | 59.423 s | 14.499 s | 8.093 s |
| 暖 DB，不使用 JSON core | 28.086 s | 15.226 s | 8.565 s |
| 暖 DB，JSON core 命中 | 15.013 s | 2.855 s | 7.399 s |
| 暖 DB，core 缺失文件后重建 | 26.472 s | 13.479 s | 6.995 s |
| 暖 DB，core 文件损坏后重建 | 31.168 s | 16.719 s | 8.342 s |

五次完整 evidence 摘要均为
`29b932a572af7362f1aad54d12b074feb79aa64e316d00a3e95cb4d23ddc4a24`。
代码为 `6ce4a79527b57c609cef8ee2c82d53fd5431396a`，输入身份见
`ci/frozen-source-pair.json`，Tomoshi 使用既有锁定来源。

同一暖 DB 条件下，完整构建降低 46.55%，导出阶段降低 81.25%。这是本机单次
配对观察，排除网络、Actions 缓存上传下载和独立审计耗时；没有把数据库冷启动
计入 JSON 缓存收益。缓存约 401 MB，因此部署总时延仍取决于远端缓存传输。
远端 CI 的实际结果保存在 `production-build-comparison` artifact，摘要分别列出
数据库和 JSON 缓存情景，避免混用两个层次的 warm 指标。

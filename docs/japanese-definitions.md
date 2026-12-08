# 日文释义维护与验收

## 释义的来源和状态

首期导入 Japanese WordNet 2.1 和国立国语研究所《基本動詞ハンドブック》
2023-12-04。英文 OMW Wordnet 2.0 只提供概念桥接证据，不能被当作日文
释义。完整来源版本、下载哈希、许可和导入范围见 [来源说明](japanese-sources.md)。

| 状态 | 含义 | 显示位置 |
| --- | --- | --- |
| `reference` | 实际表记、读音和词性相符，尚无义项对应证据 | 独立日文来源参考 |
| `candidate` | 有完整规范化英文 gloss 交集，仍待人工确认 | 独立参考，显示候选 JMdict 义项 |
| `supplement` | 项目根据目标义项编写的日文解释 | 对应义项，显示创作方式与审校状态 |
| `reviewed` | 人工确认的外部辞典义项对应关系 | 对应义项，显示审校人及日期 |

`reviewStatus` 与创作来源分开记录。AI 辅助补充不会自动标为人工审校；
之后的人工审校也不会把原创解释改称辞典原文。首期 7 条「構える」解释
全部为 `ai_assisted / unreviewed`。两个首期辞典均未直接收录该词头。

## 匹配与指纹

来源必须明确提供表记和读音的组合。解析器不为无读音条目猜读音，
不把「構え」「身構える」的内容移到「構える」。NFKC 和假名归一化用于
发现词形候选；发布时仍保存 JMdict 中实际存在的 pair，并检查有效继承
词性、`stagk` 和 `stagr`。两个词典的 sense 序号没有等同关系。

英文证据只比较完整 gloss；不拆词计分。多义项命中保留多个候选。候选
涉及的全部 pair 必须适用于每个目标义项，否则保留来源参考。所有人工
对齐及补充都绑定来源或正文哈希，以及目标词条表记、读音、pairs、义项
gloss、词性、限制和 notes 的 SHA-256。源内容变化后必须重新审校，不能
让旧审核静默跟随新义项。

旧词条 `id/forms/readings/pairs/senses` 保持原样，复习绑定指纹没有加入
日文附加字段。语言选择只保存界面偏好，不迁移、不重置学习历史。

## 构建与公开格式

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.production_build data/raw/edrdg-pair data/raw/tomoshi.db \
  data/work data/public PRODUCER_SHA256 \
  --japanese-sources data/raw/japanese
```

`download` 只允许锁文件列出的 HTTPS 下载，并在缓存发布前检查长度和
SHA-256；`load_sources` 离线读取，不隐式下载。生产构建将日文内容写入
临时目录，经过全量结构验证和现有完整性 seal 后才发布。

原 `manifest.sources` 和原 `entries/*.json` 白名单不变。新增可选能力
`japaneseIndex: 1` 与 `japaneseBucketCount: 256`，并提供：

```text
<version>/japanese/index.json
<version>/japanese/sources.json
<version>/japanese/entries/0.json … 255.json
```

index 的每行是 `[bucket, entryCount, definitionCount]`。数据桶按
`entry.id % 256` 分配，行格式为 `{id, definitions}`。sources 包含
WordNet、英文证据、Handbook 和项目补充四项署名；WordNet/PWN 的完整
原包许可和免责声明随数据保存。所有文件进入同一 SHA-256 清单。

网页默认日文优先，随后提供中文和例句，英文原始释义可展开或切换查看。
未对齐来源独立展示。无日文、资料错误和不支持该能力分别处理；可选层
错误不能隐藏有效的核心词条。SDK 默认不请求日文层，展示页面显式启用。

## 审校工作流

```sh
python -m scripts.japanese_review queue data/public data/private/ja-queue.json \
  --kind all --limit 200
python -m scripts.japanese_review check data/public scripts/japanese-supplements.json
python -m scripts.japanese_review approve --help
```

队列分别统计缺少对应日文的可见义项、候选来源和未审校补充，并生成
带目标指纹的草案。空草案不能直接发布。`approve` 是显式人工操作，
要求审校人和 ISO 日期；审核人需核对语义、表记读音范围和来源内容后
再形成版本化输入，提交到 `scripts/japanese-supplements.json`。自动
构建不会调用该操作，也不会虚构人工审校人。

未知语种的空 public gloss 不计入“待补充可见义项”。`構える` 的第 8–18
义项在当前 public 语言投影中为空，首期只为第 1–7 英文核心义项补充。

### V1.9.2 优先级与批次

不传新选项时，`queue` 保持原有 schema 1 和候选、未审校、缺失的默认
顺序。传入 `--priority-file` 后，先扫描完整目录，再从有界候选集合中
选择前 N 项，避免词条位于较后分桶时被早期记录挤出。相同输入的顺序
与分桶遍历顺序无关。

显式优先文件采用 `{schema:1,title,words:[...]}`；每个 word 包含 `id`、
`form`、`reading`、`tier`（0 为重点词，1 为公开课程词）、`reason` 和
HTTPS `sourceUrl`。只有 catalog 的实际 pair 与该队列项的 pair 范围都
适用时，优先级才生效；它不会生成任何词义对应证据。文件内同 tier 按
给定顺序处理，随后才按类别及稳定标识排序。

`--prefer-level N1` 将已有社区等级为 N1 的其他词排在后面，社区等级
不是官方 JLPT 名单。`--only-priority` 只选择显式清单中的适用项，但
全库统计仍完整保留。输出 `selection` 包含优先文件 SHA-256、匹配词数
及未匹配项，各 item 的 `priority` 记录选材理由。默认清单来自已经公开
的 N1 课程及已有项目重点词，不含私有冻结样本成员关系。

`batch` 冻结队列、来源与目标上下文；`decide` 记录处理决定；`recheck`
检查来源、目标或中文与例句上下文是否改变；`report` 生成无需联网的
静态并列 HTML。草稿可用不代表已经发布，处理决定不代替人工 `approve`。
细节见[批次指南](japanese-review-batches.md)。固定评估集执行真实匹配器，
将合成契约和 AI 辅助判断分别统计，见[评估说明](japanese-review-evaluation.md)。

## 覆盖率与验证口径

固定样本 CSV 只在本地使用，默认校验 SHA-256；公开仓库只保存聚合与
样本哈希。复现命令：

```sh
python -m scripts.japanese_review coverage \
  --sources data/raw/japanese --sample data/private/sample.csv \
  --catalog data/public --output data/private/ja-coverage-summary.json \
  --private-output data/private/ja-coverage-rows.json
```

579 词样本的来源精确 pair 覆盖为 493（85.15%），实际发布精确 pair
覆盖为 489（84.46%）；4 个来源／目标词性冲突保持排除。Handbook
覆盖其中 4 词且均与 WordNet 重叠，不增加本样本的词数覆盖。候选存在
和词条覆盖都不是义项准确率。详细 A/B/C 和词性分层见
[公开汇总](japanese-coverage.json)。

完整构建比较保留旧核心 SQLite 行、schema、JSON 内容的一致性检查。
独立审计从已固定原包重新计算来源集合、实际 pair、词性限制、候选、
目标指纹和原创补充，逐字核对正文、例句和许可；只有审核过的新增文件
才能从旧版本比较中移除。缓存场景仍比较全部真实输出。

验收覆盖来源解析、跨词性／读音拒绝、指纹过期、人工审校证据、公开
allowlist、SDK 旧 manifest 零新增请求、可选层坏 hash／schema 回退、
学习答案的 pair 范围、三种语言切换、来源分组、移动布局和两站接入。

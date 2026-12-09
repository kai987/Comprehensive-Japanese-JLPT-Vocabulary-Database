# 可选日文学习补充侧层

`japanese-learning.json` 保存项目原创的中文学习说明、用法、搭配、辨析和日文
例句的中文对照。它只解释已存在、已固定指纹的项目日文补充，不改写 JMdict
核心词条、原有中文译文、Tomoshi notes、日文 v1 记录或学习记录身份。

界面应清楚标注 **“项目原创学习补充 · AI 辅助 · 未审校”**。这些中文内容不属于
Tomoshi 或 WordNet 原文，也不是人工核准的词义映射。来源及许可使用绑定定义
`jmdict_ja_supplement` 对应的项目署名和 CC BY-SA 4.0；JMdict 的 EDRDG 署名继续
保留。旧 `japanese/sources.json`、source enum 和 manifest.modifications 不变。

## 输入与公开格式

维护输入为 `scripts/japanese-learning.json`。只有启用了 JA 层、该 registry 存在且
非空时，生产导出才在版本目录中写出同名文件；缺少或空 registry 不声明能力，
也不生成空侧层。第三方辞典原始资料、实际审校批次和私有样本不进入此 registry。

输入和发布文件都是按 `(id, sense)` 严格升序排列的数组；每个词条义项只能有
一条学习记录。每条精确包含以下 14 个字段，不接受额外字段或人工审校元数据。

| 字段 | 约束 |
| --- | --- |
| `id` | 原核心词条 ID，正整数 |
| `sense` | 原核心义项 ID，正整数 |
| `definitionKey` | 精确的 `jmdict_ja_supplement:<id>:<sense>` |
| `definitionHash` | 预先固定的父日文定义 `sourceHash` |
| `targetHash` | 预先固定的 JMdict 目标上下文摘要，与父定义一致 |
| `pairs` | 非空、排序且唯一的 `{form, reading}` 数组 |
| `explanationZh` | 非空中文学习说明字符串 |
| `usageZh` | 非空中文用法说明字符串 |
| `collocations` | 非空的 `{ja, zh}` 数组；两个字段都是非空文本 |
| `distinctionZh` | 非空中文辨析说明字符串 |
| `exampleTranslations` | `{ja, zh}` 数组；JA 列逐条等于父定义的完整例句序列 |
| `method` | 固定为 `ai_assisted` |
| `reviewStatus` | 固定为 `unreviewed` |
| `contentHash` | 本条其他全部字段的规范 JSON SHA-256 |

每个整数必须可由 JavaScript 安全表示。单文件上限为 32 MiB，记录上限为 10000，
每条记录中的数组上限为 1000 项。正文保留完整文本，不截断或自动修订。

`exampleTranslations[].ja` 必须与父定义 `examples` 同长度、同顺序且逐字一致；
不能省略例句、调换顺序、改写日文或额外添加日文。父定义没有例句时，学习记录
的对应数组也必须为空。这一要求验证对照关系，不宣称中文译文经过人工审校。

## 固定绑定与范围

父定义必须同时满足：来源为 `jmdict_ja_supplement`，状态为 `supplement`，创作
方法为 `ai_assisted`，审校状态为 `unreviewed`。reference、candidate、外部辞典
人工义项映射以及已标记人工审校的父定义均不能被学习 v1 静默接入。

生成器核对以下全部关系：

1. 词条、义项和 `definitionKey` 确实存在。
2. `definitionHash` 等于父定义的原 `sourceHash`。
3. `targetHash` 等于父定义及真实核心上下文重新计算的摘要；计算保留继承词性、
   表记/读音限制、gloss 和义项 notes。
4. `pairs` 是实际核心 pairs、父定义 pairs 以及目标义项允许 pairs 的非空子集。
5. 所有例句对照保留父定义的完整原序列。

生成器只验证输入摘要，绝不在来源或目标变化时自动刷新旧 `definitionHash` 或
`targetHash`。目标漂移会阻断发布，维护者应重新查看新旧上下文并显式修订。

`contentHash` 使用 UTF-8、对象键排序、无额外空白、保留 Unicode 字符的规范
JSON，对整条记录去掉 `contentHash` 后计算 SHA-256。数组顺序不改变。它覆盖
词条和目标绑定、pairs、全部学习正文、例句及方法/审校状态，不能只对中文正文
计算。修改原创内容时可在作者准备阶段重算该摘要，但不能借此重新绑定过期父定义。

## 导出、seal 与维护 API

`scripts/japanese_learning.py` 提供：

```python
load(path=None) -> list
validate_records(rows) -> list
content_hash(row) -> str
validate_bindings(version_root, rows) -> dict
write_layer(version_root, *, registry_path=None) -> dict
validate_capability(manifest) -> bool
validate_layer(version_root, manifest) -> dict
```

`catalog_export` 在既有日文 v1 写入完成后生成学习文件，仍使用生产构建的临时
目录和原子发布机制。任一绑定失败不会留下可发布的部分目录。核心 JSON 缓存
只复用旧核心产物；学习文件从当前 registry 重新验证和生成。

manifest 只增加三个字段：

```json
{
  "japaneseLearning": 1,
  "japaneseLearningEntryCount": 31,
  "japaneseLearningNoteCount": 54
}
```

以上数字仅说明字段含义；构建会从实际内容计算数量，不将示例写死为验证条件。
词条数与义项记录数分开统计。例句对照、搭配和人工审校数量在独立审计中报告。
三个字段必须完整出现并依赖兼容的 JA v1 能力。公开目录白名单只增加版本根部
这一个精确文件名，仍拒绝额外文件、缺失文件和符号链接。

## SDK 与消费者兼容

原 SDK 1.1 的默认读取和 `{japanese: true}` 行为不增加请求，也不接触新文件。
原 JA v1 的 258 个文件集合、字段 allowlist 和 sourceHash 算法保持不变。

新客户端需明确请求两个能力：

```ts
snapshot.getEntry(id, { japanese: true, learning: true })
```

返回的可选字段为 `japaneseLearningNotes` 和 `japaneseLearningStatus`，状态包含
`available`、`missing`、`error`、`unsupported`。未启用 learning 时不请求学习文件；
旧 manifest 没有学习能力时返回 unsupported，也不请求该文件。学习文件出错时
应保留已经校验成功的核心词条和 JA 定义。

平铺文件中允许同一词条的多个义项，客户端必须建立 `id → notes[]` 索引，不能
复用默认的“每个 id 只有一条核心词条”索引。展示时还要按实际选中的 pair、
义项和父定义过滤，避免把别的表记或义项的说明显示在当前学习卡片上。

本地服务的 `--japanese-catalog` 路径先完成原有公开 seal、snapshot 和 JA 层校验，
再验证可选学习层，并缓存 `id → notes[]`。它在详情中返回同名 notes/status 字段；
已声明学习能力但该词条没有记录时返回 missing 和空数组。旧目录没有能力标记时
仍保留原字段行为。调用方修改返回的笔记不会改变服务实例缓存，公开核心词条文件
和本地词条的原有身份字段均不改写。

## 独立审计与构建等价门禁

`benchmarks/japanese_learning_audit.py` 不导入生产 writer、validator、目标投影或
摘要帮助函数。它独立读取学习 registry、原日文 editorial registry、公开字节和
inventory，重新核对正文、项目署名及许可、继承词性、限制、目标摘要、父定义
摘要、实际 pair 范围和完整例句对照。

审计能拒绝“修改正文后重新计算 contentHash 和公开 inventory”的未授权产物，
也能拒绝整批漏发、单项漏发、额外项、改变父定义授权或把人工审校状态冒充为
AI 草案。审计输出为聚合证据，不公开审校批次或本地绝对路径。

完整生产比较保留原始实际证据。只有新 auditor 明确证明的
`<version>/japanese-learning.json` 和三个能力字段可从比较副本中排除；其依赖的
核心词条、JA 文件不因 learning proof 被一并排除。未证明的额外文件、旧中文
内容和旧 manifest.modifications 变化仍然导致失败。

原九次构建及缓存场景继续执行，八次候选构建均验证实际新增层；缓存场景继续
比较完整实际输出和审计证据。V1.9.2 固定评估 gate 保持不变。合成测试通过和
构建等价不代表人工语义准确率，学习 v1 的人工审校数量始终为零。

必要的本地契约和集成回归：

```sh
python -m unittest tests.test_japanese_learning tests.test_japanese_learning_audit \
  tests.test_japanese_learning_integration tests.test_japanese_integration \
  tests.test_public_catalog
```

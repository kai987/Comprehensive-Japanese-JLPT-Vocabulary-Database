# 日文释义批次与并列审校报告

这些命令管理离线工作进度，不能授予人工审校状态。`drafted` 只表示已保存
通过结构、目标和来源指纹检查的草案；人工审校仍由既有 `approve` 命令显式
记录审校人和日期。AI 辅助内容不会因为处理完成或测试通过而成为人工基准。

## 输入与存放范围

批次使用既有 `queue` 的 schema 1 输出，不要求新增优先级字段。默认队列的
类别、顺序、空草案以及多候选目标保持原义。启用优先级时，顶层 `selection`
和单项 `priority` 只保留选材理由；它们不扩大表记、读音或义项范围。

上下文仅来自公开目录，包括 JMdict 核心词条、日文 sidecar、公开中文参考与
补充、原有例句和 Tomoshi notes。不读取私有考试 CSV、样本成员表或学习记录。
含 `examEvidence` 等非公开核心字段的输入会被拒绝。

批次、项目、归档上下文、队列和优先级元数据均采用封闭字段集合；不接受额外
成员 ID 等任意字段。归档上下文按独立词条校验一次，包括正整数且唯一有序的
义项编号、实际表记/读音 pairs、来源署名、日文定义，以及中文参考和补充的目标。
重新计算 `batchHash` 也不能绕过这些结构和范围检查。优先词须属于当前项目实际
pair 范围，未填写的 queue 草案须与原模板一致。

真实目录导出的 batch JSON 和 HTML 含来源原文及派生资料，**保存在仓库外的
工作目录，不提交到 Git**。仓库只保留工具、合成测试、维护说明和聚合验收。
也不要把私有样本词、成员 ID 或本地绝对路径写入公开优先级清单。

## 命令

以下 `PUBLIC_CATALOG` 是含 `manifest.json` 的目录，`WORK_DIRECTORY` 是仓库外
已存在的工作目录。选择器和输出文件均为显式参数；命令不联网。

```sh
python -m scripts.japanese_review queue PUBLIC_CATALOG WORK_DIRECTORY/queue.json \
  --kind all --limit 200

python -m scripts.japanese_review batch PUBLIC_CATALOG WORK_DIRECTORY/queue.json \
  WORK_DIRECTORY/batch.json --batch-id ja-review-001

python -m scripts.japanese_review recheck PUBLIC_CATALOG WORK_DIRECTORY/batch.json \
  WORK_DIRECTORY/recheck.json

python -m scripts.japanese_review report PUBLIC_CATALOG WORK_DIRECTORY/batch.json \
  WORK_DIRECTORY/report.html
```

从 batch 的 `items[].itemId` 取得稳定项目 ID，再记录处理决定。`--draft` 文件
必须是单个完整 editorial 对象，不是数组，也不是未经填写的 queue 草案。

```sh
python -m scripts.japanese_review decide PUBLIC_CATALOG WORK_DIRECTORY/batch.json \
  ITEM_ID WORK_DIRECTORY/batch-next.json --decision drafted \
  --draft WORK_DIRECTORY/completed-draft.json --note 'AI 草案，仍未人工审校'

python -m scripts.japanese_review decide PUBLIC_CATALOG WORK_DIRECTORY/batch-next.json \
  ITEM_ID WORK_DIRECTORY/batch-next-2.json --decision ambiguous \
  --note '存在多个可选义项，等待进一步判断'
```

`drafted` 会调用原有 `japanese_review.check`，检查完整内容、
目标身份、指纹和实际范围。草案只能指向当前项目保存的词条及目标义项；空正文、
错误指纹和跨项目目标均被拒绝。其他决定不能附带草案。

批次 API 拒绝 `reviewStatus: reviewed`、`reviewer` 和 `reviewDate`。外部辞典的
人工义项对应继续使用原有 `approve` 工作流，不能通过批次决定绕过。批次可以
保留“歧义”“暂缓”等工作状态，不自动选择一个候选义项。

批量处理使用 `decide-many`。输入为非空 JSON 数组，每项包含 `itemId`、`decision`，
以及可选的 `note` 和 `draft`。`draft` 的结构与单项命令相同。

```sh
python -m scripts.japanese_review decide-many PUBLIC_CATALOG WORK_DIRECTORY/batch.json \
  WORK_DIRECTORY/updates.json WORK_DIRECTORY/batch-next.json
```

整批只读取一次当前上下文，并用一次原有 `check(catalog, drafts)` 校验所有草案。
重复项目 ID、过期证据、越界目标、人工审校元数据或任一无效草案都会使整批失败；
原批次和输入决定不变，不会先保存一部分进度。没有草案的批次不调用草案检查。

## 两种互不替代的状态

| 处理决定 | 含义 |
| --- | --- |
| `pending` | 初始状态，尚未记录处理决定 |
| `drafted` | 完整的未审校 editorial 草案通过既有 `check`，已保存 |
| `ambiguous` | 暂不能确定对应关系，保留歧义 |
| `rejected` | 当前材料被明确放弃，不代表永久禁止该词 |
| `deferred` | 暂缓处理 |

| 重检状态 | 含义 |
| --- | --- |
| `current` | 当前上下文与冻结来源、目标及完整上下文指纹一致 |
| `stale` | 词条和原项目仍存在，但来源、目标或上下文发生变化 |
| `missing` | 原词条、来源记录或目标义项已不存在 |

重检结果保留原处理决定，但 `decisionAppliesToCurrentEvidence` 只有在 `current`
时为真。旧决定不会自动跟随新资料。对 `stale` 或 `missing` 项目执行 `decide`
会报错；应针对新目录生成新队列和新批次，重新核对后显式记录决定。

目录版本变化本身不等于词义变化。如果所有实际上下文和指纹仍一致，项目继续
显示 `current`，同时报告原始及当前目录身份。

## 批次格式与指纹

`scripts/japanese_review_batch.py` 提供以下函数：

```python
create_batch(catalog, queue_report, *, batch_id) -> dict
record_decision(catalog, batch, item_id, *, decision, note='', draft=None) -> dict
record_decisions(catalog, batch, updates) -> dict
recheck_batch(catalog, batch) -> dict
render_report(catalog, batch) -> str
```

schema 1 的 batch 以 `type: japanese-review-batch` 区分其他 JSON。每个词条的
冻结上下文在 `contexts` 中只保存一份；`items` 保存原 queue item、目标义项、
指纹、当前决定、草案及历史。函数返回新对象，不原地修改调用者的 batch。

- `itemId`：类别、核心词条 ID 和来源 key 或目标义项的规范 JSON SHA-256。
  不把可变正文指纹混入身份；同一任务在新批次仍可识别，但初始决定重新为 pending。
- `sourceHash`：选中日文来源记录的原有指纹；缺少日文的项目为 null。
- `targetHashes`：既有 `japanese_layer.source_hash`，覆盖原表记、读音、实际 pairs、
  目标 gloss、有效继承词性、限制及义项 notes。
- `contextHash`：整个公开上下文的独立指纹，进一步覆盖中文原译、参考、补充、
  核心例句、词条 notes、日文记录和完整来源署名。不会改动既有 targetHash 或学习身份。
- `batchHash`：除自身字段外整个 batch 的规范 JSON SHA-256，用于发现文件意外改动。
  它不是作者身份认证或人工批准凭证。

`record_decision` 复用 `record_decisions` 的原子检查，先重检当前证据，再调用原有
草案检查，并追加决定历史。历史草案
与原指纹保留；后续改为暂缓或歧义不会删除之前的草案。直接修改 JSON 会破坏批次
摘要，应使用 API 或 CLI 记录状态变化。`recheck` 只返回比对结果，绝不更新旧指纹。

## HTML 报告

报告是完整静态 HTML，包含当前和冻结时的上下文、处理历史、选材理由及以下并列列：

1. 原文日文、实际 pairs、来源身份、候选目标、创作与审校状态、来源和许可链接；
2. JMdict 目标上下文，包括有效继承词性、表记/读音限制、notes 和原始 gloss；
3. 中文原译、原创补充、尚未确认的参考和现有用法 notes，各自保留身份；
4. 日文来源例句与 JMdict/Tatoeba 例句，保留来源类型、来源 ID 和目标关系。

完整署名、修改说明及许可证单独列出。WordNet 例句的来源义项范围不会被冒称为
“每句均包含当前词形”。项目原创例句与外部辞典例句也保留不同身份。

所有正文、JSON、优先级理由、决定备注、标题和链接属性均作 HTML 转义。没有
JavaScript、表单、图片、外部样式或自动网络读取，许可链接仅供用户主动打开。
报告不会写入公开词库、学习记录或审校状态。

封闭 schema 和 HTML 转义不等于自动脱敏：合法的自由文本仍可能由操作者填写
敏感内容，来源正文也受各自许可约束。因此真实批次和报告始终留在仓库外，
不能把摘要重封或结构校验成功视为公开发布授权。

## 验证范围

`tests/test_japanese_review_batch.py` 使用独立合成词条检查多候选保留、草案范围、
既有 check 调用、人审边界、旧指纹保留、中文/例句/notes 变化、缺失目标、跨版本
身份、静态报告转义、伪造并重封的归档范围拒绝，以及封闭元数据字段。
这些是工具契约测试，不是日语语义准确率证明。

```sh
python -m unittest tests.test_japanese_review_batch -v
```

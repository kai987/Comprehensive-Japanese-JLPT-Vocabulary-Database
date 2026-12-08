# 日文来源匹配的固定质量评估

本评估直接调用生产函数 `scripts.japanese_layer.match_entry`，检查来源到目标义项的**候选边**。它既包含可精确断言的合成契约，也包含对公开来源的 AI 辅助语义评估。人工基准数始终为 **0**，运行结果不等同于人工审校，不会生成已审核对齐，也不会修改匹配算法。

入口为 `scripts/japanese_review_evaluation.py`，固定评估元数据为 `tests/fixtures/japanese-review-evaluation-v1.json`。两类结果分别报告，不合并成一个“准确率”。

## 固定集范围

| 分层 | 数量 | 用途及边界 |
| --- | ---: | --- |
| `synthetic_contract` | 29 个 case，30 个来源实例 | 完全虚构的词条、释义和例句，检查精确配对、限制范围和候选结构；预期由契约作者指定，未从匹配结果反推。 |
| `ai_assessed_public` | 28 个 case，26 个公开词条，28 个来源实例 | 依据日文来源证据与目标义项语义作 AI 辅助判断；保留判断理由，不把英文交集直接当作正确标签。 |
| 人工语义基准 | 0 | 没有人工作为 gold 标注或复核，不使用 `humanReviewed=true`。 |

公开词条来自 [N1 陪练公开课程目录的固定提交](https://github.com/kai987/Japanese-N1-Immersive-Sparring-Partner/tree/30c74b1dd1d0139f2b21b07e0e6f11b87c2ed220/src/data/daily)。各 case 保存精确课程文件 URL。选择是为了展示有效候选、同音误配、英文多义词、保守漏配和歧义，属于**有目的的示例集**。没有读取私有 CSV、考试名单或私有样本归属；课程的 N1 标签不是官方 JLPT 词表。

这不是随机样本，也不是整个公开词库或全部来源的质量估计。每个公开 case 只评估 fixture 指定的来源记录；不能将其 precision/recall 外推至其他来源记录、全词库、N1 全集或真实用户请求。当前公开层的记录均来自 Japanese WordNet；基本動詞ハンドブック的无英文证据行为在合成层验证，不能据此声称完成该来源的真实语义质量评估。

## 数据和证据边界

公开 Git 仅保存以下评估元数据：目标词条 ID、来源 key、`sourceHash`、全部目标义项的 `targetHash`、AI 标签、理由、来源 URL 和许可信息。**不复制公开词典正文、词条表记/读音、释义或例句进 fixture。** 合成层的同名字段仅为虚构测试数据。

真实评估必须提供两份外部输入：

1. 已经 seal 的公开词库目录。fixture 的 `catalogLock` 记录建立评估时的参考目录版本、快照、创建日期、producer 和整份 `catalog-integrity.json` 的 SHA-256；重建的候选目录允许使用不同 producer/version，但固定评估目标的全部指纹必须仍然一致。
2. [日文来源锁文件](../scripts/japanese-source-lock.json)指定的完整本地来源档案。适配器验证文件大小、SHA-256 和导入结构，再提取具有原始来源身份的记录。

`evaluate()` 不联网、不下载、不重新 seal，也不读取私有数据。真实 case 缺少 `catalog` 或 `sources` 时明确报错，绝不会只执行合成 case 后伪称完成真实评估。外部文件不存在、封存指纹不符或固定词条/来源缺失，同样终止评估。

封存词库通过现有 `public_catalog.check` 校验**传入目录的完整文件清单与内容**，不会只检查评估所涉及的词条。实际 producer、version 和 inventory 指纹来自该目录的封存身份。与参考目录具有相同 snapshot 和创建日期时，使用既有内容绑定的 frozen 校验，使历史基准可以在日期之后重跑；其他快照走正常 freshness 校验。新快照中的所有评估目标若仍与固定 `targetHash` 完全一致，也可以运行，不需要改变标签或伪造构建日期。

报告分别记录 `referenceCatalog` 与 `evaluatedCatalog`，并标明 `frozen_reference_source` 或 `current_sealed_catalog` 验证路径。参考 producer/version 不是新的候选构建必须复用的值；生产 freshness 规则本身没有改变。

每次执行还会重新检查：

- fixture 除 `fixtureHash` 字段外的规范 JSON SHA-256。
- 当前日文来源锁文件的规范 JSON SHA-256。
- 从实际档案取得的来源记录完整 `sourceHash`，包括日文文本、例句、配对、词性及英文证据。
- 实际目标所有义项的 `targetHash`，包括词条配对、完整 gloss、继承后的词性和 `stagk` / `stagr` 限制。

公开评估报告只输出标识、指纹、状态和计数，不带第三方词典正文。完整原始证据仍在所提供的封存词库和来源档案中，可按 case 的 ID/key 复核。报告另含 fixture 文件字节 SHA-256 和实际匹配模块的源码 SHA-256，便于区分标签变更、序列化变更与算法变更。

## 运行

```sh
python -m scripts.japanese_review evaluate \
  tests/fixtures/japanese-review-evaluation-v1.json \
  /path/to/evaluation-result.json \
  --catalog /path/to/sealed-public-catalog \
  --sources /path/to/locked-japanese-sources
```

Python 接口返回报告对象，不自行写文件：

```python
from scripts.japanese_review_evaluation import evaluate

report = evaluate(
    'tests/fixtures/japanese-review-evaluation-v1.json',
    catalog='/path/to/sealed-public-catalog',
    sources='/path/to/locked-japanese-sources',
)
```

普通仓库单测只运行虚构契约，不要求下载第三方词库。测试同时验证公开 case 的元数据边界、外部输入缺失时的明确失败、固定指纹、标签完整性和分母规则。完整公开语义评估需另行按上面命令提供真实输入；普通单测通过不代表公开层已经运行。

`data-build-performance.yml` 在完整候选目录构建并封存之后，使用同一 `verified-candidate` 和锁定来源目录执行该命令。合成契约失败或真实 case 未执行会阻断此 gate；公开 AI 语义分数如实记录，不将未经人工确认的标签当作自动审批。报告随现有 `production-build-comparison` artifact 上传，其中没有词典正文。

```sh
python -m unittest tests.test_japanese_review_evaluation tests.test_japanese_layer -v
```

## 标签与计数

计数单位为 `(case ID, source key, target sense ID)`，即一个来源到一个目标义项的候选边。同一词条的不同来源属于不同边，歧义的两个候选也分别计数。

每个来源和每个目标义项的组合必须显式标为 `positive`、`negative` 或 `unassessed`。缺失标签、重复标签、未知目标 ID 和矛盾的歧义组都会被拒绝。投影中没有可判断释义的义项保留为 `unassessed`，不会因为内容为空而自动记为负例。

| 字段 | 精确定义 |
| --- | --- |
| `truePositive` / TP | 实际输出为候选，且标为 `positive` 的边。 |
| `falsePositive` / FP | 实际输出为候选，但标为 `negative` 的边。 |
| `falseNegative` / FN | 标为 `positive`，实际没有输出为候选的边；包括有意保守拒绝的语义相关关系。 |
| `trueNegative` | 标为 `negative`，实际没有输出为候选的边；**不表示来源记录一定消失**。 |
| `unassessedPredictions` | 实际输出为候选，但语义标签未判定的边；单独报告，排除在 precision 的分母之外。 |
| precision | `TP / (TP + FP)`，报告 numerator、denominator、value。 |
| recall | `TP / (TP + FN)`，报告 numerator、denominator、value。 |
| 分母为 0 | value 为 `null`，不会当作满分。 |

来源参考与语义候选分开计算：

- `retainedSourceFalseNegatives`：遗漏的正边所对应来源记录仍保留，可能为 reference 或其他义项的 candidate。
- `referenceOnlyFalseNegatives`：遗漏的正边所对应来源仅作为 reference 保留。
- `negativeEdgesRetainedAsReference`：已判为负边，其来源仍作为 reference 保留。这是按边计数，不是不同来源数，也不能解释为 reference 已通过语义审校。

因此，“同音来源未成为错误候选”与“同音来源完全未显示”是不同结论。该评估明确保留这个区别。

## 歧义与契约

只有显式标为正例的两个或更多义项才构成预期歧义组。报告分别计数：全部候选保留、只保留部分、仅保留 reference、整个来源缺失、候选中没有预期目标，以及强行指派胜者。`preservedGroups` 要求全部预期目标还在候选集合中；额外错误候选仍会计入 FP，不因保留了歧义而免除。

“仅保留 reference”不算候选歧义已经保留，但也不会被误称为自动选中了某一义项。匹配结果应始终为 unreviewed，不能因为一个候选分数较高或只剩一个候选，就变成已审校对齐。

合成层另有 `contractPassed`，检查实际来源状态、实际配对、候选 ID、完整 shared-gloss 集合和未审核边界。它覆盖：

- 表记与读音的精确成对匹配、NFKC/假名归一，以及禁止交叉组合出虚构配对。
- 不匹配读音、词性和不支持词性的拒绝，目标词性继承。
- `stagk`、`stagr`、两者交集，以及限制使用实际存储字符串而非归一别名。
- 来源覆盖多个配对范围时不能借用其中一个狭义目标的范围。
- 仅使用完整英文 gloss 集合交集；不把单词重合、冠词删除或英文定义拆词当作匹配依据。
- 无英文证据、仅其他语言释义、相关语义但完整 gloss 不相同的保守漏配。
- 多来源独立保留、真实候选结构下多个目标同时存在，不强行选胜者。

有些合成 case **预期**正边被保守漏掉，因此契约全部通过与 recall 小于 100% 可以同时成立。不能为了提高分数修改 matcher 去迎合 fixture。

## 首次固定集执行结果

以下为 fixture `8cd9a2a2c7fcea61410538694160482f4aaa20eaffc8996a93fa7af46b59bddc` 的真实执行汇总。公开词库版本为 `bfb0f1beb92031841665`，快照为 `18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66`。这些数值是该有目的示例集的结果，**不表示全词库精度**。

| 指标 | 合成契约 | 公开来源 AI 语义评估 |
| --- | ---: | ---: |
| Case | 29 | 28 |
| TP | 16 | 18 |
| FP | 0 | 2 |
| FN | 6 | 8 |
| precision | 16 / 16 = 100% | 18 / 20 = 90% |
| recall | 16 / 22 ≈ 72.73% | 18 / 26 ≈ 69.23% |
| 未判定边 / 未判定候选 | 0 / 0 | 275 / 0 |
| 仅作为 reference 保留的漏配正边 | 6 | 8 |
| 歧义组：全候选保留 / 仅 reference | 2 / 0 | 1 / 1 |
| 强行指派胜者 | 0 | 0 |
| 人工基准 | 0 | 0 |

合成契约为 29 / 29 通过。公开层保留两个不能被英文全文相等掩盖的误配：`public-1319180-01` 的来源属于船首语境，误碰到植物茎义；`public-1437720-01` 的来源属于免职语境，误碰到移除物件的目标义项。这是 AI 辅助判断，仍需独立人工复核；评估没有把它们自动升级成审核结论，也没有据此改动词库。

公开层八条漏配边全部仍作为来源参考保留。原因包括英文附加限定词、冠词/不定式措辞、不同完整表达，及没有英文 gloss。这里的规则有意保守：**语义相关不保证完整 gloss 交集存在**。其中一组实际双候选被完整保留，另一组有两个语义上可能的目标，但因英文证据缺失仅保留参考；两者在报告中分别列出。

## 比较后续算法结果

```python
from scripts.japanese_review_evaluation import compare_results

delta = compare_results(baseline_report, current_report)
```

比较要求 fixture ID 和规范 hash 完全一致，拒绝把改变样本、标签、理由或输入指纹后的结果算作算法提升。返回分层计数、precision/recall 和歧义计数的差值，以及候选或来源状态改变的 case ID。比较结果沿用原分母边界，不创造跨分层总分。

如需纠正 AI 标签，应先检查固定来源证据，记录修订理由，改变 fixture 的 revision/hash，再建立新的基线；不要静默覆盖旧结果。第三方数据变更也必须更新相应固定指纹并建立新基准，不能让旧标签无声迁移到新义项。

## 来源及许可

- JMdict：© EDRDG，[来源及项目说明](https://www.edrdg.org/jmdict/j_jmdict.html)，[许可与署名要求](https://www.edrdg.org/edrdg/licence.html)，该公开快照按 CC BY-SA 4.0 提供。
- Japanese WordNet 2.1：[官方分发说明](https://bond-lab.github.io/wnja/jpn/downloads.html)，[Japanese WordNet License](https://bond-lab.github.io/wnja/license.txt)。来源身份、版本和完整原文保留在外部固定档案中。
- OMW English Wordnet 2.0：[固定发布](https://github.com/omwn/omw-data/releases/tag/v2.0)，[Princeton WordNet 3.0 许可](https://wordnet.princeton.edu/license-and-commercial-use)。英文证据通过唯一 ILI 关联，仍与日文正文分开。
- 基本動詞ハンドブック：[NINJAL 固定数据集](https://doi.org/10.15084/0002000145)，[许可说明](https://repository.ninjal.ac.jp/record/2000145/files/readme_ja.txt)，CC BY-SA 4.0。实际公开语义层尚未对该来源作质量外推。

完整署名和导入边界沿用 [日文来源说明](japanese-sources.md)。代码许可证不会覆盖第三方词典数据。

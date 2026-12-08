# 按需浏览和中文附加资料格式

公开目录继续保留原有 `entries`、`search`、`kana`、`pos`、`levels` 与两个顶层中文 sidecar。新增文件也列入同一份 `catalog-integrity.json`，浏览器读取时校验文件大小和 SHA-256。旧 SDK 可以继续使用原来的文件。

## 浏览索引

manifest 同时包含 `browseIndex: 1` 和 `browseBlockSize: 960` 时，网站使用分页格式。没有这组字段的旧目录继续使用原来的 kana/POS 索引。广告了能力但字段或数据无效时，加载失败并显示错误。

每个 `browse/{scope}-{level}.json` 都是一张计数表，行的顺序严格使用 `scripts/pos_index.py` 的 `POS_KEYS`：

- `scope` 是 `all`、`other` 或五十音组的十进制 Unicode 码点，例如「あ」为 `12354`。
- `level` 是 `all` 或 `N1` 至 `N5`。
- POS 的「全部」在文件中使用 `all`；UI 的空字符串只在调用边界转换。
- 总数不超过 960 的组合使用 `[pos, total, rows]`，包括 `[pos, 0, []]`。
- 更大的组合使用 `[pos, total]`，数据放在 `browse/{scope}-{level}-{pos}-{block}.json`，`block` 从 0 起。

每条数据仍是 `[entryId, form, reading, level]`，顺序和代表表记、读音都来自对应旧索引。全读音组合以旧 `pos/all.json` 为准；某个五十音组以对应旧 kana 文件为准。同一词条在不同读音组中的代表读音可以不同，因此不能拿 `levels/N1.json` 直接代替浏览结果。

网站每页 60 条，960 正好容纳 16 页，每页只需一个外部块。总数从计数表取得，越界页码先按完整总数归位，再计算块号。小组合嵌入计数表，减少完整性清单中的文件数；估算冷启动流量时必须把整张计数表的所有 POS 行一起计入。

## 中文附加资料

manifest 同时包含 `chineseIndex: 1` 和 `chineseBucketCount: 64` 时，网站根据 `entryId % 64` 读取资料桶：

- `chinese/index.json` 固定 64 行，每行是 `[bucket, referenceEntryCount, supplementRowCount, supplementEntryCount]`。
- `chinese/references/{bucket}.json` 包含该桶的参考译文词条。
- `chinese/supplements/{bucket}.json` 包含该桶的补充译文记录。
- 0 至 63 的所有桶都生成，空桶内容为 `[]`。网站可以根据已经校验的计数表跳过空桶。

桶内记录沿用顶层 `chinese-references.json`、`chinese-supplements.json` 的完整结构和原有顺序。候选方法、英文证据、限制、来源指纹和待审校状态都不变。运行时校验桶号、数量、重复项与原有候选证据；义项挂载继续经过现有的中文布局检查。

## 验证与缓存

封存时先校验全部旧文件，再从旧 kana/POS 文件独立重建 48 × 6 × 18 个浏览组合，逐条比较表记、读音、顺序、总数、所有块和文件集合。中文桶逐个与已经验证的完整 sidecar 比较，包含 JSON 类型一致性。扩展路径有固定白名单，归档传输仍受 4,096 个成员及总大小上限约束。

网站缓存键绑定目录根、数据版本和完整性清单哈希。分页计数缓存最多 32 张表且内嵌行不超过 24,000；外部块最多 8 块。中文计数表最多缓存 2 个版本，参考和补充译文分别最多缓存 16 个桶。进行中的相同请求共享 Promise，失败的请求可以重试。

完整构建验收还需从保留的旧文件独立验证新增格式，随后才能在历史文件字节比较中排除这些扩展。性能报告应包含 manifest、完整性清单、整张计数表、所需块、中文索引和桶；gzip 估算与真实浏览器网络耗时分别报告。

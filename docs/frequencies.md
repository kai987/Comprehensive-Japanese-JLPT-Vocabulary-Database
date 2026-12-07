# V1.2 BCCWJ 词频侧库

本地研究使用 BCCWJ frequency list v1.1。不得将原始或派生词频库提交至公开仓库。许可未确认前不公开词频数据。

```sh
python scripts/frequencies.py build data/raw/BCCWJ_frequencylist_luw_ver1_1.zip data/raw/BCCWJ_frequencylist_suw_ver1_1.zip data/processed/frequencies.sqlite --expect-v1-1
python scripts/frequencies.py entry data/processed/frequencies.sqlite data/processed/dictionary.sqlite 1215660
python scripts/frequencies.py lookup data/processed/frequencies.sqlite LUW 間柄 あいだがら
python scripts/frequencies.py coverage data/processed/frequencies.sqlite data/private/coverage-v2.1.csv
python scripts/frequencies.py coverage data/processed/frequencies.sqlite data/private/coverage-v2.1.csv --normalize-form
```

## 数据设计

- sources 保存单位、源文件名、SHA-256、80 字段原始表头、记录数、总词频、身份字段缺失数。
- frequencies 保存每条原始记录的单位、排名、lForm、lemma、POS、subLemma、wType、frequency、pmw、归一化索引；余下 72 列原值保留于 extra_tsv，按 sources.header_json[8:] 解码。主排名、词频和 pmw 以数值保存，非字节级副本。
- LUW/SUW 独立查询，永不相加。行 ID 仅在本次构建有效；多候选全部保留，不自动选定 POS 或义项。
- entry 通过主词典 search_pairs 按表记与读音返回候选；不代表语义已核实。严格回归仅允许原表记和原固定异写清单，读音做 NFKC/假名归一；宽松回归额外归一表记。回归 CSV 为上一轮私有 V2.1 明细，要求 固定ID、词汇原形、读音、同词条异写候选、样本A/B/C 字段。不得替换固定样本。
- 完整性和外键检查通过后才原子替换输出；默认拒绝覆盖；临时库约 1.4 GiB，准备足够磁盘空间。
- 数据来源：国立国語研究所「現代日本語書き言葉均衡コーパス」語彙表（BCCWJ）。https://clrd.ninjal.ac.jp/bccwj/

本次 2,619,857 行实际入库。严格 C 组 LUW 564/579，SUW 543/579；与旧逐词状态完全一致。额外归一化模式分别 566/579、546/579，单独统计。14 条 LUW 身份字段不完整，保留但不得强制匹配。详见 validation/v1.2.json。

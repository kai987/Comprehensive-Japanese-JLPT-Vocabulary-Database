# 日本語総合語彙データベース

**Comprehensive Japanese JLPT Vocabulary Database**

日本語 | [English](docs/README.en.md) | [简体中文](docs/README.zh-CN.md)

[![Version](https://img.shields.io/badge/release-V3.3.0-blue)](web/package.json)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/workflows/ci.yml/badge.svg)](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/workflows/ci.yml)

JLPT N1〜N5・一般日本語に対応した語彙データベースです。日本語・中国語・英語の語義、例文、アクセント、間隔反復学習、他の学習アプリとのデータ連携を提供します。

日本語学習者、教育・研究用途、語彙データを利用する開発者のための独立したデータ基盤として開発しています。

**[オンライン辞書・学習サイトを開く](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)**

## 主な機能

| 機能 | 概要 |
| --- | --- |
| 語彙検索 | 表記・読み・IDおよび[中国語の語義](docs/chinese-search.md)による検索、五十音順・JLPTレベル・品詞による分類 |
| 多言語の語義 | 日本語を優先表示し、中国語・英語に切り替え可能。語義ごとに出典と対応関係を管理 |
| 例文・学習解説 | 語義に対応する例文、日中対訳、用法・類似表現・コロケーション |
| アクセント | UniDic 2025.12 の辞書形アクセント、型番号、拍ごとの高低表示、表記・読みとの対応 |
| 学習・復習 | IndexedDB による学習履歴、FSRS-6 による復習、バックアップ・統合・バージョン移行 |
| データ連携 | バージョン固定の共有SDK、検証済み公開JSONデータ、ローカルAPI |
| データ検証 | 出典とSHA-256による追跡、独立監査、キャッシュ復旧、実データによるブラウザ回帰テスト |

## データの公開状況

[慣用表現の例文レビュー](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/expression-review.html)で、12,019 組の日本語例文と中国語訳の草稿を確認できます。AI 支援による未校閲の資料です。コメントは手元のファイルに保存できます。

**[V3.3.0](docs/v3.3.0.md)** の「テーマ別語彙」で、意味からの検索、使い分けの比較、テーマ別の自己評価ができます。『分類語彙表』の全895分類も独立して参照できます。

**[V3.2.1](docs/v3.2.1.md)** で 12,019 件の日本語例文と 25 問のディクテーションも 96 kbps の morioki 音声になりました。オンライン音声はすべて Cloudflare R2 から配信します。

**[V3.2.0](docs/v3.2.0.md)** では、辞書で選択できる全 237,272 種類の読みを、96 kbps の morioki 音声で再生できます。

**[V3.1.2](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.2)** では自分の録音もお手本と同じ操作で再生できます。通常・低速を選び、再生位置や音量を調整できます。

**[V3.1.1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.1)** では再生、低速再生、音声設定のボタンの高さを 44px に統一しました。再生中のボタンをもう一度押すと停止します。

**[V3.1.0](docs/v3.1.0.md)** では、JLPT 語彙、慣用表現、12,019 件の日本語例文と 25 問のディクテーションを **morioki** の合成音声で再生できます。対象の音声はブラウザーだけで聞けます。

**[V3.0.3](docs/v3.0.3.md)** では辞書、レッスン、聞き取り、ディクテーションの音声を AivisSpeech の **morioki** に統一しました。「音声の設定」からこの端末用の再生ヘルパーを入手できます。音声なしでも読みと原文を確認できます。

**[V3.0.2](docs/v3.0.2.md)** 辞書の該当する語義に、日本語例文と中国語訳を 12,019 組追加しました。AI 支援による未校閲の補足です。[耳に入る](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/?entry=2399890) の二つの意味を比べられます。

**[V3.0.1](docs/v3.0.1.md)** では、大きな単語帳のバックアップと暗号化ファイルの読み込みを高速化しました。復元プレビューでは、競合する記録の詳細を開いたときにだけ表示用のデータを作成します。既存のファイル形式と学習記録はそのまま使えます。

**[V3.0.0](docs/v3.0.0.md)** では、学習記録を暗号化したファイルで別のブラウザーへ手動転送できます。単語帳と個人メモは個別に選択でき、読み込み前に変更と競合を確認できます。アカウント登録、アップロード、自動同期はありません。

**[V2.8.0](docs/v2.8.0.md)** では、辞書や文中の検索からマイ単語帳に保存し、単語や語義ごとにメモを付けて複数のコレクションに整理できます。復習への追加は任意です。個人メモを含むバックアップは明示的に書き出せます。

**[V2.7.0](docs/v2.7.0.md)** では、N5〜N1の辞書と完全版を端末に保存し、オフラインで切り替えられます。辞書ごとに検証、修復、更新、削除ができます。中断したダウンロードも再開できます。

**[V2.6.0](docs/v2.6.0.md)** では[試験練習](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review/exam)で各レベル2セット、合計100問の漢字の読みに挑戦できます。10分の制限時間または時間制限なしを選び、見直しのマーク、解き直し、端末内の履歴を利用できます。結果は練習の正解数です。文脈問題は選択肢の人手による確認がないため、採点対象外です。

**[V2.5.0](docs/v2.5.0.md)** では「復習 → 練習」で、N5〜N1の各5文を使ったディクテーションとシャドーイングができます。ローカルの morioki で再生し、音声が使えないときは原文と仮名、辞書形のアクセントを確認できます。

**[V2.4.0](docs/v2.4.0.md)** では「文から調べる」と項目比較に、語義と表記・読みに対応する補足例文を表示します。辞書の原例文と未審査の補足を区別し、補足例文は語義の順位付けに使いません。

**[V2.3.0](docs/v2.3.0.md)** の「文から調べる」では、選択した語の辞書形と文脈に合う語義の候補を確認できます。関連語の用法と出典付き例文を比較できます。入力した文は端末内で処理します。

**[V2.2.0](docs/v2.2.0.md)** では、「学習」で今日の計画と単語の定着度を確認できます。復習期限、苦手な語、学習途中のレッスンを優先し、目標と最近の復習結果に合わせて新出語の数を調整します。レベルチェックは任意で、回答は保存されません。

**[V2.1.0](docs/v2.1.0.md)** では、全5レベルのレッスン、復習カード、設定をまとめて保存できます。復元前に変更内容を確認でき、辞書更新時には同じ語が同じ順序で並ぶレッスンだけを移行します。

**[V2.0.1](docs/v2.0.1.md)** では、レッスンや練習の読み方問題で、同じ表記の別の正しい読みを誤答の選択肢から除外します。保存済みの学習進捗はそのまま使えます。

**[V2.0.0](docs/v2.0.0.md)** の「レベル別学習」では、N5～N1 の7,777語を読み順に780レッスンで学べます。例文と読み方を確認し、確認テストで間違えた語を復習に追加できます。進捗はオンライン版と保存したレベルで共有され、レベルごとにバックアップできます。

**[V1.19.0](docs/v1.19.0.md)** ではオフライン保存の対象を辞書全体または N5～N1 のうち1つから選べます。検証済みのファイルを更新時に再利用し、対応ブラウザでは圧縮して保存します。新しい辞書の確認が終わるまで、それまでの保存版を使えます。

**[V1.18.0](docs/v1.18.0.md)** では、復習画面から毎日の目標を設定し、直近7日間の想起率と苦手な語を確認できます。N5～N1の読み方・例文・聞き取り・発音練習と、全10問のJLPT対策を追加しました。練習の結果は復習予定に影響しません。

**[V1.17.0](docs/v1.17.0.md)** では中国語訳を30件修正し、検索候補と結果に AI 修正・人手未確認の表示を追加しました。「つなぐ」の金融用語としての用例を日中対訳で補い、アクセントの確認画面では表記と読みが一致する資料の有無で絞り込めます。

**[V1.16.0](docs/v1.16.0.md)** では、英語訳からの逆引き、入力中の候補、簡体字と繁体字の変換、検索履歴、語義別の関連語を利用できます。

**[V1.15.0](docs/v1.15.0.md)** では、中国語の意味から日本語の単語を検索できます。表示言語ごとの例文付き語義数と、編集者向けのオフライン点検ツールも追加しました。以下は2026年12月12日に確認した数値です。データの更新により変動します。

| レベル | 対象語彙数 | 例文のある語義 / 読解可能な語義 | 語義カバー率 |
| --- | ---: | ---: | ---: |
| N1 | 3,054 | 5,387 / 5,390 | 99.94% |
| N2 | 1,737 | 3,232 / 3,240 | 99.75% |
| N3 | 1,648 | 3,901 / 3,916 | 99.62% |
| N4 | 646 | 1,861 / 1,865 | 99.79% |
| N5 | 692 | 2,304 / 2,313 | 99.61% |
| 合計 | 7,777 | 16,685 / 16,724 | 99.77% |

- 対象の7,777語すべてに、少なくとも1件の例文があります。ただし、全語義に例文があるわけではありません。
- 出典・語義対応に疑義のある39語義は未解決のまま保持し、カバー率の分母に含めています。
- UniDicのアクセントは7,152 / 7,777語（約91.96%）に対応しています。欠損625語は推測で補いません。
- 2026年12月10日の補充ではN3〜N5に3,279組、N2「茹でる」に確認済みの歴史的語義に対応する1組の例文を追加しました。
- プロジェクト独自の学習解説・例文にはAI支援と人手による確認状況を明示します。公開時の当該学習レコードは人手確認済み0件です。

JLPTレベルは本プロジェクトの資料・学習用分類に基づくものであり、公式の網羅的なJLPT語彙一覧ではありません。

詳細：[公開記録](validation/sense-examples-n3-n5-20261210-release.json)・[例文補充と検証](docs/sense-example-n3-n5-20261210.md)・[アクセントデータ](docs/pitch-accent.md)

## データ設計

- JMdictの安定した語彙識別子 `ent_seq` を使用します。語義番号・表記番号・読み番号はスナップショット内の識別子として扱い、異なるバージョン間で無条件に同一視しません。
- XML、DTD実体コード、読み・語義の制約、NG形式の既知の相互参照属性を保持します。候補検索ではNFKCと仮名の正規化を利用し、同音異義語や活用形・品詞・語義を根拠なく統合しません。
- 日本語の語義は独立した検証可能な分割データとして公開します。確定していない参照・候補は確定済みの語義とは区別し、対応を強制しません。
- 中国語の原文と修正履歴、原文との対応、学習補充の出典・確認状態を保持します。
- 公開データには完全性マニフェストを付与し、公開可能なデータのみをGitHub Pagesに配信します。学習履歴は辞書本体から分離しています。

詳しくは[データモデル](docs/data-model.md)、[ロードマップ](docs/roadmap.md)、[初期検証](validation/v1.0.json)を参照してください。

## クイックスタート

### 1. ローカル辞書の構築

Python 3.10以上が必要です。リポジトリのルートで実行してください。利用許諾を確認した原資料を `data/raw/`、利用権限のある評価サンプルを `data/private/` に配置します。

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/vocab.py build data/raw/JMdict_NG.gz data/processed/dictionary.sqlite
python scripts/vocab.py stats data/processed/dictionary.sqlite
python scripts/vocab.py lookup data/processed/dictionary.sqlite 間柄 --reading あいだがら
python scripts/vocab.py lookup data/processed/dictionary.sqlite --id 1215660
python scripts/vocab.py coverage data/processed/dictionary.sqlite data/private/sample.csv
```

2026年12月6日の検証済みNG 1.10スナップショットに限り、構築時に `--expected-entries 219410`、カバー率評価時に `--expect-c 578 579` を指定できます。スナップショット更新時は古い件数のアサーションを流用しないでください。

既存DBの上書きは既定で拒否されます。`--replace` を明示した場合、新DBの完全性チェック後にアトミックに置き換えます。学習データは別途保存し、十分な一時ディスク容量を確保してください（当該初期構築例は約374 MiB）。

カバー率評価CSVには `word_id, lemma, reading_hiragana, sample_A, sample_B, sample_C` が必要です。グループフラグは0/1、IDは一意とし、候補の存在と複数候補を区別します。固定サンプルは歴代のJLPT全試験を意味しません。

### 2. 日本語語義・例文データ

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.japanese_sources inspect --directory data/raw/japanese
python scripts/catalog.py export data/processed/dictionary.sqlite data/public \
  --examples data/processed/examples.sqlite --tomoshi data/raw/tomoshi.db \
  --japanese-sources data/raw/japanese
python -m scripts.japanese_review queue data/public data/private/japanese-review.json --kind all --limit 200
```

正式な公開には `scripts.production_build` による完全性検証とsealを使用します。ローカルサービスは同一スナップショットのseal済みディレクトリを `--japanese-catalog` で指定できます。

[日本語語義の保守](docs/japanese-definitions.md)・[レビューのバッチ処理](docs/japanese-review-batches.md)・[固定評価セット](docs/japanese-review-evaluation.md)・[例文統計](docs/examples.md)

### 3. Webフロントエンド

`web/` はReact 19・TypeScript・Viteによるフロントエンドです。CIで使用するNode.js 24を推奨します。

```sh
cd web
npm ci
npm test
npm run build
npm run dev
```

ローカルで実データを利用する際の配置方法と公開制約は[Webの利用ガイド](docs/v1.6-web.md)を参照してください。

## データソースとライセンス

ソースコードは[MIT License](LICENSE)で公開します。第三者の辞書・コーパス・教材にはそれぞれ固有の利用条件があり、コードのライセンスはそれらには適用されません。

| データソース | 用途・参照先 |
| --- | --- |
| JMdict / JMdict examples | EDRDGによる語彙・語義・例文。[公式サイト](https://www.edrdg.org/jmdict/j_jmdict.html)・[原資料](https://ftp.edrdg.org/pub/Nihongo/JMdict_NG.gz)・[ライセンス](https://www.edrdg.org/edrdg/licence.html) |
| Japanese WordNet 2.1 / 基本動詞ハンドブック | 日本語語義の参照・対応候補。[出典・利用条件](docs/japanese-sources.md) |
| Tomoshi | 中国語語義・使用上の補足。[中国語データ](docs/chinese.md) |
| BCCWJ | LUW/SUWの語彙頻度をローカルで利用。[頻度データ](docs/frequencies.md) |
| JEV / Shikken / 試験証拠 | レベル分類と学習優先度の参考。[優先度](docs/priority.md)・[試験証拠](docs/exams.md) |
| UniDic 2025.12 | 辞書形アクセント。固定の抜粋とライセンス表示を保存。[出典・BSD-3-Clause等の詳細](docs/pitch-accent.md) |

利用許諾のない辞書・コーパス・実際の試験問題・非公開研究データをリポジトリへ追加しないでください。第三者データの利用・再配布時は各提供元の条件と必要な帰属表示を確認してください。

## 関連プロジェクト

本データベースを共通の語彙基盤として、以下の学習サービスと連携しています。

| プロジェクト | サービス |
| --- | --- |
| 日本語総合語彙データベース | [辞書・語彙学習](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) |
| Japanese N1 Immersive Sparring Partner | [N1没入型学習](https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/) |
| Japan IT & AI Daily | [IT・AIニュースと日本語学習](https://kai987.github.io/japan-it-ai-daily/) |

[共有SDK](docs/shared-sdk.md)・[共通語彙ID](docs/cross-project-registry.md)・[共有復習](docs/shared-review.md)・[連携検証](docs/cross-project-acceptance.md)

## 開発履歴・技術資料

| バージョン | 主な変更・資料 |
| --- | --- |
| V1.0 | [辞書の基本設計](docs/data-model.md) |
| V1.2 | [BCCWJ語彙頻度](docs/frequencies.md)・[検証](validation/v1.2.json) |
| V1.3 | [JLPT試験証拠](docs/exams.md)・[検証](validation/v1.3.json) |
| V1.4 | [学習優先度](docs/priority.md)・[検証](validation/v1.4.json) |
| V1.5 | [中国語語義と対応](docs/chinese.md)・[検証](validation/v1.5.json)・[AIレビュー記録](docs/chinese-source-review-20261208.md) |
| V1.6 | [検索・学習Web UI](docs/v1.6-web.md) |
| V1.7 | [FSRS-6・学習履歴・データ更新](docs/v1.7-study.md) |
| V1.8〜V1.8.9 | [共有SDK](docs/shared-sdk.md)・[語彙関連付け](docs/lexical-resolution.md) |
| V1.9〜V1.9.3 | [日本語語義](docs/japanese-definitions.md)・[カバー率](docs/japanese-coverage.json)・[公開記録](docs/v1.9.3-release.md)・[学習解説仕様](docs/japanese-learning.md) |
| V1.9.3以降 | [N1例文補充](docs/sense-example-n1-20261209.md)・[N2例文補充](docs/sense-example-n2-20261209.md)・[N3〜N5例文補充](docs/sense-example-n3-n5-20261210.md)・[アクセント](docs/pitch-accent.md) |

2026年12月11日のCI改善では、全9構築シナリオと8回の候補独立監査を維持しつつ、最終組み立て処理を最終ゲートに統合しました。完全CIの実測は20分58秒から15分43秒に短縮されましたが、runnerの待機時間の変動も含みます。固定された高速化率を保証するものではありません。

[CI改善・検証記録](docs/ci-inline-assembly-20261211.md)・[GitHub Actions](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions)

## コントリビューション

誤記・語義・例文・アクセントの問題や改善提案は [Issues](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/issues) にお寄せください。該当語彙の表記・読み・語義番号・出典を添えていただけると確認しやすくなります。出典不明の内容や未確認の語義対応を確定情報として登録しない方針です。

[English](docs/README.en.md) | [简体中文](docs/README.zh-CN.md) | [中国語の開発履歴アーカイブ](docs/README.zh-CN.history.md)

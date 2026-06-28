# IEEE Survey Dashboard

モータドライブ・パワーエレクトロニクス分野の **IEEE Transaction** 論文を効率的にサーベイするための、自動収集・AI要約・管理ダッシュボードシステムです。

## 対象ジャーナル

| ジャーナル | IEEE punumber |
|---|---|
| IEEE Transactions on Industry Applications | 28 |
| IEEE Transactions on Industrial Electronics | 41 |
| IEEE Transactions on Power Electronics | 63 |
| IEEE Transactions on Energy Conversion | 60 |

各ジャーナルの **TOC RSS フィード**（IEEE Xplore 公式）から **最新号のみ** の論文を取得します。RSS の description フィールドに英語アブストラクトが含まれるため、追加のスクレイピングなしでも AI 処理が可能です。必要に応じて IEEE REST API からフルアブストラクト・キーワードを補完します。

## システム構成

```
ieee-survey-dashboard/
├── config.py           # 設定（RSS URL、ジャーナル定義）
├── database.py         # SQLite 操作
├── rss_fetcher.py      # RSS 取得・パース
├── ieee_client.py      # IEEE メタデータ補完
├── ai_processor.py     # Gemini API（翻訳・要約）
├── data_collector.py   # バックエンド収集スクリプト
├── app.py              # Streamlit ダッシュボード
├── requirements.txt
├── papers.db           # 自動生成（初回実行時）
└── README.md
```

## 必要環境

- Python 3.10 以上
- Google AI Studio の API キー（Gemini）
- 利用可能な Gemini モデル（デフォルト: `gemini-2.5-flash`）

## セットアップ

### 1. リポジトリのクローンと依存関係のインストール

```bash
cd ieee-survey-dashboard
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. 環境変数の設定

Google AI Studio（https://aistudio.google.com/apikey）で API キーを取得し、環境変数に設定します。

**Windows (PowerShell):**

```powershell
$env:GEMINI_API_KEY = "your-api-key-here"
# 任意: モデルを変更（デフォルト gemini-2.5-flash）
$env:GEMINI_MODEL = "gemini-2.5-flash"
```

**Windows (永続化 — ユーザー環境変数):**

```powershell
[System.Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "your-api-key-here", "User")
```

**macOS / Linux:**

```bash
export GEMINI_API_KEY="your-api-key-here"
```

`.env` ファイルを使う場合は、プロジェクトルートに作成してください（任意）:

```
GEMINI_API_KEY=your-api-key-here
```

> **Note:** `gemini-1.5-flash` は Google により廃止されており、新規 API キーでは 404 になります。本プロジェクトは `google-genai` SDK と `gemini-2.5-flash` をデフォルトで使用します。利用可能なモデル一覧: https://ai.google.dev/gemini-api/docs/models

## 使い方

### ダッシュボード（推奨）

```bash
streamlit run app.py
```

ブラウザで `http://localhost:8501` が開きます。

#### 画面操作

- **サイドバー「📥 最新号を取得」:** 4つの Transaction それぞれの最新号から論文メタデータを収集
- **詳細画面「🤖 AI要約を生成」:** 選択した論文のみ Gemini で日本語訳・要約を生成（要 `GEMINI_API_KEY`）
- **Transaction フィルター:** TIA / TIE / TPEL / TEC ごとに論文一覧を切り替え
- **ステータス フィルター:** 未読 / 既読 / フラグ
- **左ペイン:** 論文タイトル一覧
- **右ペイン:** 日本語訳 → 英語アブストラクト → AI要約

> **Note:** 論文収集時はメタデータのみ保存されます。AI 処理はダッシュボード上の「AI要約を生成」ボタン、または CLI の `python data_collector.py --ai-paper-id <ID>` で実行してください。

### データ収集（CLI・任意）

コンソールからも実行可能です。

```bash
# メタデータ収集
python data_collector.py

# 特定論文の AI 処理
python data_collector.py --ai-paper-id 1
```

**オプション:**

```bash
# 新規論文の処理件数を制限
python data_collector.py --limit 5

# 特定論文の AI 要約・翻訳（再生成する場合は --force-ai）
python data_collector.py --ai-paper-id 3 --force-ai
```

**定期実行（例: Windows タスクスケジューラ / cron）:**

```bash
# 毎日 9:00 に実行（Linux cron の例）
0 9 * * * cd /path/to/ieee-survey-dashboard && .venv/bin/python data_collector.py >> collector.log 2>&1
```

## データベース

SQLite ファイル `papers.db` がプロジェクトルートに自動作成されます。

| カラム | 説明 |
|---|---|
| url | 論文 URL（重複判定キー） |
| title | タイトル |
| authors | 著者 |
| abstract_en | 英語アブストラクト |
| keywords | キーワード |
| journal | 掲載誌名 |
| volume / issue | 巻・号（最新号） |
| published_date | 公開日 |
| japanese_translation | 日本語訳（全文） |
| japanese_summary | 日本語箇条書き要約 |
| status | unread / read / flag |

## エラーハンドリング

- **RSS 取得失敗:** ジャーナル単位でログ出力し、他のフィードは継続処理
- **Gemini API エラー:** 最大 3 回リトライ（レート制限・一時障害）
- **重複論文:** URL ベースでスキップ
- **管理用エントリ:** 「Table of Contents」「Publication Information」等は自動除外

## ライセンス

MIT License（任意 — 必要に応じて変更してください）

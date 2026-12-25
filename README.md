# contract-automation

架空の契約管理アプリを開発し、その画面操作を自動化する練習用のリポジトリです。

同じ「契約の検索・登録」を、AIによる画面操作、Pythonスクリプト、自作のMCPツールの3方式で実装し、処理速度や安定性を比較します。

最終的には、定型処理を自動化し、例外にはAIと人が協働して対応する、ヒューマンインザループ（HITL）の運用を目指します。

## 目指す運用

```text
契約データ
   ▼
ルールで判定 ── 条件をすべて満たす → 定型：スクリプトで自動入力 → 人が承認 → 登録
   │ 1つでも満たさない
   ▼
例外：AIが修正案と理由を提示 → 人が判断・承認 → 登録
   ▼
対応内容を記録 → 繰り返し発生する例外を抽出 → 人が承認 → 定型のルールに追加
```

- **承認は必ず人が、実行前に行います。** 定型処理でも、人の承認なしに登録・編集・削除を実行しません。実行後の確認で代えることもしません
- 人は、AIやスクリプトが用意した内容を承認するだけでなく、修正や却下もできます
- 定型か例外かは、AIではなくルールで判定します。判定できないものは例外として扱います
- 例外対応の記録をもとに、新たに自動化できる定型処理を見つけます

## 進捗

| フェーズ | 内容 | 使用技術 | ステータス |
|---|---|---|---|
| ① | 練習用アプリの開発 | Python・Flask・SQLite・Docker | 完了 |
| ② | AIによる画面操作 | Playwright MCP | 進行中 |
| ③ | Pythonによる画面操作の自動化 | Playwright for Python | 未着手 |
| ④ | MCPツールの自作 | MCP Python SDK | 未着手 |
| ⑤ | 定型・例外の振り分けと、AIと人の協働による例外対応 | 未定 | 未着手 |
| ⑥ | 例外対応の記録からの定型処理の発見 | 未定 | 未着手 |

①は [実装タスク（T1〜T7）](specs/01-app/tasks.md) に沿って開発しました。

## 前提条件

- Docker Desktop
- Git

②では、次のものも必要です。

- Node.js 20以降
- Google Chrome
- Claude Code（ターミナル版）2.1.295以降。`claude auth login` でログインしておきます
- `PLAYWRIGHT_MCP_` で始まる環境変数を設定していないこと。設定していると、AIが使えるツールや、接続するブラウザが変わることがあります

③以降で必要になるものは、各フェーズの着手時に追記します。

## 起動方法

Docker Desktopを起動し、`compose.yaml` があるリポジトリのルートディレクトリで実行します。初回と依存パッケージの変更時は、次のコマンドでイメージをビルドして起動します。

```text
docker compose up --build
```

2回目以降は `docker compose up` で起動できます。ブラウザで <http://localhost:8000> を開き、「契約一覧」が表示されることを確認します。アクセスできるのはローカル環境のみです。

停止するには、起動したターミナルで `Ctrl + C` を押します。1回で停止が始まらない場合は、もう一度押します。契約データは、停止後も保持されます。

## 主要コマンド

アプリの起動中に、別のターミナルを開き、同じディレクトリで実行します。

| 用途 | コマンド |
|---|---|
| テストの実行 | `docker compose exec app pytest` |
| データの初期化（シードデータ30件に戻す） | `docker compose exec app flask reset-db` |
| シードデータから `data/answers.md` を生成 | `docker compose exec app flask write-answers` |

**`reset-db` を実行すると、それまでに追加・変更・削除した内容は失われます。** 初期状態に戻す場合にのみ実行してください。

②のテストで初期化する場合は、このコマンドではなく、次の章のコマンドを使います。初期化の前に、次の章の確認も行います。

## AIによる画面操作（②）

AIがブラウザで練習用アプリを操作します。**AIがボタンを押す前に、必ず人の許可を求めます。** 仕組みは [設計書](specs/02-ai-browser/design.md) の4章にあります。

### 1. 専用のアプリを起動する

普段のデータを変えないよう、②のテストと測定では、専用のデータベースを使います。リポジトリのルートディレクトリで実行します。

**初めて起動する前に、普段のデータと分かれていることを確認します。** 初期化で、普段のデータやほかの用途のデータを失わないようにするためです。

```text
docker compose config
docker compose -p contract-automation-ai-test config
docker volume ls
```

- 1つ目と2つ目の結果で、`volumes` にある `db` の `name` が異なること。2つ目は `contract-automation-ai-test_db` になります。同じ場合は起動せず、環境変数 `COMPOSE_PROJECT_NAME` と `compose.yaml` の `name` の設定を解除してからやり直します
- 3つ目の一覧に、`contract-automation-ai-test_db` がまだないこと。②の手順で作った覚えがないのに存在する場合は、中身を確認するまで、初期化も削除もしません

確認できたら、次の順に実行します。

| 手順 | コマンド |
|---|---|
| 普段のアプリを停止する（データは残る） | `docker compose stop` |
| 専用のアプリを起動する | `docker compose -p contract-automation-ai-test up -d --build` |
| 専用のデータを初期化する（毎回の実行前） | `docker compose -p contract-automation-ai-test exec app flask reset-db` |

テストや測定がすべて終わったら、専用のアプリを停止します。データは残ります。

```text
docker compose -p contract-automation-ai-test stop
```

**`-p contract-automation-ai-test` を必ず付けてください。** 付けないと、普段のデータが対象になります。

### 2. 作業フォルダを用意する

初回のみ、リポジトリの隣に空のフォルダを作ります。リポジトリのフォルダ名は `contract-automation` のままにします。

```text
mkdir ../contract-automation-ai
```

このフォルダには、自動で作られる `.playwright-mcp` 以外のファイルを置かないでください。

### 3. AIを起動する

作業フォルダに移動してから起動します。

```text
cd ../contract-automation-ai
```

検索・集計用

```text
claude --tools="" --setting-sources project --permission-mode manual --strict-mcp-config --no-chrome --mcp-config ../contract-automation/prompts/mcp.json --settings ../contract-automation/prompts/settings.json
```

登録用

```text
claude --tools="Read,Edit,Write" --add-dir ../contract-automation/data --setting-sources project --permission-mode manual --strict-mcp-config --no-chrome --mcp-config ../contract-automation/prompts/mcp.json --settings ../contract-automation/prompts/settings.json
```

- 初回は、作業フォルダを信頼するかを確認されます。信頼すると、開くURLを確認する仕組み（フック）が動きます。信頼するまでは動きません
- 検索では、検索・集計用のコマンドの末尾に `--append-system-prompt-file ../contract-automation/prompts/search.md` を付けて、手順書を渡します。集計と登録の手順書は、T3以降で作成します
- 終了するには `/exit` と入力します。1回の実行ごとに、新しく起動します

### 4. 許可を求められたら

許可を求める画面の説明は、AIが書いた文章です。**必ずブラウザの画面を見て判断してください。** ブラウザに「登録内容の確認」と表示されているときに許可すると、契約が登録されます。

### フックのテスト

リポジトリのルートディレクトリで実行します。

```text
node --test prompts/check-input.test.mjs
```

## ディレクトリ構成

| パス | 内容 |
|---|---|
| `specs/` | 仕様書（要件定義、設計、テスト設計、実装タスク） |
| `app/` | ① 練習用アプリ |
| `prompts/` | ② AIへの指示手順書と、許可の設定 |
| `automation/` | ③ Pythonの自動操作スクリプト |
| `mcp_server/` | ④ 自作のMCPツール |
| `data/` | 架空のデータと、検証用の正解データ |
| `docs/notes.md` | 得られた知見の記録 |
| `docs/results.md` | 3方式を比較するための、実行結果の記録 |

未作成のディレクトリは、該当フェーズの着手時に作成します。⑤と⑥の配置場所も、着手時に決定します。

## 注意事項

- データはすべて架空です。実在の会社、人、契約の情報は含めません
- 練習用のため、ログイン機能はありません。インターネットには公開しません
- AIに作業を依頼する際のルールは [AGENTS.md](AGENTS.md) に記載しています

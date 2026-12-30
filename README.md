# AI一茶くん 人間選句アプリ

Streamlit の選句画面と非同期ワーカーを管理します。AI選者による長期実験は研究室の haiku_loop で実行します。

[コードの配置と共通ファイルの更新手順](docs/architecture.md)

## ローカルでの確認

Python 3.11 で以下のオフラインテストを実行します。

```powershell
py -3.11 -m pip install -r requirements.txt
py -3.11 -B -m unittest discover -s tests
```

アプリのAPI利用は研究用CLIの予算制御とは別管理です。

## 人間選句アプリのデプロイ手順

1. GitHub の対象リポジトリにアプリとワーカーを配置します。秘密情報と実験出力は除外します。
2. **Supabase（無料枠）** でプロジェクトを作成し、SQL Editor で `supabase/schema.sql` を実行します。
3. **GitHub Actions Secrets** に以下を登録します：
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `OPENAI_API_KEY`（OpenAIモデルを使う場合）
   - `ANTHROPIC_API_KEY`（Anthropicモデルを使う場合）
4. **GitHub Fine-grained PAT** を1つ発行し、対象リポジトリの `Actions: Read and write` 権限を付与します。
5. **Streamlit Community Cloud** で `app.py` を指定してデプロイし、Secrets に `.streamlit/secrets.toml.example` の項目を登録します。
6. 公開URLの末尾に `/?admin=1` を付けてログインし、まずは「模擬データモード（API課金なし）」にチェックを入れて全5組の動作確認を行ってください。問題なければチェックを外して本番試行を作成します。

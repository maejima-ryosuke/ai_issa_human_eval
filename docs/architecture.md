# 変更箇所の探し方

| 変えたいこと | 最初に見るファイル |
|---|---|
| 何回、何セット、どの条件で実験するか | [study.py](../issa/domain/study.py) の PLAN と ARMS |
| 初期方針の生成、主評価A、試行の再開 | [trials.py](../issa/experiments/trials.py) |
| 通常選句、各条件で渡す情報、更新対象 | [study_protocol.py](../issa/application/study_protocol.py) |
| 重複や時系列の集計 | [metrics.py](../issa/domain/metrics.py) |
| 補足評価Bの混合と集計 | [reports.py](../issa/experiments/reports.py) |
| 段階の進行と結果の保存 | [winter_study.py](../issa/experiments/winter_study.py) |
| 年末年始の実験の送信前予約、精算、上限 | [experiment_budget.py](../issa/adapters/experiment_budget.py) |
| 模擬応答、実験の応答キャッシュ | [experiment_client.py](../issa/adapters/experiment_client.py) |
| 人間選句の非同期処理 | [selection_worker.py](../issa/adapters/selection_worker.py) |
| 作句プロンプト | [prompt_builders.py](../issa/application/prompt_builders.py) と [テンプレート](../prompts/) |

## 依存の方向

実験の起動は `tools/`、人間選句の起動は `app.py` と `worker/run_async_step.py` に残す。
研究コードから起動用スクリプトを読み込まない。

- `issa/domain` は標準ライブラリと同じ層だけを使う。採点、実験条件、統計を置く。
- `issa/application` は作句と選句の手順を扱う。モデル呼び出しには [TextGenerator](../issa/application/ports.py) を使う。テンプレートの読み込みには Jinja2 を使う。
- `issa/adapters` はLLM、SQLite、ファイル、Supabaseとの接続を扱う。人間選句のジョブ処理もここにある。
- `issa/experiments` が各層を組み合わせて実験と監査を実行する。
- `issa/legacy` は旧句会とグラフ・Excel出力をまとめたもの。現行実験からは参照しない。旧分析とトークン計測の追加依存は [requirements-analysis.txt](../requirements-analysis.txt) にある。旧句会の季語読み込みには別途 `data/saijiki_kigo.txt` が必要。

モジュール名は小文字とアンダースコアで統一する。旧 `services.*` と `llm.*` を直接読み込む外部スクリプトは移行が必要。例として `services.haiku_generation` は `issa.application.haiku_generation`、`llm.llm_clients` は `issa.adapters.llm_clients` になった。

## 再現性と検証

[依存関係テスト](../tests/test_architecture.py) が静的な import の方向と循環を検査する。実験のコードまたはテンプレートの指紋が変わると、保存済みの実験への追記が止まる。旧結果はそのまま監査し、新規実験には別の出力先を使う。今回の模擬実験の既定値は `long_runs/winter_mock_v3`。台帳を作り直す必要はない。

設計の参考にしたのは [MicrosoftのClean Architecture解説](https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures)、[AWSのポートとアダプターの解説](https://docs.aws.amazon.com/prescriptive-guidance/latest/hexagonal-architectures/overview.html)、[PythonのPEP 8](https://peps.python.org/pep-0008/#package-and-module-names)。ディレクトリ名と分割範囲はこの研究用に決めた。

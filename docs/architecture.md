# 人間選句アプリと研究コードの境界

画面は `app.py`、起動は `worker/run_async_step.py`、Supabaseとの連携は `issa/adapters/selection_worker.py` が担当する。ワーカーのAPI接続・料金、参加者情報、実験の実行状態は共有しない。

共通処理は [shared.lock.json](../shared.lock.json) の12ファイルに限定する。研究側の `issa/application/`、`issa/domain/` の指定ファイルと `prompts/` のテンプレートが更新元。アプリは同期済みの版をローカルで読み込む。実行中の外部リポジトリ参照はない。研究専用の選句・方針更新条件は対象外なので、共通ファイルの一致だけで実験条件の一致は保証されない。

## 管理者が初回に設定すること

1. 研究室の許可を得て、対象の非公開リポジトリだけに Contents と Pull requests の読み取り権限がある fine-grained token を作る。アプリの Actions secret `HAIKU_LOOP_READ_TOKEN` に登録する。トークンをコードやログに書かない。
2. アプリの Settings → Actions → General で Actions によるPR作成を許可する。main への直接反映を防ぐにはブランチ保護でレビューを必須にする。
3. このワークフローを main に統合する。6時間ごとの確認と手動実行が使える。Secret 未設定時は何も転送しない。

## 同期の手順

- 研究室側で公開対象のハッシュ一覧を更新し、`publish-human-app` ラベルを付ける。公開可を明示した最終コミットを別のメンバーが承認した上で main にマージする。
- [同期処理](../tools/sync_shared.py) は最新の公開指定、承認時の版、マージ時の版を照合する。承認者は本人以外の MEMBER、OWNER、COLLABORATOR に限る。レビュー100件以上や差分の不一致は自動処理しない。対象ファイルの増減には別途アプリの許可リストのレビューが必要。
- アプリ側に同期用のブランチとPRを作成する。**ブランチ作成時点で内容が一般公開される。** 研究室での承認前に、全対象の差分に個人情報や機密情報がないことを確認する。
- アプリ側で差分をレビューし、`py -3.11 -B -m unittest discover -s tests` を実行する。問題がなければPRをマージする。自動マージは行わない。同じ公開指定のPRを再作成しない。

参考 [GitHub Actions の認証範囲](https://docs.github.com/en/actions/concepts/security/github_token)・[レビューAPI](https://docs.github.com/en/rest/pulls/reviews)・[ブランチ保護](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)・[AWS のヘキサゴナルアーキテクチャ](https://docs.aws.amazon.com/prescriptive-guidance/latest/hexagonal-architectures/overview.html)

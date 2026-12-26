---
name: issa-ui
description: AI一茶くんのStreamlit選句アプリで参加者画面や実験管理画面の設計、実装、CSS変更、レスポンシブ検証、視覚レビューを行う際に使用する。
---

# 選句UIの変更

1. このファイルから3階層上のリポジトリで DESIGN.md と tokens.json を先に読む。変更対象のページ、操作、維持する研究条件を特定する。
2. app.py の意味構造、layout.css の配置、tokens.json の値を分ける。Streamlit内部のセレクタを変えたら検証対象にも加える。
3. Python 3.11環境で python -m pip install -r requirements-ui.txt を実行。Chromeがなければ python -m playwright install chromium。リポジトリ直下で python tools/ui_review.py --fix を実行する。テーマ同期と検出したレイアウト問題への限定修正を行い、同じ条件で再測定する。
4. .ui-review/report.json と全幅のPNGを開き、デスクトップ1440×900、タブレット820×1180、モバイル390×844で見出し、句、操作、進捗、確認欄、管理指標の位置・階層・視認性を比較する。長文、選択後、確認と戻る操作、最終ボタンも見る。変更した画面が検証対象外なら tools/ui_fixture.py と撮影ケースを追加する。
5. 不具合は原因のCSSか構造を直し再実行。値を散らしたり検査を緩めたりしない。自動修正で直らない場合も画像を確認して手で修正し、最後に --fix なしで再検証。結果と未確認範囲を報告。実験の作成・送信や本番データでの検証は禁止。

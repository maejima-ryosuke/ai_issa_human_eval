# AI一茶くんの画面設計

ページに手を入れる前にこの文書と tokens.json を読む。数値はこのアプリでの採用値。各社の標準値をそのまま移植したものではない。

## 誰が何をするか

参加者は専用リンクからスマホやPCで匿名の40句を読み、特選1句、並選4句を選ぶ。研究者はPCを中心に実験ごとの進捗と結果を扱う。Streamlit の再描画、縦スクロール、片手操作、日本語の長い文字列を前提にする。句順・作者の匿名性・選択制限・同意・下書き・確定・費用の発生条件はデザイン変更で変えない。

## 比較と選択

|体系と公式資料|採用する考え方|このアプリでの境界|
|---|---|---|
|[Material 3](https://m3.material.io/foundations/layout/canonical-examples/overview)・[Canonical layouts](https://developer.android.com/develop/adaptive-apps/guides/canonical-layouts)・[色の役割](https://developer.android.com/develop/ui/compose/designsystems/material3)|主体系。候補を主領域、選択内容を補助領域とする。色は役割で指定し、操作と背景を分ける。|端末ごとの動的な色は使わず、全参加者で採否の表現を揃える。Composeに依存せずStreamlitのキー付きコンテナで構成。|
|[Apple HIG Layout](https://developer.apple.com/design/human-interface-guidelines/layout)・[Typography](https://developer.apple.com/design/human-interface-guidelines/typography)|本文を操作より強くし、ラベルと対応する操作を近づける。文字拡大や安全領域を考慮する。|OS固有のナビゲーションは移植しない。日本語の句は明朝、見出しと操作はゴシック。長い句は折り返して全文を見せる。|
|[Fluent 2 Layout](https://fluent2.microsoft.design/layout)・[Color](https://fluent2.microsoft.design/color)|4px刻みで関連を表す。句と操作は8px、カード間16px、領域間24px。ホバー、押下、フォーカス、選択を分ける。|マウスがない環境でも操作名を常時表示。線幅、文字サイズ、安全領域は4px縛りの対象外。|
|[Carbon 2x Grid](https://www.carbondesignsystem.com/building-blocks/foundations/2x-grid/overview)・[Data table](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines)|管理の集計値は同じ列幅で揃える。実験選択の後に詳細と出力をまとめる。表は見出しと行の高さを揃え、表内だけ横スクロール可。|候補一覧には高密度の表を使わない。案内・待機・完了は読み幅を制限する。|

## トークンと構成

唯一の定義は tokens.json。css は CSS変数、breakpoints はメディアクエリの下限。Streamlitテーマは同じ値から同期する。layout.css の @compact と @wide はレンダリング前に置換する。値を増やす前に既存の役割を確認。

- 本文16px相当、補助14px、句18〜20px、見出し20〜24px。remで利用。本文行高1.6、句1.8。本文と背景は4.5対1以上。強調は深緑、特選は朱、並選は青。状態は文字でも示す。
- 600px未満は外側16px、案内1列、指標2列。600〜959pxは外側24px、案内3列、指標4列。いずれも候補1列と下部の進捗。960px以上で候補と確認欄を約1.8対1に分ける。最大幅1216px、読み幅860px。下部バーの下に最後のボタンを隠さない。
- 内側の面16px、主要な面24px、操作は丸端。影は固定バーのみ。押せる領域は原則48px以上。特選と並選のボタンは同じ大きさ。見直し時も句番号を保つ。選択時のみ音を任意で鳴らし、動きを減らす設定を尊重する。
- 変更時は .agents/skills/issa-ui/SKILL.md の手順で3幅を撮影。文字の欠け、配置、余白、視線の流れを確認。機械検査の合格だけで完了しない。

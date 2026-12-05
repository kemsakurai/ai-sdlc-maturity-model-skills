---
name: advising-ai-sdlc-improvements
description: assessing-ai-sdlc-maturity で凍結した採点結果（assessment-result.json）とチームの文脈プロファイルから、採点を変えずに改善施策の優先順位と進め方を助言する
disable-model-invocation: true
argument-hint: "<assessment-result.json のパス> [<context-profile.json のパス> | プロファイルなし|no-profile]"
---

# AI-SDLC 改善アドバイス

`assessing-ai-sdlc-maturity` が凍結した採点結果（`assessment-result.json`）を入力に、チームの事情（人数・割ける時間・期限・制約・優先したい軸）に合わせて、改善施策の優先順位・依存関係・進め方を助言する。採点はしない。

※ 本文中の相対パス（`references/`・`scripts/`・`templates/`）は本スキルディレクトリを基準とする。

## この助言が守ること

採点と助言を分けるのは、助言の物語が次回の採点のアンカーになる、申告を根拠にスコアを甘く読む、といった事故を防ぐためである。次を必ず守る。

- **採点を変えない**：スコアの再計算・判定基準シートの再解釈・N/A や保留の判断の変更をしない。採点に疑問があれば助言に書かず、「採点への疑問」として最後に列挙し、採点スキルでの再採点を勧める。
- **昇格を断言しない**：「この施策でレベル N になる」とは書かない。書いてよいのは、施策が「どの証拠キーに効くか」と、凍結結果に入っている次のレベルの基準文（原文）まで。
- **文脈は申告だけを正とする**：プロファイルの回答のうち `source: "declared"`（本人の申告）だけを前提にしてよい。推測（`inferred`）や不明（`unknown`）に頼る施策は、`unverified_assumptions` に載せて未確認と明記する。
- **新しいコンテキストで動く**：採点した会話の履歴・レポートの所見を読まない。読むのは `assessment-result.json` と `context-profile.json` だけ（次のレベルの基準文と参照する証拠キーは、結果ファイルに判定基準シートの原文のまま入っている）。

## 手順

### 1. 入力の確認

- `assessment-result.json` の `schema` が `ai-sdlc-assessment-result/1` であること、`criteria_sheet_version` と `basis.criteria_version` の major・minor が同じことを確かめる。違えば助言せず、同じ版で採点し直して凍結し直すよう伝える。
- 採点スキルの記録先（親 Issue・レポート）の文章は読まない。結果ファイルに無い情報が要るときは、本人に尋ねる。
- **完了条件**：結果ファイルの版とハッシュ（`basis.evidence_sha256`、ファイル自体の sha256）を控えている。

### 2. 文脈プロファイルの用意

- 引数でプロファイルが渡されたら読み、`references/questionnaire.md` の項目のうち未回答のものだけを尋ねる。渡されず、`プロファイルなし`（別名：`no-profile`）の指定も無ければ、問診票で尋ねる。
- 質問は `references/questionnaire.md` の順に、**1 回にまとめて**示す。各項目に「分からない」を選べるようにし、答えを推測で埋めない。既存の Issue・ロードマップ等から下書きを作るときは、その欄を `source: "inferred"` にして本人に確かめ、確認できたものだけ `declared` にする。
- 保存先と公開範囲は本人に選んでもらう（`references/questionnaire.md#保存と公開範囲`）。既定では対象リポジトリにも公開の Issue にも書かない。
- `プロファイルなし` のときはプロファイルを作らず、`mode: "no-profile"` で手順 3 に進む。
- **完了条件**：`templates/context-profile.template.json` の形のプロファイルが保存され（またはプロファイルなしと決まり）、その sha256 を控えている。

### 3. 施策を組み立てる

- **候補の出し方**：採点スキルの定型の推奨アクション（最小値を決めている項目 → 次に低い項目 → 1 手で昇格できる項目）を出発点にする。各項目の `next_level.criterion`（次のレベルの基準文、原文）と `reference_keys`（参照する証拠キー）から、何を満たせば証拠が動くかを書く。
- **文脈で並べ替える**：プロファイルの申告（割ける時間・期限・優先したい軸・費用やデータ送信の制約・リスク選好・進行中の施策）に合わせて、順序・まとめ方・見送りを決める。本人が「上げなくてよい」と申告した項目は施策にしない。
- **施策ごとに書くこと**：対象の項目、効く証拠キー、運用実績の閾値（現在 2 以上の項目では必須。集計期間内の実行回数・成功件数・窓内の件数など、証拠キーを含む式）、前提にした回答、規模感、依存する施策、理由。
- **やらない方がよいこと**：存在を示すキーだけが動き運用が伴わない「体裁だけ整う」施策や、申告された制約に反する施策を、理由付きで挙げる（無ければ空）。
- **完了条件**：`references/advice-format.md` の形の `advice.json` ができている。

### 4. 検査

`python3 scripts/check_advice.py --result <assessment-result.json> --advice <advice.json> [--profile <context-profile.json>]` を実行する（Windows で `python3` が無ければ `py -3` か `python`）。

- 終了コード 1（違反あり）なら、`violations` を直して再実行する。警告（`warnings`）は内容を確かめ、意図どおりなら助言に理由を書く。
- **完了条件**：`check_advice.py` が終了コード 0 で終わっている。

### 5. 出力と記録

- `templates/advice.template.md` の見出しを変えずに、`advice.json` から助言の文書を作る。冒頭に「何に対する助言か」（リポジトリ・評価したコミット・評価日・結果ファイルのハッシュ）を書く。
- 記録先は本人に選んでもらう。推奨アクションを Issue にするときは、採点スキルの規約（受け入れ基準は証拠キーで書く、レベル 3 以上には運用実績の閾値を入れる）に従う。
- 助言の文書・`advice.json` のファイル名は `advice-<評価日>.*` にする。採点スキルは `advice-*` を次回採点の根拠にしない。
- **完了条件**：本人が選んだ記録先に、助言の文書と `advice.json`（とプロファイルの保存場所）が記録されている。

---

版は SemVer で、`assessing-ai-sdlc-maturity` と 1 つの番号を共有する。変更履歴：https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/blob/main/CHANGELOG.md

MIT License, Copyright (c) 2026 kemsakurai — https://github.com/kemsakurai/ai-sdlc-maturity-model-skills

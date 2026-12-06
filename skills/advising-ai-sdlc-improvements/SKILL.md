---
name: advising-ai-sdlc-improvements
description: assessing-ai-sdlc-maturity で凍結した採点結果（assessment-result.json）とチームの文脈プロファイルから、採点を変えずに改善施策の優先順位と進め方を助言する
disable-model-invocation: true
argument-hint: "<assessment-result.json のパス> [<context-profile.json のパス> | プロファイルなし|no-profile]"
---

# AI-SDLC 改善アドバイス

`assessing-ai-sdlc-maturity` が凍結した採点結果（`assessment-result.json`）を入力に、チームの事情（人数・割ける時間・期限・制約・優先したい軸）に合わせて、改善施策の優先順位・依存関係・進め方を助言する。採点はしない。

※ 本文中の相対パス（`references/`・`scripts/`・`templates/`）は本スキルディレクトリを基準とする。

助言の骨格は Evidence-Based Management（EBM）の 3 段のゴール・4 つの重要価値領域（KVA）・実験のループに拠る。施策の並べ方は遅延コストと制約理論を参考にした設計上の選択で、`scripts/check_advice.py` が計算する。根拠と限界は `references/theory.md` にあり、「なぜこの順なのか」を聞かれたらそこを示す。

## この助言が守ること

採点と助言を分けるのは、助言の物語が次回の採点のアンカーになる、申告を根拠にスコアを甘く読む、といった事故を防ぐためである。次を必ず守る。

- **採点を変えない**：スコアの再計算・判定基準シートの再解釈・N/A や保留の判断の変更をしない。採点に疑問があれば助言に書かず、「採点への疑問」として最後に列挙し、採点スキルでの再採点を勧める。
- **昇格を断言しない**：「この施策でレベル N になる」「G が 3 に上がる」とは書かない。書いてよいのは、施策が「どの証拠キーに効くか」、成功の判定、凍結結果に入っている次のレベルの基準文（原文）まで。目指す状態（`item_targets`）は本人の意図として扱い、目標の数値にしない。
- **文脈は申告だけを正とする**：プロファイルの回答のうち `source: "declared"`（本人の申告）だけを前提にしてよい。推測（`inferred`）や不明（`unknown`）に頼る施策は、`unverified_assumptions` に載せて未確認と明記する。
- **採点の物語から離れて動く**：採点の会話の履歴、採点の所見（レポート・親 Issue のコメント）、証拠 JSON は読まない。採点について読むのは、`assessment-result.json`・`context-profile.json`・前回の `advice.json` だけにする（次のレベルの基準文・参照する証拠キー・その現在の値は、結果ファイルにすべて入っている）。
- **施策は現状に根ざす**：対象リポジトリの**いまの状態**（ワークフロー・スクリプト・Issue とラベル・手順書）は読んでよい。施策を具体的にするために読むもので、範囲は候補の項目の基準文と参照する証拠キーに関わるものに限る。読んで見つけた事実（例：自動起票される障害 Issue の本文が空になる）は、施策の `hypothesis` に出どころ（ファイルのパス・Issue 番号）と一緒に書く。スコアの妥当性の判断には使わない。

## 手順

### 1. 入力の確認

- `assessment-result.json` の `schema` が `ai-sdlc-assessment-result/1` であること、`criteria_sheet_version` と `basis.criteria_version` の major・minor が同じことを確かめる。違えば助言せず、同じ版で採点し直して凍結し直すよう伝える。
- 採点スキルの記録先（親 Issue・レポート）の文章は読まない。結果ファイルに無い情報が要るときは、本人に尋ねる。
- 前回の助言（`advice-<前回の評価日>.json`）があるか本人に尋ね、あれば手順 3 で前回の施策の結果を記録する。
- **完了条件**：結果ファイルの版とハッシュ（`basis.evidence_sha256`、ファイル自体の sha256）を控え、前回の助言の有無が分かっている。

### 2. 文脈プロファイルの用意

- 引数でプロファイルが渡されたら読み、`references/questionnaire.md` の項目のうち未回答のものだけを尋ねる。渡されず、`プロファイルなし`（別名：`no-profile`）の指定も無ければ、問診票で尋ねる。
- 尋ねる前に `python3 scripts/check_advice.py --result <assessment-result.json> --show-items` で項目の表を出し、問診の冒頭に表として示す（記号・名前・現在の点・全体の最小値の印・次のレベルの基準文）。項目を記号でしか示さないと、本人は `item_targets` や `observed_problems` に答えられない。
- 質問は `references/questionnaire.md` の順に、**1 回にまとめて**示す。各項目に「分からない」を選べるようにし、答えを推測で埋めない。既存の Issue・ロードマップ等から下書きを作るときは、その欄を `source: "inferred"` にして本人に確かめ、確認できたものだけ `declared` にする。
- 保存先と公開範囲は本人に選んでもらう（`references/questionnaire.md#保存と公開範囲`）。既定では対象リポジトリにも公開の Issue にも書かない。
- `プロファイルなし` のときはプロファイルを作らず、`mode: "no-profile"` で手順 3 に進む。
- **完了条件**：`templates/context-profile.template.json` の形のプロファイルが保存され（またはプロファイルなしと決まり）、その sha256 を控えている。

### 3. 施策を組み立てる

- **前回の施策の結果**（前回の助言があるとき）：前回の施策ごとに、実施したかを本人に確かめ、前回の成功の判定を今回の凍結結果の証拠で判定して `followup` に書く。未達なら、仮説を直すか・やめるか・続けるかを本人と決める（`references/advice-format.md` の「前回の施策の結果」）。
- **候補の項目を出す**：施策を書く前に `python3 scripts/check_advice.py --result <assessment-result.json> --advice advice-<評価日>.json [--profile <context-profile.json>] --init` を実行する。ハッシュを埋めた施策が空の `advice.json` が書き出され、出力の `candidates`（候補の項目・遅延コストの代理値・その理由・`current_values`）が得られる。施策の対象は候補の項目だけにする。
- **施策を組み立てる**：候補の項目の `next_level.criterion`（次のレベルの基準文、原文）と `reference_keys`（参照する証拠キー）から、何を満たせば証拠が動くかを考え、戦略的ゴールに結びつけて施策にする。申告された制約（費用・データ送信・リスク選好・進行中の施策・外の判断）に反する施策は作らない。
- **施策ごとに書くこと**：対象の項目と KVA、仮説、効く証拠キー、成功の判定（施策を始める前に決める。現在 2 以上の項目では運用実績で書く。閾値は `current_values` の現在の値からの増分で書く）、悪化を見張る指標と中止の条件、決める人（チームか外か、外なら役割）、前提にした回答、規模、依存する施策、理由。
- **並べる**：検査の出力の `ranking`（遅延コストの代理値 ÷ 規模）の高い順に並べる。依存先は前に置いてよい。同点なら、後の施策が依存する数（`dependents`）、次に遅延コストの代理値の大きい方を先にする。順序を変えたいときは、計算を曲げずに、依存関係（`depends_on`）か規模の見直しで表す。
- **やらない方がよいこと**：存在を示すキーだけが動き運用が伴わない「体裁だけ整う」施策や、申告された制約に反する施策を、理由付きで挙げる（無ければ空）。
- **完了条件**：`references/advice-format.md` の形の `advice.json` ができている。

### 4. 検査

`python3 scripts/check_advice.py --result <assessment-result.json> --advice <advice.json> [--profile <context-profile.json>] [--previous-advice <前回の advice.json>]` を実行する（Windows で `python3` が無ければ `py -3` か `python`）。

- 終了コード 1（違反あり）なら、`violations` を直して再実行する。警告（`warnings`）は内容を確かめ、意図どおりなら助言に理由を書く。閾値の無い成功の判定（`success-threshold`）と同点の並び（`order-tie`）の警告は、原則として直す。規模の合計が使える時間を超える警告（`capacity`）が出たら、施策を減らすか、次回以降に回す施策を本人と決める。
- **完了条件**：`check_advice.py` が終了コード 0 で終わっている。

### 5. 出力と記録

- `templates/advice.template.md` の見出しを変えずに、`advice.json` と検査の出力（`candidates`・`ranking`）から助言の文書を作る。冒頭に「何に対する助言か」（リポジトリ・評価したコミット・評価日・結果ファイルのハッシュ・戦略的ゴール）を書く。
- 記録先は本人に選んでもらう。施策を Issue にするときは `templates/action-issue.template.md` の見出しで書く。`decider` が `external` の施策は、判断する役割の人に何を承認してほしいかを Issue に書く。
- Issue はプロファイルより公開範囲が広いことが多い。プロファイルから決めた閾値（予算の割合・使える時間など）は、絶対値か比率だけで書き、元の予算・人数・時間を逆算できる形にしない。
- 助言の文書・`advice.json` のファイル名は `advice-<評価日>.*` にする。採点スキルは `advice-*` を次回採点の根拠にしない。
- **完了条件**：本人が選んだ記録先に、助言の文書と `advice.json`（とプロファイルの保存場所）が記録されている。

---

版は SemVer で、`assessing-ai-sdlc-maturity` と 1 つの番号を共有する。変更履歴：https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/blob/main/CHANGELOG.md

MIT License, Copyright (c) 2026 kemsakurai — https://github.com/kemsakurai/ai-sdlc-maturity-model-skills

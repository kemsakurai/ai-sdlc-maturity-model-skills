<!--
  施策を 1 件の Issue にするときの雛形（advising-ai-sdlc-improvements の手順 5）。見出しは変えない。{{...}} を埋め、該当が無い節は「なし」と書く。
  内容は advice.json の施策 1 件から転記する。スコア・レベルの変更や「レベル N になる」という断言は書かない。
  プロファイルの中身（人数・予算・使える時間・制約の文言）は書かない。プロファイルから決めた閾値は、絶対値か比率だけで書き、元の値を逆算できる形にしない。
  MIT License, Copyright (c) 2026 kemsakurai — https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
-->
## 背景

AI-SDLC 成熟度評価（{{basis.assessed_at}}、{{assessment-result.json のパス}}）に対する改善アドバイスの施策 {{id}}。対象は項目 {{target_items}}（{{項目名}}）。

{{hypothesis。リポジトリの現状から見つけた事実は、出どころ（ファイルのパス・Issue 番号）と一緒に書く}}

{{target_items}} の次のレベルの基準文は「{{next_level.criterion（原文のまま）}}」。

{{depends_on があれば「前提：#<依存先の Issue>」。GitHub の依存関係（blocked by）も設定する}}

## やること

- {{施策の中身を、着手できる粒度で}}

## 受け入れ基準

- [ ] {{施策が入ったことを確かめる手順（検証用の起票・PR 等）}}
- [ ] 成功の判定（次の評価時に確認）：{{success_measure}}

## 中止の条件

- {{guardrail.stop_condition}}（見張る指標：{{guardrail.measure}}）

## 決める人

{{decider が team なら「チーム」。external なら、判断する役割と、何を承認してほしいか}}

## 範囲外

- {{avoid のうちこの施策に関わるもの、後続の施策に回すもの}}

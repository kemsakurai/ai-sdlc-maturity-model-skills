<!--
  AI-SDLC 改善アドバイスの雛形（advising-ai-sdlc-improvements）。見出しは変えない。{{...}} を埋め、該当が無い節は「なし」と書く。
  内容は advice.json から転記する。スコア・レベルの変更や「レベル N になる」という断言は書かない。
  MIT License, Copyright (c) 2026 kemsakurai — https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
-->
# AI-SDLC 改善アドバイス：{{リポジトリ}}（{{評価日}} の採点に対する助言）

## 何に対する助言か

| 項目 | 値 |
| --- | --- |
| 採点結果 | {{assessment-result.json のパス}}（sha256: {{先頭 12 文字}}） |
| 評価したコミット・評価日 | {{basis.head_sha の先頭 7 文字}}・{{basis.assessed_at}}（判定基準シート {{criteria_version}}） |
| 文脈プロファイル | {{保存場所。プロファイルなしなら「なし（規模の小さい順・最小値の項目から並べただけ）」}} |
| 未確認の前提 | {{unverified_assumptions。無ければ「なし」}} |

この助言は採点を変えません。スコアは上の採点結果のとおりです。

## 施策（実施順）

| # | 施策 | 対象 | 効く証拠キー | 運用実績の閾値 | 規模 | 依存 | 前提 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| {{id}} | {{title}} | {{target_items}} | {{evidence_keys}} | {{operational_threshold}} | {{size}} | {{depends_on}} | {{assumptions}} |

{{施策ごとの理由（rationale）。次のレベルの基準文は原文のまま引用する}}

## やらない方がよいこと

| こと | 対象 | 理由 |
| --- | --- | --- |
| {{title}} | {{target_items}} | {{reason}} |

## 採点への疑問

{{scoring_questions。無ければ「なし」。ここに書いた点は採点スキルで再採点して確かめる}}

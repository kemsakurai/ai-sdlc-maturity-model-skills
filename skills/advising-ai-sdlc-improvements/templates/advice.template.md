<!--
  AI-SDLC 改善アドバイスの雛形（advising-ai-sdlc-improvements）。見出しは変えない。{{...}} を埋め、該当が無い節は「なし」と書く。
  内容は advice.json と check_advice.py の出力（candidates・ranking）から転記する。スコア・レベルの変更や「レベル N になる」という断言は書かない。
  MIT License, Copyright (c) 2026 kemsakurai — https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
-->
# AI-SDLC 改善アドバイス：{{リポジトリ}}（{{評価日}} の採点に対する助言）

## 何に対する助言か

| 項目 | 値 |
| --- | --- |
| 採点結果 | {{assessment-result.json のパス}}（sha256: {{先頭 12 文字}}） |
| 評価したコミット・評価日 | {{basis.head_sha の先頭 7 文字}}・{{basis.assessed_at}}（判定基準シート {{criteria_version}}） |
| 文脈プロファイル | {{保存場所。プロファイルなしなら「なし（全体の最小値の項目への小さな一手だけ）」}} |
| 戦略的ゴール | {{strategic_goal。未回答なら「未回答」}} |
| 良くしたい KVA・目指す状態 | {{focus_kva}}・{{item_targets（意図として申告されたもの）}} |
| 未確認の前提 | {{unverified_assumptions。無ければ「なし」}} |

この助言は採点を変えません。スコアは上の採点結果のとおりです。施策の成否は、レベルではなく各施策の「成功の判定」で確かめます。

## 前回の施策の結果

{{followup。前回の助言が無ければ「なし（初回）」}}

| # | 施策 | 実施 | 判定 | 根拠（今回の証拠） | 次の手 |
| --- | --- | --- | --- | --- | --- |
| {{action_id}} | {{前回の title}} | {{adopted}} | {{result}} | {{evidence}} | {{next}} |

## 施策（実施順）

順序は、遅延コストの代理値 ÷ 規模で計算しています（考え方と限界は `references/theory.md`）。

| # | 施策 | 対象・KVA | 優先度（代理値 / 規模） | 決める人 | 依存 | 前提 |
| --- | --- | --- | --- | --- | --- | --- |
| {{id}} | {{title}} | {{target_items}}・{{kva}} | {{priority}}（{{cost_of_delay}} / {{size}}） | {{decider。external なら decider_note}} | {{depends_on}} | {{assumptions}} |

### {{id}}. {{title}}

- **仮説**：{{hypothesis}}
- **成功の判定**：{{success_measure}}（効く証拠キー：{{evidence_keys}}）
- **悪化を見張る指標・中止の条件**：{{guardrail.measure}}・{{guardrail.stop_condition}}
- **理由**：{{rationale。次のレベルの基準文は原文のまま引用する}}

## やらない方がよいこと

| こと | 対象 | 理由 |
| --- | --- | --- |
| {{title}} | {{target_items}} | {{reason}} |

## 採点への疑問

{{scoring_questions。無ければ「なし」。ここに書いた点は採点スキルで再採点して確かめる}}

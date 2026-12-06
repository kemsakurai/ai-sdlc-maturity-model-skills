# advice.json の形

`SKILL.md` の手順 3〜5 で使う。`scripts/check_advice.py` はこの形を前提に検査し、施策の優先度を計算する。各欄の理論上の位置づけは `theory.md` にある。

```json
{
  "schema": "ai-sdlc-advice/1",
  "basis": {
    "result_sha256": "<assessment-result.json ファイルの sha256>",
    "evidence_sha256": "<assessment-result.json の basis.evidence_sha256 と同じ値>",
    "profile_sha256": "<context-profile.json ファイルの sha256。プロファイルなしのときは null>"
  },
  "mode": "profile",
  "actions": [
    {
      "id": "1",
      "title": "障害の Issue に、AI がログを要約し対応手順を書く仕組みを入れる",
      "target_items": ["G"],
      "kva": ["A2I"],
      "hypothesis": "障害の起票時に AI の要約を付ければ、要約付きの障害記録が窓内に溜まり、対応の手戻りが減る",
      "evidence_keys": ["g.incident_labeled_issues_count", "g.monitoring_configured"],
      "success_measure": "g.incident_labeled_issues_count >= 3（次回評価までの窓内に、自動起票された記録が 3 件以上）",
      "guardrail": {"measure": "CI の月間実行時間", "stop_condition": "無料枠の 8 割を超えたら自動要約を止める"},
      "decider": "external",
      "decider_note": "CI の予算はインフラ担当の承認が要る",
      "assumptions": ["production_users", "cost_constraints"],
      "size": "S",
      "depends_on": [],
      "rationale": "戦略的ゴール「リリース後の不具合を減らしたい」に対し、G の次のレベルの基準文は「AI がログ/イベントを要約し、対応手順を提示する」。現在の証拠では…"
    }
  ],
  "avoid": [
    {"title": "監視ツールの設定ファイルだけを追加する", "target_items": ["G"], "reason": "g.monitoring_configured だけが動き、運用実績が伴わない"}
  ],
  "followup": [],
  "unverified_assumptions": [],
  "scoring_questions": []
}
```

| 欄 | 内容 |
| --- | --- |
| `basis` | 何に対する助言か。`check_advice.py` がハッシュの一致を確かめる |
| `mode` | `profile`（プロファイルあり）か `no-profile`。`no-profile` では `assumptions` を使えず、全体の最小値の項目だけを対象にする |
| `actions` | 施策。**優先度の高い順**に並べる（優先度は `check_advice.py` の出力の `ranking`。依存先を前に置くのは可。同点は `dependents`、次に `cost_of_delay` の大きい方を先に） |
| `actions[].target_items` | 対象の項目（A〜P）。候補の項目（`check_advice.py` の出力の `candidates`）だけ |
| `actions[].kva` | 施策が効く KVA（`CV`・`UV`・`T2M`・`A2I`）。対象項目の KVA（`kva-map.json`）と重なること |
| `actions[].hypothesis` | 仮説。何を変えると、どの証拠がどう動き、戦略的ゴールにどうつながると考えるか |
| `actions[].evidence_keys` | 施策で動く証拠キー（証拠 JSON に実在するもの）。対象項目の `reference_keys` を少なくとも 1 つ含めるのが原則 |
| `actions[].success_measure` | 成功の判定。実在する証拠キーを含む式で、施策を始める前に決める。現在 2 以上の項目では、存在ではなく運用実績（窓内の実行回数・件数）で書く。閾値（数値か比較の式）は、`check_advice.py` の出力の `candidates.<項目>.current_values`（凍結時の値）から決める。閾値が無いと警告（`success-threshold`）になる |
| `actions[].guardrail` | 悪化を見張る指標（`measure`）と中止の条件（`stop_condition`）。証拠キーでなくてよい |
| `actions[].decider` | `team`（チームで決められる）か `external`（外の判断が要る）。`external` なら `decider_note` に誰（役割）の判断かを書く |
| `actions[].assumptions` | 前提にした回答の id（`questionnaire.md`）。申告（`declared`）でない回答は `unverified_assumptions` にも載せる |
| `actions[].size` | 規模。`S`（チーム合計 4 時間以内）・`M`（16 時間以内）・`L`（40 時間以内） |
| `actions[].depends_on` | 先に済ませるべき施策の `id` |
| `avoid` | やらない方がよいこと。無ければ空配列（欄は必須） |
| `followup` | 前回の助言の施策ごとの結果。前回の `advice.json` があるときは必須（下記） |
| `unverified_assumptions` | 本人の確認が取れていない前提の id |
| `scoring_questions` | 採点への疑問（助言では採点を変えないので、ここに書いて採点スキルでの再採点を勧める） |

## 前回の施策の結果（followup）

前回の `advice.json` を `--previous-advice` で渡したら、前回の施策すべてについて書く。

```json
{"action_id": "1", "adopted": "yes", "result": "met", "evidence": "g.incident_labeled_issues_count = 4", "next": "continue"}
```

- `adopted`：`yes`（実施した）・`partial`（一部）・`no`（実施しなかった）。本人に確かめる
- `result`：今回の凍結結果の証拠で、前回の `success_measure` を判定する。`met`・`not_met`・`unknown`（証拠が取れない）。`met`・`not_met` なら `evidence` に今回の証拠キーと値を書く
- `next`：`not_met` なら必須。`revise`（仮説を直して今回の施策に入れる）・`stop`（やめる）・`continue`（続ける）

## 書いてはいけないもの

`score`・`scores`・`level`・`new_score`・`expected_level`・`target_level` という名前の欄。「レベル N になる」「G が 3 に上がる」「will reach level N」のような昇格の断言。

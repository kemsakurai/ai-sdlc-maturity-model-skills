# advice.json の形

`SKILL.md` の手順 3〜5 で使う。`scripts/check_advice.py` はこの形を前提に検査する。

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
      "evidence_keys": ["g.incident_labeled_issues_count", "g.monitoring_configured"],
      "operational_threshold": "g.incident_labeled_issues_count >= 1（次回評価までの窓内に、自動起票された記録が 1 件以上）",
      "assumptions": ["production_users", "cost_constraints"],
      "size": "S",
      "depends_on": [],
      "rationale": "G の次のレベルの基準文は「AI がログ/イベントを要約し、対応手順を提示する」。現在の証拠では…"
    }
  ],
  "avoid": [
    {"title": "監視ツールの設定ファイルだけを追加する", "target_items": ["G"], "reason": "g.monitoring_configured だけが動き、運用実績が伴わない"}
  ],
  "unverified_assumptions": [],
  "scoring_questions": []
}
```

| 欄 | 内容 |
| --- | --- |
| `basis` | 何に対する助言か。`check_advice.py` がハッシュの一致を確かめる |
| `mode` | `profile`（プロファイルあり）か `no-profile`。`no-profile` では `assumptions` を使えず、規模の小さい順・最小値の項目から並べるだけにする |
| `actions[].target_items` | 対象の項目（A〜P）。採点済み（`status: "scored"`）の項目だけ。本人が「上げなくてよい」と申告した項目は置けない |
| `actions[].evidence_keys` | 施策で動く証拠キー（証拠 JSON に実在するもの）。対象項目の `reference_keys` を少なくとも 1 つ含めるのが原則 |
| `actions[].operational_threshold` | 運用実績の閾値。対象項目の現在のスコアが 2 以上なら必須で、実在する証拠キーを含む式にする |
| `actions[].assumptions` | 前提にした回答の id（`references/questionnaire.md`）。申告（`declared`）でない回答は `unverified_assumptions` にも載せる |
| `actions[].size` | 規模感（`S`・`M`・`L`）。割ける時間との照合に使う |
| `actions[].depends_on` | 先に済ませるべき施策の `id` |
| `avoid` | やらない方がよいこと。無ければ空配列（欄は必須） |
| `unverified_assumptions` | 本人の確認が取れていない前提の id |
| `scoring_questions` | 採点への疑問（助言では採点を変えないので、ここに書いて採点スキルでの再採点を勧める） |

書いてはいけないもの：`score`・`scores`・`level`・`new_score`・`expected_level`・`target_level` という名前の欄、「レベル N になる」「will reach level N」のような昇格の断言。

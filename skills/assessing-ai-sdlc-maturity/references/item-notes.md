# スコアファイルと項目ごとの補足ファイルの書式

採点結果は 2 つのファイルに分けて書く。`scripts/verify_assessment.py`（検算）と `scripts/freeze_result.py`（凍結）は同じファイルを読む。

## スコアファイル（scores.json）

A〜P の 16 項目すべてに次のどれかを書く。項目を省略してはいけない（省略は保留とみなさず、エラーになる）。

| 値 | 意味 | 集計での扱い |
| --- | --- | --- |
| `-1`〜`5` の整数 | 採点した | 集計に入れる。`0` は「未達」で、ほかの値と同じように最小値・中央値に入る |
| `"N/A"` | 適用不能（`criteria.md` の N/A 注記） | 集計から外し、`na_items` に並べる |
| `null` | 保留（証拠が未取得で、別の証拠でも判定できない） | 集計から外し、`pending_items` に並べる |

保留を `"N/A"` や `0` に置き換えない。「適用できない」「満たしていない」「まだ確かめられていない」が混ざると、次回の比較も改善アドバイスも誤る。`"PENDING"` のような文字列も受け付けない。

保留があるときの集計（`verify_assessment.py` の出力）：

- `scores.overall.min`・`median` は確定した項目だけから求める。保留の項目が確定すると最小値は下がりうるので、`scores.overall.provisional` が `true` になる。レポートの結論では最小値に「暫定」と添え、保留の項目と理由を併記する。
- 軸ごとにも `pending_items` と `provisional` を出す。確定した項目が 0 件の軸は、保留を 1 つでも含めば `min`・`median` が `null`（未確定）、すべて N/A なら `"N/A"`（適用不能）で、両者を区別する。レポートでは `null` を「未確定」と書く。
- 確定した項目が全体で 0 件でも、保留が 1 つでもあればエラーにしない（全体の `min`・`median` は `null` で、レポートの結論には「未確定」と書く）。全項目が N/A のときだけエラーにする。

## 項目ごとの補足ファイル（items.json）

項目記号をキーにしたオブジェクト。書く必要のない項目は省略してよい。

```json
{
  "F": {
    "evidence_keys": ["f.deploy_runs"],
    "operational_evidence": [
      {"type": "gh_run_list", "ref": "deploy.yml", "conclusions": {"success": 41, "failure": 3, "skipped": 2}}
    ]
  },
  "L": {
    "operational_evidence": [{"type": "evidence_key", "ref": "l.ai_pr_stats_window"}],
    "qualitative": {
      "source": "PR #120・#131 のレビュー履歴",
      "period": "集計期間内（2026-09-01〜2026-11-30）",
      "judgement": "AI の指摘と人の承認が別のコメントとして識別できる"
    }
  },
  "G": {"external": "問いかけ未実施"},
  "H": {"pending_reason": "h.data_management_labels_count が HTTP 502 で未取得", "external": "未回答"},
  "M": {"na_reason": "利用者向けの UI が無いライブラリ"}
}
```

| 欄 | 書く項目 | 内容 |
| --- | --- | --- |
| `evidence_keys` | 任意 | 根拠にした証拠キー（文字列の配列）。証拠 JSON に無いキーはエラー。凍結ファイルに写し、改善アドバイスが現在の値を読む |
| `operational_evidence` | レベル 3 以上の項目 | 運用証拠の参照の配列。`type` は次の表のどれか、`ref` にワークフロー名・検索条件・証拠キーを書く |
| `qualitative` | M≥3・L≥4・O≥3（`retired` はレベル 3 以上の全項目） | 手動確認の 3 要素 `source`（出どころ：Issue/PR 番号・ファイルパス・行番号）・`period`（対象期間）・`judgement`（判定：条件を満たすか／不足の理由）。空白だけの値は欠けとみなす。根拠が廃止済みのゲート・指標（例：B の `pbi-lint`）なら、どの項目でも `"retired": true` |
| `external` | G・H・M・N・O・P のうち、N/A でなくスコア 0 以下または保留の項目 | 外部運用の確認状態。一括質問で「運用している」なら `申告あり`、「運用していない／分からない」なら `申告なし`、尋ねたが答えが無ければ `未回答`、非対話で尋ねなかったら `問いかけ未実施`。確認対象でない項目には書かない |
| `pending_reason` | 保留の項目 | 保留の理由（未取得のキーと、別の証拠で判定できなかったこと） |
| `na_reason` | N/A の項目 | 適用不能の理由 |

運用証拠の `type`：

| `type` | 使う場面 | 運用実績として数える条件 |
| --- | --- | --- |
| `gh_run_list` | `gh run list` の conclusion を数えた | `conclusions` の `success` と `failure` の合計が 1 以上（`skipped`・`action_required` だけは未運用。検査の CI は `failure` もゲートが動いた実績として数える）。F（デプロイ）だけは `success` が 1 以上要る（失敗ばかりのデプロイは「存在のみ」） |
| `pr_status` | Actions の結果が取れず、マージ済み PR の `status:success`/`status:failure` を数えた（代替証拠） | 同上。これだけで支えた項目は、評価の限界に代替証拠である旨を書く |
| `evidence_key` | 証拠 JSON の運用実績キーを使った | (1) その項目自身のキー（項目 E なら `e.` で始まる。ほかの項目の実績では上げない）、(2) 窓の中の実績を数えるキー（名前に `_window` を含むキー（`n.retro_prs_window_count` を含む）と `f.deploy_runs`・`g.incident_labeled_issues_count`・`m.user_research_issues_count`。存在を示すキーやラベルの延べ数は数えない）、(3) `--evidence` を渡したときは値に実績があること（`null` でなく、数値は 1 以上、配列は空でない、`count` を持つ値は `count` が 1 以上（`l.ai_pr_stats_window` は加えて `ai_authored`・`ai_reviewed`・`human_approved_after_ai_review` の合計、`l.pr_review_stats_window` は `with_review` が 1 以上）、`f.deploy_runs` は全ワークフローの合計が上の `gh_run_list` と同じ条件）。`--evidence` を渡さないと (3) は確かめられないので、検算では必ず渡す |

`conclusions` の値は 0 以上の数値にする。`conclusions` が無い・空の `gh_run_list`・`pr_status` は実績として数えない。

## 検算の警告（item_checks.warnings）

`verify_assessment.py` は、スコアを渡すと `items.json` の有無にかかわらず補足を検査し、`item_checks.warnings` に警告を出す（`--items` を省略すると補足が無いものとして検査するので、レベル 3 以上の項目はすべて警告になる）。終了コードは 0 のままで、書式の誤り（A〜P 以外の項目・欄の型の違い・未知の `external`・未知の `type`・`ref` の欠け・負の件数）だけをエラー（終了コード 1）にする。`freeze_result.py` も同じ書式検査を通すので、書式の誤った補足は凍結できない。

| `code` | 条件 | 対処 |
| --- | --- | --- |
| `operational-evidence-missing` | レベル 3 以上なのに `operational_evidence` が無い | 運用証拠を確かめて書く。無ければレベル 2 に下げる |
| `operational-evidence-insufficient` | 運用証拠はあるが、どれも実績にならない（`reasons` に理由） | 実績を示す証拠を足すか、スコアを下げる |
| `operational-evidence-substitute` | 実績の根拠がマージ済み PR のステータス件数だけ | 評価の限界に代替証拠である旨を書く |
| `qualitative-elements-missing` | M≥3・L≥4・O≥3 で 3 要素のどれかが無い（`missing` に欠けた要素） | 手動確認して 3 要素を書く。確かめられなければ閾値未満に下げる |
| `qualitative-retired` | レベル 3 以上の根拠が廃止済みのゲート・指標（`qualitative.retired`） | 現在稼働している手段の実績で判定し直す |
| `external-status-missing` | 外部運用の確認対象なのに `external` が無い | 対話時は一括質問の回答を、非対話時は `問いかけ未実施` を書く |
| `pending-reason-missing` / `na-reason-missing` | 保留・N/A の理由が無い | 理由を書く |

非対話の実行（クラウド・CI）で外部運用を尋ねなかった項目は `問いかけ未実施`、尋ねて答えが無かった項目は `未回答` と書けば警告にならない。どちらもレポートの「外部運用」列は空欄のままにする。

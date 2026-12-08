#!/usr/bin/env bash
# verify_assessment.py と score_agreement.py の回帰テスト。
# 16 項目のスコア集計・検算（N/A 除外・保留（null）の区別・軸別サマリ・平均を出さないこと）と、
# 項目ごとの補足の検査（運用証拠・質的条件の 3 要素・外部運用の確認状態）、
# 証拠 JSON の検査（未取得 null・上限到達・矛盾件数）、再採点の一致度（一致率・重み付き κ）を検査する。
#
# 使い方: bash tests/verify_assessment_test.sh
# 必要なコマンド: bash, jq, Python 3.8 以上（python3 または python）
set -u

# Windows ネイティブの jq.exe は出力の改行を CRLF にするので、LF のまま出させる（-b は Windows のときだけ付ける）。
# 子プロセス（偽の gh など）でも効くように export する
case "${OSTYPE:-}" in msys*|cygwin*|win32*) jq() { command jq -b "$@"; }; export -f jq ;; esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPTS="$ROOT/skills/assessing-ai-sdlc-maturity/scripts"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Windows（Git Bash）では python3 が無い、または Microsoft Store への誘導だけの場合があるので、動くものを選ぶ
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    PY="$c"; break
  fi
done
[ -n "$PY" ] || { echo "FAIL - Python 3.8 以上が見つかりません"; exit 1; }

FAILED=0
pass() { printf 'ok   - %s\n' "$1"; }
fail() { printf 'FAIL - %s\n' "$1"; FAILED=1; }

check_json() {
  local desc="$1" json="$2" expr="$3"
  if printf '%s' "$json" | jq -e "$expr" >/dev/null 2>&1; then
    pass "$desc"
  else
    fail "$desc ($expr)"
  fi
}

verify() { "$PY" "$SCRIPTS/verify_assessment.py" "$@"; }
agreement() { "$PY" "$SCRIPTS/score_agreement.py" "$@"; }

# 1. 16 項目テストケース: [3,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3] -> 中央値 3, 最小値 2
OUT="$(verify --scores-json '[3,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]')"
check_json "16項目: valid が true" "$OUT" '.scores.valid == true'
check_json "16項目: count が 16" "$OUT" '.scores.overall.count == 16'
check_json "16項目: 中央値が 3" "$OUT" '.scores.overall.median == 3'
check_json "16項目: 順序尺度なので平均を出さない" "$OUT" '(.scores.overall | has("mean") or has("mean_formatted")) | not'
check_json "16項目: 最小値が 2（B,G,K,M,O）" "$OUT" '.scores.overall.min == 2 and .scores.overall.min_items == ["B","G","K","M","O"]'
check_json "16項目: 軸別サマリ（ワークフロー・SDLC 統合: 2/3, AI 協働: 2/2.5）" "$OUT" '
  (.scores.axes[] | select(.name == "ワークフロー・SDLC 統合") | (.min == 2 and .median == 3)) and
  (.scores.axes[] | select(.name == "AI 協働") | (.min == 2 and .median == 2.5)) and
  (.scores.axes[] | select(.name == "事業インパクト・革新") | (.min == 2 and .median == 3))'
check_json "16項目: 証拠を渡さないときは evidence_checks が null" "$OUT" '.evidence_checks == null'

# 2. N/A 除外のテスト（L, M がすべて N/A で軸も N/A になるケース）。BOM 付きファイル（Windows のメモ帳で保存）も読める
printf '\357\273\277%s\n' '{"A":3,"B":2,"C":3,"D":4,"E":4,"F":3,"G":"N/A","H":"N/A","I":4,"J":3,"K":2,"L":"N/A","M":"N/A","N":4,"O":2,"P":3}' > "$WORK/na_scores.json"
OUT="$(verify --scores "$WORK/na_scores.json")"
check_json "N/A 除外: count が 12、na_items が G,H,L,M" "$OUT" '.scores.overall.count == 12 and .scores.na_items == ["G","H","L","M"]'
check_json "N/A 除外: すべて N/A の軸（AI 協働）は N/A" "$OUT" '.scores.axes[] | select(.name == "AI 協働") | (.min == "N/A" and .median == "N/A")'
check_json "N/A 除外: 偶数個の中央値（12 項目 → 3）" "$OUT" '.scores.overall.median == 3'

# 3. 不正入力の拒否
expect_fail() {
  local desc="$1"; shift
  if verify "$@" >/dev/null 2>&1; then fail "不正入力: $desc"; else pass "不正入力: $desc"; fi
}
expect_fail "16要素未満を拒否" --scores-json '[3,2,3]'
expect_fail "範囲外（6）を拒否" --scores-json '{"A":6,"B":2,"C":3,"D":4,"E":4,"F":3,"G":2,"H":4,"I":4,"J":3,"K":2,"L":3,"M":2,"N":4,"O":2,"P":3}'
expect_fail "小数（2.5）を拒否" --scores-json '[2.5,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]'
expect_fail "真偽値を拒否" --scores-json '[true,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]'
expect_fail "値なしの --scores を拒否" --scores
expect_fail "引数なしを拒否"
expect_fail "--scores と --scores-json の同時指定を拒否" --scores "$WORK/na_scores.json" --scores-json '[3]'
expect_fail "全項目 N/A を拒否" --scores-json '["N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A"]'
ERR="$(verify --scores-json '[3,2,3]' 2>&1 >/dev/null)"
if printf '%s' "$ERR" | grep -q 'エラー: スコア配列は 16 要素'; then pass "不正入力: 日本語のエラーメッセージ"; else fail "不正入力: 日本語のエラーメッセージ ($ERR)"; fi

# 4. 証拠 JSON 検査（未取得 null・上限到達 500/1000・矛盾件数 c.adr_count < p.adr_recent_count_window）
cat > "$WORK/evidence.json" <<'JSON'
{
  "header": {
    "collection_errors": ["l.pr_review_stats_window"]
  },
  "evidence": {
    "b.issues_closed_count": {"value": 1000, "limit": 1000},
    "c.adr_count": {"value": 107, "limit": null},
    "p.adr_recent_count_window": {"value": 115, "limit": null},
    "d.commit_count_total": {"value": 2292, "limit": null},
    "d.commits_window": {"value": 2115, "limit": null},
    "k.coauthored_count": {"value": 1579, "limit": null},
    "k.coauthored_by_model": {"value": [1,2,3,4,5,6,7,8,9,10], "limit": 10},
    "f.deploy_runs": {"value": {"deploy-mcp.yml": {"success": 459, "failure": 41}}, "limit": 500},
    "l.pr_authors_window": {"value": [{"author": "a", "count": 300}, {"author": "b", "count": 200}], "limit": 500},
    "l.pr_review_stats_window": {"value": null, "error": "HTTP 502", "limit": 500}
  }
}
JSON
OUT="$(verify --evidence "$WORK/evidence.json")"
check_json "証拠検査: 未取得キー（null）を検出" "$OUT" '[.evidence_checks.uncollected_keys[].key] == ["l.pr_review_stats_window"] and .evidence_checks.uncollected_keys[0].in_collection_errors == true and .evidence_checks.uncollected_keys[0].error == "HTTP 502"'
check_json "証拠検査: 上限到達（1000, 500, 10, pr_authors合計）を検出" "$OUT" '([.evidence_checks.limit_reached[].key] | sort) == ["b.issues_closed_count", "f.deploy_runs", "k.coauthored_by_model", "l.pr_authors_window"]'
check_json "証拠検査: deploy_runs はワークフロー名付き" "$OUT" '.evidence_checks.limit_reached[] | select(.key == "f.deploy_runs") | .workflow == "deploy-mcp.yml" and .observed == 500'
check_json "証拠検査: 矛盾件数（c.adr_count < p.adr_recent_count_window）を検出" "$OUT" '(.evidence_checks.anomalies | length) == 1 and .evidence_checks.anomalies[0].keys == ["c.adr_count", "p.adr_recent_count_window"]'
check_json "証拠検査: スコアを渡さないときは scores が null" "$OUT" '.scores == null'

cat > "$WORK/evidence2.json" <<'JSON'
{"evidence": {
  "k.coauthored_count": {"value": 10, "limit": null},
  "d.commit_count_total": {"value": 5, "limit": null},
  "l.pr_review_stats_window": {"value": {"count": 4}, "limit": 500},
  "l.ai_pr_stats_window": {"value": {"count": 3, "ai_reviewed": 1, "human_approved_after_ai_review": 2}, "limit": 500}
}}
JSON
OUT="$(verify --evidence "$WORK/evidence2.json")"
check_json "証拠検査: 共著 > 総コミット・PR 件数の食い違い・承認 > AI レビューを検出" "$OUT" '[.evidence_checks.anomalies[].keys[0]] == ["k.coauthored_count", "l.pr_review_stats_window", "l.ai_pr_stats_window"]'
printf '{"header":{}}' > "$WORK/no_evidence.json"
expect_fail ".evidence の無い証拠 JSON を拒否" --evidence "$WORK/no_evidence.json"
expect_fail "存在しない証拠 JSON を拒否" --evidence "$WORK/missing.json"

# 4b. 保留（null）: N/A（適用不能）とも 0（未達）とも区別して集計から外す
OUT="$(verify --scores-json '{"A":3,"B":2,"C":3,"D":4,"E":4,"F":3,"G":null,"H":"N/A","I":4,"J":3,"K":2,"L":null,"M":null,"N":4,"O":0,"P":3}')"
check_json "保留: エラーにせず処理する" "$OUT" '.scores.valid == true'
check_json "保留: pending_items と na_items を分ける" "$OUT" '.scores.pending_items == ["G","L","M"] and .scores.na_items == ["H"] and .scores.items.G == null'
check_json "保留: 集計は確定した 12 項目だけ（0 は未達として含める）" "$OUT" '.scores.overall.count == 12 and .scores.overall.pending_count == 3 and .scores.overall.min == 0 and .scores.overall.min_items == ["O"]'
check_json "保留: 全体の最小値は暫定（provisional）" "$OUT" '.scores.overall.provisional == true'
check_json "保留: すべて保留の軸（AI 協働）は null で、N/A と区別する" "$OUT" '.scores.axes[] | select(.name == "AI 協働") | (.min == null and .median == null and .pending_items == ["L","M"] and .provisional == true)'
check_json "保留: 保留と N/A が混じる軸は確定分で集計し暫定にする" "$OUT" '.scores.axes[] | select(.name == "ワークフロー・SDLC 統合") | (.min == 2 and .na_items == ["H"] and .pending_items == ["G"] and .provisional == true)'
check_json "保留: 保留の無い軸は確定（provisional が false）" "$OUT" '.scores.axes[] | select(.name == "ツーリング統合") | (.provisional == false and .pending_items == [])'
OUT="$(verify --scores-json '[3,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]')"
check_json "保留なし: provisional が false・pending_items が空" "$OUT" '.scores.overall.provisional == false and .scores.pending_items == []'
OUT="$(verify --scores-json '[null,"N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A","N/A"]')"
check_json "保留: 確定した項目が 0 件でも保留があれば処理し、全体は null" "$OUT" '.scores.overall.count == 0 and .scores.overall.median == null and .scores.overall.min == null and .scores.pending_items == ["A"]'
expect_fail "文字列の保留値（\"PENDING\"）は受け付けない（保留は null）" --scores-json '["PENDING",2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]'
expect_fail "項目の欠落は保留とみなさない" --scores-json '{"A":3}'

# 4c. 項目ごとの補足の検査（運用証拠・質的条件の 3 要素・外部運用の確認状態）
SC_ALL='{"A":2,"B":2,"C":2,"D":3,"E":3,"F":3,"G":0,"H":null,"I":3,"J":2,"K":2,"L":4,"M":3,"N":"N/A","O":3,"P":1}'
OUT="$(verify --scores-json "$SC_ALL")"
check_json "補足なし: それでも検査し、items_file_given が false" "$OUT" '.item_checks.items_file_given == false'
check_json "補足なし: レベル 3 以上（D,E,F,I,L,M,O）すべてに運用証拠の欠落" "$OUT" '[.item_checks.warnings[] | select(.code == "operational-evidence-missing") | .item] == ["D","E","F","I","L","M","O"]'
check_json "補足なし: M≥3・L≥4・O≥3 に 3 要素の欠落" "$OUT" '[.item_checks.warnings[] | select(.code == "qualitative-elements-missing") | .item] == ["L","M","O"]'
check_json "補足なし: 外部運用の対象（G=0・H 保留）に確認状態の欠落、N/A の N は対象外" "$OUT" '[.item_checks.warnings[] | select(.code == "external-status-missing") | .item] == ["G","H"]'
check_json "補足なし: 保留と N/A の理由の欠落" "$OUT" '([.item_checks.warnings[] | select(.code == "pending-reason-missing") | .item] == ["H"]) and ([.item_checks.warnings[] | select(.code == "na-reason-missing") | .item] == ["N"])'
check_json "スコアを渡さないときは item_checks が null" "$(verify --evidence "$WORK/evidence.json")" '.item_checks == null'

cat > "$WORK/items_evidence.json" <<'JSON'
{"evidence": {
  "e.test_files_count": {"value": 40, "limit": null},
  "a.rule_change_commits_window": {"value": 12, "limit": null},
  "l.ai_pr_stats_window": {"value": null, "error": "HTTP 502", "limit": 500},
  "d.commits_window": {"value": 120, "limit": null}
}}
JSON
cat > "$WORK/items.json" <<'JSON'
{
  "D": {"operational_evidence": [{"type": "evidence_key", "ref": "d.commits_window"}]},
  "E": {"operational_evidence": [{"type": "evidence_key", "ref": "e.test_files_count"}]},
  "F": {"operational_evidence": [{"type": "gh_run_list", "ref": "deploy.yml", "conclusions": {"skipped": 8, "action_required": 2}}]},
  "I": {"operational_evidence": [{"type": "pr_status", "ref": "merged PR の status", "conclusions": {"success": 30, "failure": 2}}]},
  "L": {"operational_evidence": [{"type": "evidence_key", "ref": "l.ai_pr_stats_window"}],
        "qualitative": {"source": "PR #12 のレビュー者 alice, bob"}},
  "M": {"operational_evidence": [{"type": "gh_run_list", "ref": "persona.yml", "conclusions": {"success": 3}}],
        "qualitative": {"source": "m.user_research_issues_count = 4"}},
  "O": {"operational_evidence": [{"type": "gh_run_list", "ref": "metrics.yml", "conclusions": {"success": 13, "failure": 0}}],
        "qualitative": {"source": "docs/metrics.md:10", "period": "2024-01〜2024-06", "judgement": "フロー指標を月次で記録していた", "retired": true}},
  "G": {"external": "問いかけ未実施"},
  "H": {"external": "未回答", "pending_reason": "ラベルの取得に失敗"},
  "N": {"na_reason": "利用者がいないライブラリ"}
}
JSON
OUT="$(verify --scores-json "$SC_ALL" --items "$WORK/items.json" --evidence "$WORK/items_evidence.json")"
check_json "補足あり: items_file_given が true" "$OUT" '.item_checks.items_file_given == true'
check_json "運用証拠: 窓内の実績キー（D）は足りる" "$OUT" '[.item_checks.warnings[] | select(.item == "D")] == []'
check_json "運用証拠: 存在だけのキー（E の e.test_files_count）は不足" "$OUT" '.item_checks.warnings[] | select(.item == "E") | .code == "operational-evidence-insufficient" and (.reasons[0] | test("存在を示すだけ"))'
check_json "運用証拠: skipped・action_required のみ（F）は不足" "$OUT" '.item_checks.warnings[] | select(.item == "F") | .code == "operational-evidence-insufficient" and (.reasons[0] | test("success が 0 件"))'
check_json "運用証拠: PR ステータスだけ（I）は代替証拠として警告" "$OUT" '[.item_checks.warnings[] | select(.item == "I") | .code] == ["operational-evidence-substitute"]'
check_json "運用証拠: 未取得（null）のキー（L）は不足" "$OUT" '.item_checks.warnings[] | select(.item == "L" and .code == "operational-evidence-insufficient") | .reasons[0] | test("未取得")'
check_json "質的条件: L のログイン名のみは対象期間・判定が欠ける" "$OUT" '.item_checks.warnings[] | select(.item == "L" and .code == "qualitative-elements-missing") | .missing == ["対象期間","判定"]'
check_json "質的条件: M の件数のみは対象期間・判定が欠ける" "$OUT" '.item_checks.warnings[] | select(.item == "M" and .code == "qualitative-elements-missing") | .missing == ["対象期間","判定"]'
check_json "質的条件: O の廃止指標は 3 要素がそろっていても警告" "$OUT" '[.item_checks.warnings[] | select(.item == "O") | .code] == ["qualitative-retired"]'
check_json "外部運用: 問いかけ未実施（G）・未回答（H）は警告しない" "$OUT" '[.item_checks.warnings[] | select(.item == "G" or .item == "H")] == []'
check_json "理由: N/A の理由があれば警告しない" "$OUT" '[.item_checks.warnings[] | select(.item == "N")] == []'
OUT="$(verify --scores-json "$SC_ALL" --items "$WORK/items.json")"
check_json "運用証拠: 証拠 JSON なしでも存在だけのキーは不足" "$OUT" '.item_checks.warnings[] | select(.item == "E") | .code == "operational-evidence-insufficient"'

printf '%s\n' '{"G": {"external": "たぶん外"}}' > "$WORK/bad_external.json"
expect_fail "外部運用: 未知の確認状態を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_external.json"
printf '%s\n' '{"D": {"operational_evidence": [{"type": "screenshot", "ref": "x"}]}}' > "$WORK/bad_type.json"
expect_fail "運用証拠: 未知の type を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_type.json"
printf '%s\n' '{"Z": {}}' > "$WORK/bad_item.json"
expect_fail "補足: A〜P 以外の項目を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_item.json"
expect_fail "補足: --items だけ（スコアなし）を拒否" --items "$WORK/items.json"
printf '%s\n' '{"G": {"evidence_keys": "g.monitoring_configured"}}' > "$WORK/bad_keys.json"
expect_fail "補足: evidence_keys が配列でないものを拒否" --scores-json "$SC_ALL" --items "$WORK/bad_keys.json"
printf '%s\n' '{"A": []}' > "$WORK/bad_list.json"
expect_fail "補足: 項目の値が空配列（オブジェクトでない）を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_list.json"
printf '%s\n' '{"M": {"qualitative": []}}' > "$WORK/bad_q.json"
expect_fail "補足: qualitative が空配列を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_q.json"
printf '%s\n' '{"D": {"operational_evidence": [{"type": "gh_run_list", "ref": "ci.yml", "conclusions": {"success": 1, "failure": -1}}]}}' > "$WORK/bad_neg.json"
expect_fail "運用証拠: 負の件数を拒否" --scores-json "$SC_ALL" --items "$WORK/bad_neg.json"
printf '%s\n' '{"D": {"operational_evidence": [{"type": "gh_run_list", "conclusions": {"success": 1}}]}}' > "$WORK/bad_ref.json"
expect_fail "運用証拠: ref の欠けを拒否" --scores-json "$SC_ALL" --items "$WORK/bad_ref.json"

# 4d. 抜け道と境界（セカンドオピニオンレビューの指摘）
SC_EDGE='{"A":3,"B":3,"C":2,"D":2,"E":3,"F":3,"G":-1,"H":"N/A","I":2,"J":2,"K":2,"L":3,"M":3,"N":0,"O":2,"P":1}'
cat > "$WORK/edge_evidence.json" <<'JSON'
{"evidence": {
  "a.rule_change_commits_window": {"value": 0, "limit": null},
  "d.commits_window": {"value": 120, "limit": null},
  "f.deploy_runs": {"value": {"deploy.yml": {"skipped": 8, "failure": 2}}, "limit": 500},
  "m.user_research_issues_count": {"value": 4, "limit": null},
  "m.user_research_labels_count": {"value": 9, "limit": 1000}
}}
JSON
cat > "$WORK/edge_items.json" <<'JSON'
{
  "A": {"operational_evidence": [{"type": "evidence_key", "ref": "a.rule_change_commits_window"}]},
  "B": {"operational_evidence": [{"type": "gh_run_list", "ref": "pbi-lint.yml", "conclusions": {"success": 50}}],
        "qualitative": {"retired": true}},
  "E": {"operational_evidence": [{"type": "evidence_key", "ref": "d.commits_window"},
                                 {"type": "gh_run_list", "ref": "test.yml", "conclusions": {"success": 0, "failure": 4}}]},
  "F": {"operational_evidence": [{"type": "evidence_key", "ref": "f.deploy_runs"}]},
  "L": {"operational_evidence": [{"type": "pr_status", "ref": "status", "conclusions": {"success": 3}},
                                 {"type": "gh_run_list", "ref": "review.yml", "conclusions": {"success": 3}}]},
  "M": {"operational_evidence": [{"type": "evidence_key", "ref": "m.user_research_labels_count"},
                                 {"type": "evidence_key", "ref": "m.user_research_issues_count"}],
        "qualitative": {"source": "Issue #40", "period": "   ", "judgement": "実データと照合し採否を記録"}},
  "N": {"external": "申告あり"}
}
JSON
OUT="$(verify --scores-json "$SC_EDGE" --items "$WORK/edge_items.json" --evidence "$WORK/edge_evidence.json")"
check_json "抜け道: 値が 0 の窓内キー（A）は不足" "$OUT" '.item_checks.warnings[] | select(.item == "A") | .code == "operational-evidence-insufficient" and (.reasons[0] | test("値が 0"))'
check_json "抜け道: ほかの項目のキー（E の d.commits_window）は数えない。CI の failure は実行実績として数える" "$OUT" '[.item_checks.warnings[] | select(.item == "E")] == []'
OUT_E_ONLY="$(printf '%s' '{"E": {"operational_evidence": [{"type": "evidence_key", "ref": "d.commits_window"}]}}' > "$WORK/e_only.json"; verify --scores-json "$SC_EDGE" --items "$WORK/e_only.json" --evidence "$WORK/edge_evidence.json")"
check_json "抜け道: ほかの項目のキーだけ（E の d.commits_window）は不足" "$OUT_E_ONLY" '.item_checks.warnings[] | select(.item == "E") | .code == "operational-evidence-insufficient" and (.reasons[0] | test("項目 E の証拠キーではありません"))'
check_json "抜け道: f.deploy_runs が skipped・failure だけ（F）は不足" "$OUT" '.item_checks.warnings[] | select(.item == "F") | .code == "operational-evidence-insufficient" and (.reasons[0] | test("success が 0 件"))'
check_json "廃止指標: M・L・O 以外（B の pbi-lint）でも警告" "$OUT" '[.item_checks.warnings[] | select(.item == "B") | .code] == ["qualitative-retired"]'
check_json "運用証拠: pr_status と gh_run_list の混在（L）は代替証拠にしない。L=3 は 3 要素不要" "$OUT" '[.item_checks.warnings[] | select(.item == "L")] == []'
check_json "運用証拠: 窓内の m.user_research_issues_count は実績、ラベルの延べ数は数えない（M に運用証拠の警告なし）" "$OUT" '[.item_checks.warnings[] | select(.item == "M" and (.code | startswith("operational")))] == []'
check_json "質的条件: 空白だけの対象期間は欠けとみなす" "$OUT" '.item_checks.warnings[] | select(.item == "M" and .code == "qualitative-elements-missing") | .missing == ["対象期間"]'
check_json "質的条件: O=2 は 3 要素不要" "$OUT" '[.item_checks.warnings[] | select(.item == "O" and .code == "qualitative-elements-missing")] == []'
check_json "外部運用: G=-1 は対象、P=1 は対象外、N の申告ありは警告しない" "$OUT" '[.item_checks.warnings[] | select(.code == "external-status-missing") | .item] == ["G"]'
OUT="$(verify --scores-json '{"A":3,"B":2,"C":3,"D":4,"E":4,"F":3,"G":2,"H":4,"I":4,"J":3,"K":2,"L":null,"M":"N/A","N":4,"O":2,"P":3}')"
check_json "保留: 保留と N/A だけの軸（L 保留・M N/A）は null で暫定" "$OUT" '.scores.axes[] | select(.name == "AI 協働") | (.min == null and .median == null and .provisional == true and .na_items == ["M"])'
OUT="$(verify --scores-json '[null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null]')"
check_json "保留: 全 16 項目が保留でも処理し、全体は null" "$OUT" '.scores.overall.count == 0 and .scores.overall.min == null and (.scores.pending_items | length) == 16'

# 4e. 再レビューの指摘（末尾でない _window・PR 件数だけの L・conclusions の欠け・証拠 JSON に無いキー）
SC_RE='{"A":2,"B":2,"C":2,"D":2,"E":3,"F":2,"G":2,"H":2,"I":3,"J":3,"K":2,"L":3,"M":2,"N":3,"O":2,"P":2}'
cat > "$WORK/re_evidence.json" <<'JSON'
{"evidence": {
  "n.retro_prs_window_count": {"value": 6, "limit": null},
  "l.ai_pr_stats_window": {"value": {"count": 10, "ai_authored": 0, "ai_reviewed": 0, "human_approved_after_ai_review": 0}, "limit": 500}
}}
JSON
cat > "$WORK/re_items.json" <<'JSON'
{
  "N": {"operational_evidence": [{"type": "evidence_key", "ref": "n.retro_prs_window_count"}]},
  "L": {"operational_evidence": [{"type": "evidence_key", "ref": "l.ai_pr_stats_window"}]},
  "E": {"operational_evidence": [{"type": "gh_run_list", "ref": "test.yml"}]},
  "I": {"operational_evidence": [{"type": "gh_run_list", "ref": "hooks.yml", "conclusions": {}}]},
  "J": {"operational_evidence": [{"type": "evidence_key", "ref": "j.no_such_window"}]}
}
JSON
OUT="$(verify --scores-json "$SC_RE" --items "$WORK/re_items.json" --evidence "$WORK/re_evidence.json")"
check_json "運用証拠: 末尾でない _window（n.retro_prs_window_count）も窓内の実績として数える" "$OUT" '[.item_checks.warnings[] | select(.item == "N")] == []'
check_json "運用証拠: PR はあっても AI の関与が 0 件の l.ai_pr_stats_window は不足" "$OUT" '.item_checks.warnings[] | select(.item == "L" and .code == "operational-evidence-insufficient") | .reasons[0] | test("PR の件数だけでは")'
check_json "運用証拠: conclusions の無い・空の gh_run_list は不足" "$OUT" '([.item_checks.warnings[] | select(.item == "E" or .item == "I") | .code] == ["operational-evidence-insufficient","operational-evidence-insufficient"])'
check_json "運用証拠: 証拠 JSON に無いキーは不足" "$OUT" '.item_checks.warnings[] | select(.item == "J") | .reasons[0] | test("証拠 JSON にありません")'
printf '%s\n' '{"H": {"operational_evidence": [{"type": "screenshot", "ref": "x"}]}}' > "$WORK/bad_type_pending.json"
expect_fail "運用証拠: 保留の項目でも未知の type を拒否（書式検査はスコアによらない）" --scores-json '{"A":2,"B":2,"C":2,"D":2,"E":2,"F":2,"G":2,"H":null,"I":2,"J":2,"K":2,"L":2,"M":2,"N":2,"O":2,"P":2}' --items "$WORK/bad_type_pending.json"

# 5. 再採点の一致度（score_agreement.py）
printf '%s\n' '{"model":"model-x","scores":[3,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]}' > "$WORK/run1.json"
printf '%s\n' '[3,2,3,4,4,3,2,4,4,3,2,3,2,4,2,3]' > "$WORK/run2.json"
# run3: B が 2→3、O が 2→1 と揺れ、G を N/A にした
printf '%s\n' '{"A":3,"B":3,"C":3,"D":4,"E":4,"F":3,"G":"N/A","H":4,"I":4,"J":3,"K":2,"L":3,"M":2,"N":4,"O":1,"P":3}' > "$WORK/run3.json"
OUT="$(agreement "$WORK/run1.json" "$WORK/run2.json")"
check_json "一致度: 同一の採点は完全一致率 1・κ 1" "$OUT" '.pairs[0].exact_agreement == 1 and .pairs[0].weighted_kappa == 1 and .summary.unstable_items == []'
check_json "一致度: モデル名を結果に残す" "$OUT" '.runs[0].model == "model-x" and .runs[1].model == null'
OUT="$(agreement "$WORK/run1.json" "$WORK/run2.json" "$WORK/run3.json" --reference "$WORK/run2.json")"
check_json "一致度: 3 採点で 3 ペア" "$OUT" '(.pairs | length) == 3 and .summary.run_count == 3'
check_json "一致度: 揺れた項目（B, O）と N/A の食い違い（G）を不安定項目にする" "$OUT" '.summary.unstable_items == ["B","G","O"] and .summary.max_spread == 1'
check_json "一致度: run1 と run3 は 15 項目中 13 項目一致・±1 では全一致・G は na_mismatch" "$OUT" '
  (.pairs[] | select(.a == "run1.json" and .b == "run3.json") |
    .compared_items == 15 and .differing_items == ["B","O"] and .within_one_agreement == 1 and .na_mismatch == ["G"]
    and .weighted_kappa < 1 and .weighted_kappa > 0.8)'
check_json "一致度: 正解との比較を出す" "$OUT" '(.vs_reference | length) == 3 and .vs_reference[1].exact_agreement == 1'
if agreement "$WORK/run1.json" >/dev/null 2>&1; then fail "一致度: 採点 1 つだけを拒否"; else pass "一致度: 採点 1 つだけを拒否"; fi
printf '%s\n' '{"A":3}' > "$WORK/bad.json"
if agreement "$WORK/run1.json" "$WORK/bad.json" >/dev/null 2>&1; then fail "一致度: 項目の欠けた採点を拒否"; else pass "一致度: 項目の欠けた採点を拒否"; fi
# 全項目が同じ値どうし（期待不一致 0）は κ を計算できないので null
printf '%s\n' '[2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2]' > "$WORK/flat.json"
OUT="$(agreement "$WORK/flat.json" "$WORK/flat.json")"
check_json "一致度: κ が定義できないときは null" "$OUT" '.pairs[0].weighted_kappa == null and .pairs[0].exact_agreement == 1'

if [ "$FAILED" -ne 0 ]; then echo "テストに失敗しました"; exit 1; fi
echo "すべてのテストに合格しました"

#!/usr/bin/env bash
# verify_assessment.py と score_agreement.py の回帰テスト。
# 16 項目のスコア集計・検算（N/A 除外・軸別サマリ・平均を出さないこと）と、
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

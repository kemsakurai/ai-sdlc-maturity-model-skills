#!/usr/bin/env bash
# freeze_result.py（採点結果の凍結）と check_advice.py（改善アドバイスの制約検査）の回帰テスト。
#
# 使い方: bash tests/advising_test.sh
# 必要なコマンド: bash, jq, Python 3.8 以上（python3 または python）
set -u

# Windows ネイティブの jq.exe は出力の改行を CRLF にするので、LF のまま出させる（-b は Windows のときだけ付ける）。
case "${OSTYPE:-}" in msys*|cygwin*|win32*) jq() { command jq -b "$@"; }; export -f jq ;; esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FREEZE="$ROOT/skills/assessing-ai-sdlc-maturity/scripts/freeze_result.py"
CHECK="$ROOT/skills/advising-ai-sdlc-improvements/scripts/check_advice.py"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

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
  if jq -e "$3" "$2" >/dev/null 2>&1; then pass "$1"; else fail "$1 ($3)"; sed 's/^/     /' "$2" | head -20; fi
}
sha256() { "$PY" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"; }

VERSION="$(jq -r .version "$ROOT/.claude-plugin/plugin.json")"

# --- 入力の fixture -------------------------------------------------------------
cat > "$WORK/evidence.json" <<JSON
{
  "header": {"repository": "example/repo", "head_sha": "0123456789abcdef", "assessed_at": "2026-12-05",
             "criteria_version": "$VERSION", "skill_version": "$VERSION", "scoring_model": "test-model",
             "single_author": false, "collection_errors": []},
  "evidence": {
    "g.monitoring_configured": {"value": true, "limit": null},
    "g.incident_labeled_issues_count": {"value": 2, "limit": null},
    "c.adr_duplicates": {"value": [], "limit": null},
    "f.deploy_runs": {"value": {"deploy.yml": {"success": 10}}, "limit": 500},
    "o.value_metric_mentions_count": {"value": 3, "limit": null},
    "m.user_research_issues_count": {"value": null, "error": "HTTP 502", "limit": null}
  }
}
JSON
# G=2（運用実績の閾値が要る）、H は保留、M は N/A
printf '%s\n' '{"A":3,"B":3,"C":3,"D":4,"E":4,"F":3,"G":2,"H":null,"I":4,"J":3,"K":4,"L":4,"M":"N/A","N":4,"O":3,"P":3}' > "$WORK/scores.json"
printf '%s\n' '{"G": {"evidence_keys": ["g.monitoring_configured", "g.incident_labeled_issues_count"]}, "M": {"na_reason": "利用者向けの UI が無い"}, "H": {"pending_reason": "ラベルの取得に失敗"}}' > "$WORK/items.json"

# --- freeze_result.py -----------------------------------------------------------
"$PY" "$FREEZE" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/items.json" --out "$WORK/result.json" > "$WORK/freeze.out"
RC=$?
if [ "$RC" = "0" ]; then pass "凍結: 終了コード 0"; else fail "凍結: 終了コード 0（$RC）"; fi
RESULT_SHA="$(sha256 "$WORK/result.json")"
check_json "凍結: 標準出力のハッシュがファイルの sha256 と一致" "$WORK/freeze.out" ".result_sha256 == \"$RESULT_SHA\""
check_json "凍結: 証拠 JSON のハッシュを記録" "$WORK/result.json" ".basis.evidence_sha256 == \"$(sha256 "$WORK/evidence.json")\" and .basis.scoring_model == \"test-model\""
check_json "凍結: 項目の状態（採点済み・保留・N/A）" "$WORK/result.json" '.items.G.status == "scored" and .items.H.status == "pending" and .items.M.status == "na" and .items.M.na_reason != null'
check_json "凍結: criteria.md から参照する証拠キーを取る" "$WORK/result.json" '.items.G.reference_keys == ["g.monitoring_configured", "g.incident_labeled_issues_count"]'
check_json "凍結: 次のレベルの基準文を原文のまま入れる" "$WORK/result.json" '.items.G.next_level.level == 3 and (.items.G.next_level.criterion | test("ログ/イベントを要約"))'
check_json "凍結: 保留は集計から外して一覧にする" "$WORK/result.json" '.summary.pending_items == ["H"] and .summary.na_items == ["M"] and .summary.overall.count == 14 and .summary.overall.min == 2'
check_json "凍結: 所見・平均を入れない" "$WORK/result.json" '(tostring | test("findings|所見|mean") | not)'
check_json "凍結: 未取得キーを一覧にする" "$WORK/result.json" '.uncollected_keys == ["m.user_research_issues_count"]'

expect_freeze_fail() {
  local desc="$1"; shift
  if "$PY" "$FREEZE" "$@" --out "$WORK/x.json" > /dev/null 2> "$WORK/freeze.err"; then fail "凍結: $desc"; else pass "凍結: $desc"; fi
}
jq '.header.criteria_version = "0.2.0"' "$WORK/evidence.json" > "$WORK/old-evidence.json"
expect_freeze_fail "criteria の版が違う証拠 JSON を拒否" --scores "$WORK/scores.json" --evidence "$WORK/old-evidence.json"
printf '%s\n' '{"G": {"evidence_keys": ["g.no_such_key"]}}' > "$WORK/bad-items.json"
expect_freeze_fail "証拠 JSON に無いキーを根拠にした項目を拒否" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-items.json"
printf '%s\n' '{"A":3}' > "$WORK/short.json"
expect_freeze_fail "項目の欠けたスコアを拒否" --scores "$WORK/short.json" --evidence "$WORK/evidence.json"

# --- check_advice.py ------------------------------------------------------------
cat > "$WORK/profile.json" <<'JSON'
{
  "schema": "ai-sdlc-context-profile/1",
  "repository": "example/repo",
  "answered_at": "2026-12-05",
  "storage": "テスト用",
  "answers": {
    "capacity_hours_per_week": {"value": 4, "source": "declared", "origin": "問診"},
    "production_users": {"value": "社外の利用者あり", "source": "declared", "origin": "問診"},
    "cost_constraints": {"value": "Actions は無料枠内", "source": "inferred", "origin": "Issue #1"},
    "deprioritized_items": {"value": [{"item": "O", "reason": "今期は計測より運用"}], "source": "declared", "origin": "問診"}
  }
}
JSON
PROFILE_SHA="$(sha256 "$WORK/profile.json")"
EVIDENCE_SHA="$(jq -r .basis.evidence_sha256 "$WORK/result.json")"
jq -n --arg r "$RESULT_SHA" --arg e "$EVIDENCE_SHA" --arg p "$PROFILE_SHA" '{
  schema: "ai-sdlc-advice/1",
  basis: {result_sha256: $r, evidence_sha256: $e, profile_sha256: $p},
  mode: "profile",
  actions: [
    {id: "1", title: "障害の Issue に AI がログを要約して対応手順を書く", target_items: ["G"],
     evidence_keys: ["g.incident_labeled_issues_count"],
     operational_threshold: "g.incident_labeled_issues_count >= 1（窓内）",
     assumptions: ["production_users", "cost_constraints"], size: "S", depends_on: [],
     rationale: "G の次のレベルの基準文に照らして、証拠キー g.incident_labeled_issues_count が動く"},
    {id: "2", title: "ADR の番号の重複を pre-commit で止める", target_items: ["C"],
     evidence_keys: ["c.adr_duplicates"], operational_threshold: "c.adr_duplicates == [] を窓内で維持",
     assumptions: ["capacity_hours_per_week"], size: "S", depends_on: ["1"], rationale: "小さく始められる"}
  ],
  avoid: [{title: "監視の設定ファイルだけを置く", target_items: ["G"], reason: "運用実績が伴わない"}],
  unverified_assumptions: ["cost_constraints"],
  scoring_questions: []
}' > "$WORK/advice.json"

run_check() { "$PY" "$CHECK" --result "$WORK/result.json" --advice "$1" ${2:+--profile "$2"} > "$WORK/check.out" 2> "$WORK/check.err"; }

run_check "$WORK/advice.json" "$WORK/profile.json"
RC=$?
if [ "$RC" = "0" ]; then pass "検査: 制約を守った助言は終了コード 0"; else fail "検査: 制約を守った助言は終了コード 0（$RC）"; sed 's/^/     /' "$WORK/check.out"; fi
check_json "検査: 違反なし" "$WORK/check.out" '.ok == true and .violations == []'

# expect_violation <説明> <期待するルール名> <advice を変える jq 式> [プロファイル（"none" で渡さない）]
expect_violation() {
  local desc="$1" rule="$2" expr="$3" prof="${4:-$WORK/profile.json}"
  jq "$expr" "$WORK/advice.json" > "$WORK/bad-advice.json"
  [ "$prof" = "none" ] && prof=""
  run_check "$WORK/bad-advice.json" "$prof"
  local rc=$?
  if [ "$rc" = "1" ] && jq -e --arg r "$rule" 'any(.violations[]; .rule == $r)' "$WORK/check.out" >/dev/null 2>&1; then
    pass "検査: ${desc}（${rule}）"
  else
    fail "検査: ${desc}（${rule}、終了コード ${rc}）"; sed 's/^/     /' "$WORK/check.out" | head -20
  fi
}
expect_violation "凍結結果のハッシュが違う" frozen-basis '.basis.result_sha256 = "0000"'
expect_violation "プロファイルのハッシュが違う" frozen-basis '.basis.profile_sha256 = "0000"'
expect_violation "スコアを書き換える欄がある" no-rescoring '.actions[0].expected_level = 3'
expect_violation "昇格を断言している" no-level-assertion '.actions[0].rationale = "これで G はレベル3になる"'
expect_violation "英語で昇格を断言している" no-level-assertion '.actions[0].title = "This will reach level 3"'
expect_violation "N/A の項目を対象にしている" target '.actions[0].target_items = ["M"]'
expect_violation "保留の項目を対象にしている" target '.actions[0].target_items = ["H"]'
expect_violation "上げなくてよいと申告された項目を対象にしている" respect-profile '.actions[1].target_items = ["O"] | .actions[1].evidence_keys = ["o.value_metric_mentions_count"] | .actions[1].operational_threshold = "o.value_metric_mentions_count >= 5"'
expect_violation "現在 2 以上の項目に運用実績の閾値が無い" operational-threshold '.actions[0].operational_threshold = "監視を入れる"'
expect_violation "証拠 JSON に無いキーを使っている" evidence-keys '.actions[0].evidence_keys = ["g.no_such_key"]'
expect_violation "推測の回答に頼る前提が未確認の一覧に無い" assumptions '.unverified_assumptions = []'
expect_violation "プロファイルに無い前提を使っている" assumptions '.actions[0].assumptions = ["team_size"]'
expect_violation "プロファイルなしのモードで前提を使っている" assumptions '.mode = "no-profile" | .basis.profile_sha256 = null' none
expect_violation "やらない方がよいことの欄が無い" avoid 'del(.avoid)'
expect_violation "存在しない施策に依存している" depends-on '.actions[1].depends_on = ["9"]'
expect_violation "プロファイルありなのにプロファイルを渡していない" mode '.' none

# プロファイルなしのモード: 前提を使わなければ通る
jq '.mode = "no-profile" | .basis.profile_sha256 = null | .actions[].assumptions = [] | .unverified_assumptions = []' "$WORK/advice.json" > "$WORK/noprof.json"
run_check "$WORK/noprof.json" ""
if [ "$?" = "0" ]; then pass "検査: プロファイルなしのモードで前提を使わなければ通る"; else fail "検査: プロファイルなしのモードで前提を使わなければ通る"; sed 's/^/     /' "$WORK/check.out"; fi

# 対象項目の参照する証拠キーを含まないときは警告（違反ではない）
jq '.actions[0].evidence_keys = ["f.deploy_runs"] | .actions[0].operational_threshold = "f.deploy_runs.deploy.yml.success >= 5"' "$WORK/advice.json" > "$WORK/warn.json"
run_check "$WORK/warn.json" "$WORK/profile.json"
if [ "$?" = "0" ]; then pass "検査: 参照キー外の証拠キーは違反にしない"; else fail "検査: 参照キー外の証拠キーは違反にしない"; fi
check_json "検査: 参照キー外の証拠キーは警告にする" "$WORK/check.out" 'any(.warnings[]; .rule == "evidence-keys")'

# 入力の誤りは終了コード 2
"$PY" "$CHECK" --result "$WORK/missing.json" --advice "$WORK/advice.json" > /dev/null 2>&1
if [ "$?" = "2" ]; then pass "検査: 存在しない結果ファイルは終了コード 2"; else fail "検査: 存在しない結果ファイルは終了コード 2"; fi

if [ "$FAILED" -ne 0 ]; then echo "テストに失敗しました"; exit 1; fi
echo "すべてのテストに合格しました"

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
check_json "凍結: 保留があれば全体と保留を含む軸を暫定にする（検算と同じ集計）" "$WORK/result.json" '.summary.overall.provisional == true and .summary.overall.pending_count == 1 and (.summary.axes[] | select(.name == "ワークフロー・SDLC 統合") | .pending_items == ["H"] and .provisional == true) and (.summary.axes[] | select(.name == "AI 協働") | .provisional == false)'
check_json "凍結: 所見・平均を入れない" "$WORK/result.json" '(tostring | test("findings|所見|mean") | not)'
check_json "凍結: 未取得キーを一覧にする" "$WORK/result.json" '.uncollected_keys == ["m.user_research_issues_count"]'
check_json "凍結: 参照する証拠キーの現在の値を写す" "$WORK/result.json" '.items.G.evidence_values == {"g.monitoring_configured": true, "g.incident_labeled_issues_count": 2} and .items.A.evidence_values == {}'

expect_freeze_fail() {
  local desc="$1"; shift
  if "$PY" "$FREEZE" "$@" --out "$WORK/x.json" > /dev/null 2> "$WORK/freeze.err"; then fail "凍結: $desc"; else pass "凍結: $desc"; fi
}
jq '.header.criteria_version = "0.2.0"' "$WORK/evidence.json" > "$WORK/old-evidence.json"
expect_freeze_fail "criteria の版が違う証拠 JSON を拒否" --scores "$WORK/scores.json" --evidence "$WORK/old-evidence.json"
printf '%s\n' '{"G": {"evidence_keys": ["g.no_such_key"]}}' > "$WORK/bad-items.json"
expect_freeze_fail "証拠 JSON に無いキーを根拠にした項目を拒否" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-items.json"
# 検算（verify_assessment.py --items）と同じ書式検査を通す
printf '%s\n' '{"G": {"external": "たぶん外"}}' > "$WORK/bad-external.json"
expect_freeze_fail "未知の外部運用の確認状態を拒否" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-external.json"
printf '%s\n' '{"G": {"evidence_keys": "g.monitoring_configured"}}' > "$WORK/bad-keys.json"
expect_freeze_fail "配列でない evidence_keys を拒否（例外で落ちない）" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-keys.json"
if grep -q "Traceback" "$WORK/freeze.err"; then fail "凍結: 書式の誤りでスタックトレースを出さない"; else pass "凍結: 書式の誤りでスタックトレースを出さない"; fi
printf '%s\n' '{"Z": {}}' > "$WORK/bad-item-key.json"
expect_freeze_fail "A〜P 以外の項目の補足を拒否" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-item-key.json"
printf '%s\n' '{"A": {"operational_evidence": [{"type": "gh_run_list", "ref": "ci.yml", "conclusions": {"success": -1}}]}}' > "$WORK/bad-ops.json"
expect_freeze_fail "運用証拠の要素の書式の誤り（負の件数）を拒否" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/bad-ops.json"
printf '%s\n' '{"G": {"external": "問いかけ未実施"}, "H": {"pending_reason": "ラベルの取得に失敗", "external": "未回答"}}' > "$WORK/ext-items.json"
"$PY" "$FREEZE" --scores "$WORK/scores.json" --evidence "$WORK/evidence.json" --items "$WORK/ext-items.json" --out "$WORK/ext-result.json" > /dev/null
check_json "凍結: 外部運用の確認状態（問いかけ未実施・未回答）をそのまま写す" "$WORK/ext-result.json" '.items.G.external == "問いかけ未実施" and .items.H.external == "未回答"'
printf '%s\n' '{"A":3}' > "$WORK/short.json"
expect_freeze_fail "項目の欠けたスコアを拒否" --scores "$WORK/short.json" --evidence "$WORK/evidence.json"

# --- check_advice.py ------------------------------------------------------------
# 現在: G=2（全体の最小値）、C=3。目指す状態は G→3、C→4。良くしたい KVA は A2I。O は「上げなくてよい」
cat > "$WORK/profile.json" <<'JSON'
{
  "schema": "ai-sdlc-context-profile/1",
  "repository": "example/repo",
  "answered_at": "2026-12-05",
  "storage": "テスト用",
  "answers": {
    "strategic_goal": {"value": "リリース後の不具合を減らしたい", "source": "declared", "origin": "問診"},
    "focus_kva": {"value": ["A2I"], "source": "declared", "origin": "問診"},
    "item_targets": {"value": {"G": 3, "C": 4}, "source": "declared", "origin": "問診"},
    "capacity_hours_per_week": {"value": 4, "source": "declared", "origin": "問診"},
    "horizon": {"value": "2027-01", "source": "declared", "origin": "問診"},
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
    {id: "1", title: "障害の Issue に AI がログを要約して対応手順を書く", target_items: ["G"], kva: ["A2I"],
     hypothesis: "障害の起票時に AI の要約を付ければ、要約付きの障害記録が窓内に溜まる",
     evidence_keys: ["g.incident_labeled_issues_count"],
     success_measure: "g.incident_labeled_issues_count >= 3（窓内）",
     guardrail: {measure: "CI の月間実行時間", stop_condition: "無料枠の 8 割を超えたら止める"},
     decider: "external", decider_note: "CI の予算はインフラ担当の承認が要る",
     assumptions: ["production_users", "cost_constraints"], size: "S", depends_on: [],
     rationale: "G の次のレベルの基準文に照らして、証拠キー g.incident_labeled_issues_count が動く"},
    {id: "2", title: "ADR の番号の重複を pre-commit で止める", target_items: ["C"], kva: ["A2I"],
     hypothesis: "重複を commit 前に止めれば、窓内の重複が 0 のまま保てる",
     evidence_keys: ["c.adr_duplicates"], success_measure: "c.adr_duplicates == [] を窓内で維持",
     guardrail: {measure: "commit の所要時間", stop_condition: "検査で 10 秒以上かかるようになったら見直す"},
     decider: "team", assumptions: ["capacity_hours_per_week"], size: "S", depends_on: [], rationale: "小さく始められる"}
  ],
  avoid: [{title: "監視の設定ファイルだけを置く", target_items: ["G"], reason: "運用実績が伴わない"}],
  unverified_assumptions: ["cost_constraints"],
  scoring_questions: []
}' > "$WORK/advice.json"

run_check() {
  local advice="$1" prof="${2:-}" prev="${3:-}"
  "$PY" "$CHECK" --result "$WORK/result.json" --advice "$advice" ${prof:+--profile "$prof"} ${prev:+--previous-advice "$prev"} > "$WORK/check.out" 2> "$WORK/check.err"
}
expect_ok() {
  local desc="$1"; shift
  run_check "$@"
  local rc=$?
  if [ "$rc" = "0" ]; then pass "検査: $desc"; else fail "検査: ${desc}（終了コード ${rc}）"; sed 's/^/     /' "$WORK/check.out" | head -20; fi
}

expect_ok "制約を守った助言は終了コード 0" "$WORK/advice.json" "$WORK/profile.json"
check_json "検査: 違反なし" "$WORK/check.out" '.ok == true and .violations == []'
check_json "検査: 候補は目指す状態が現在より上の項目だけ" "$WORK/check.out" '(.candidates | keys) == ["C", "G"]'
check_json "検査: 遅延コストの代理値（価値 2 + 最小値 1）" "$WORK/check.out" '.candidates.G.cost_of_delay == 3 and .candidates.C.cost_of_delay == 2'
check_json "検査: 優先度は遅延コストの代理値 ÷ 規模" "$WORK/check.out" '.ranking == [{"id":"1","cost_of_delay":3,"size":"S","priority":3,"dependents":0},{"id":"2","cost_of_delay":2,"size":"S","priority":2,"dependents":0}]'
check_json "検査: 候補に現在の証拠の値を付ける" "$WORK/check.out" '.candidates.G.current_values["g.incident_labeled_issues_count"] == 2'
check_json "検査: 閾値のある成功の判定は警告しない" "$WORK/check.out" '(any(.warnings[]; .rule == "success-threshold") | not)'
check_json "検査: 時間の予算を計算する" "$WORK/check.out" '.meta.hours_budget > 15 and .meta.hours_planned_upper_bound == 8 and (any(.warnings[]; .rule == "capacity") | not)'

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
expect_violation "項目名と数字だけで昇格を断言している" no-level-assertion '.actions[0].rationale = "この施策で G が 3 に上がる"'
expect_violation "英語で昇格を断言している" no-level-assertion '.actions[0].title = "This will reach level 3"'
expect_violation "N/A の項目を対象にしている" target '.actions[0].target_items = ["M"]'
expect_violation "保留の項目を対象にしている" target '.actions[0].target_items = ["H"]'
expect_violation "上げなくてよいと申告された項目を対象にしている" respect-profile '.actions[1].target_items = ["O"] | .actions[1].kva = ["CV"] | .actions[1].evidence_keys = ["o.value_metric_mentions_count"] | .actions[1].success_measure = "o.value_metric_mentions_count >= 5"'
expect_violation "目指す状態に無い項目を対象にしている" candidate '.actions[1].target_items = ["D"] | .actions[1].kva = ["T2M"]'
expect_violation "仮説が無い" hypothesis 'del(.actions[0].hypothesis)'
expect_violation "成功の判定に証拠キーが無い" success-measure '.actions[0].success_measure = "監視を入れる"'
expect_violation "悪化を見張る指標・中止の条件が無い" guardrail '.actions[0].guardrail = {measure: "CI の時間"}'
expect_violation "KVA が対象項目と重ならない" kva '.actions[0].kva = ["T2M"]'
expect_violation "KVA が 4 つ以外" kva '.actions[0].kva = ["Speed"]'
expect_violation "外の判断が要るのに誰の判断か書いていない" decider 'del(.actions[0].decider_note)'
expect_violation "規模が S・M・L 以外" size '.actions[0].size = "XL"'
expect_violation "優先度の低い施策を前に置いている" order '.actions |= [.[1], .[0]]'
expect_violation "証拠 JSON に無いキーを使っている" evidence-keys '.actions[0].evidence_keys = ["g.no_such_key"]'
expect_violation "推測の回答に頼る前提が未確認の一覧に無い" assumptions '.unverified_assumptions = []'
expect_violation "プロファイルに無い前提を使っている" assumptions '.actions[0].assumptions = ["team_size"]'
expect_violation "プロファイルなしのモードで前提を使っている" assumptions '.mode = "no-profile" | .basis.profile_sha256 = null' none
expect_violation "プロファイルなしのモードで最小値でない項目を対象にしている" candidate '.mode = "no-profile" | .basis.profile_sha256 = null | .actions[].assumptions = [] | .unverified_assumptions = []' none
expect_violation "やらない方がよいことの欄が無い" avoid 'del(.avoid)'
expect_violation "存在しない施策に依存している" depends-on '.actions[1].depends_on = ["9"]'
expect_violation "プロファイルありなのにプロファイルを渡していない" mode '.' none

# 施策を書く前に、施策が空の助言で候補の項目を取れる（SKILL.md 手順 3）
jq '.actions = [] | .unverified_assumptions = []' "$WORK/advice.json" > "$WORK/empty.json"
expect_ok "施策が空でも検査でき、候補の項目を返す" "$WORK/empty.json" "$WORK/profile.json"
check_json "検査: 施策が空でも候補と理由を返す" "$WORK/check.out" '.candidates.G.why | test("目指す状態")'

# 依存先を前に置くのは、優先度が低くても可
jq '.actions |= [.[1], (.[0] | .depends_on = ["2"])]' "$WORK/advice.json" > "$WORK/dep.json"
expect_ok "依存先なら優先度の低い施策を前に置ける" "$WORK/dep.json" "$WORK/profile.json"

# プロファイルなしのモード: 最小値の項目への施策だけで、前提を使わなければ通る
jq '.mode = "no-profile" | .basis.profile_sha256 = null | .actions = [.actions[0] | .assumptions = []] | .unverified_assumptions = []' "$WORK/advice.json" > "$WORK/noprof.json"
expect_ok "プロファイルなしのモードで最小値の項目だけなら通る" "$WORK/noprof.json" ""
check_json "検査: プロファイルなしの候補は最小値の項目だけ" "$WORK/check.out" '(.candidates | keys) == ["G"]'

# 規模の合計が使える時間を超えたら警告（違反ではない）
jq '.actions[].size = "L"' "$WORK/advice.json" > "$WORK/big.json"
expect_ok "規模の超過は違反にしない" "$WORK/big.json" "$WORK/profile.json"
check_json "検査: 規模の超過は警告にする" "$WORK/check.out" 'any(.warnings[]; .rule == "capacity")'

# 目指す状態が推測のままなら、優先度の計算に使わず警告する
jq '.answers.item_targets.source = "inferred"' "$WORK/profile.json" > "$WORK/profile-inferred.json"
jq --arg p "$(sha256 "$WORK/profile-inferred.json")" '.basis.profile_sha256 = $p' "$WORK/advice.json" > "$WORK/adv-inferred.json"
run_check "$WORK/adv-inferred.json" "$WORK/profile-inferred.json"
check_json "検査: 推測の目指す状態は使わず警告する" "$WORK/check.out" 'any(.warnings[]; .rule == "priority-input") and .meta.item_targets_used == false'

# 対象項目の参照する証拠キーを含まないときは警告（違反ではない）
jq '.actions[0].evidence_keys = ["f.deploy_runs"] | .actions[0].success_measure = "f.deploy_runs.deploy.yml.success >= 5"' "$WORK/advice.json" > "$WORK/warn.json"
expect_ok "参照キー外の証拠キーは違反にしない" "$WORK/warn.json" "$WORK/profile.json"
check_json "検査: 参照キー外の証拠キーは警告にする" "$WORK/check.out" 'any(.warnings[]; .rule == "evidence-keys")'

# 成功の判定に閾値（数値か比較の式）が無ければ警告（違反ではない）
jq '.actions[0].success_measure = "g.incident_labeled_issues_count のすべてで本文が空でない"' "$WORK/advice.json" > "$WORK/nothreshold.json"
expect_ok "閾値の無い成功の判定は違反にしない" "$WORK/nothreshold.json" "$WORK/profile.json"
check_json "検査: 閾値の無い成功の判定は警告にする" "$WORK/check.out" 'any(.warnings[]; .rule == "success-threshold")'

# 観測された問題の申告は遅延コストの代理値に 1 足す
jq '.answers.observed_problems = {value: [{item: "C", problem: "ADR の番号が重複した"}], source: "declared", origin: "問診"}' "$WORK/profile.json" > "$WORK/profile-obs.json"
jq --arg p "$(sha256 "$WORK/profile-obs.json")" '.basis.profile_sha256 = $p | .actions |= [.[1], .[0]]' "$WORK/advice.json" > "$WORK/adv-obs.json"
expect_ok "観測された問題のある項目を先に置ける" "$WORK/adv-obs.json" "$WORK/profile-obs.json"
check_json "検査: 観測された問題で遅延コストの代理値が上がる" "$WORK/check.out" '.candidates.C.observed == 1 and .candidates.C.cost_of_delay == 3 and (.candidates.C.why | test("観測"))'
jq '.answers.observed_problems.source = "inferred"' "$WORK/profile-obs.json" > "$WORK/profile-obs-inf.json"
jq --arg p "$(sha256 "$WORK/profile-obs-inf.json")" '.basis.profile_sha256 = $p' "$WORK/advice.json" > "$WORK/adv-obs-inf.json"
run_check "$WORK/adv-obs-inf.json" "$WORK/profile-obs-inf.json"
check_json "検査: 推測の観測された問題は計算に使わない" "$WORK/check.out" '.candidates.C.observed == 0'

# 同点の並び：依存される施策を後に置いたら警告（違反ではない）
jq '.actions[1].target_items = ["G"] | .actions[1].evidence_keys = ["g.monitoring_configured"] | .actions[1].success_measure = "g.monitoring_configured == true"
    | .actions += [(.actions[0] | .id = "3" | .depends_on = ["2"])]' "$WORK/advice.json" > "$WORK/tie.json"
expect_ok "同点の並びは違反にしない" "$WORK/tie.json" "$WORK/profile.json"
check_json "検査: 同点で依存される施策が後なら警告する" "$WORK/check.out" 'any(.warnings[]; .rule == "order-tie") and (.ranking[1].dependents == 1)'

# 項目の表（問診の前に示す）
"$PY" "$CHECK" --result "$WORK/result.json" --show-items > "$WORK/items.out"
if [ "$?" = "0" ]; then pass "項目の表: 終了コード 0"; else fail "項目の表: 終了コード 0"; fi
check_json "項目の表: 名前・現在の点・次の基準文・最小値の印・現在の値" "$WORK/items.out" \
  '(.items | length) == 16 and (.items[] | select(.item == "G") | .overall_min == true and .score == 2 and (.next_criterion | test("ログ")) and .current_values["g.incident_labeled_issues_count"] == 2 and (.name | length) > 0)'

# 雛形の書き出し（--init）
"$PY" "$CHECK" --result "$WORK/result.json" --advice "$WORK/init.json" --profile "$WORK/profile.json" --init > "$WORK/init.out"
if [ "$?" = "0" ]; then pass "雛形: 終了コード 0"; else fail "雛形: 終了コード 0"; sed 's/^/     /' "$WORK/init.out" | head; fi
check_json "雛形: ハッシュを埋め、施策は空" "$WORK/init.json" ".basis.result_sha256 == \"$RESULT_SHA\" and .basis.profile_sha256 == \"$PROFILE_SHA\" and .mode == \"profile\" and .actions == [] and .avoid == []"
check_json "雛形: 続けて検査し、候補を返す" "$WORK/init.out" '.ok == true and (.candidates | keys) == ["C", "G"] and .init.advice != null'
"$PY" "$CHECK" --result "$WORK/result.json" --advice "$WORK/init.json" --init > /dev/null 2>&1
if [ "$?" = "2" ]; then pass "雛形: 既にあるファイルは上書きしない（終了コード 2）"; else fail "雛形: 既にあるファイルは上書きしない（終了コード 2）"; fi
"$PY" "$CHECK" --result "$WORK/result.json" --advice "$WORK/init-noprof.json" --init > "$WORK/init.out"
check_json "雛形: プロファイルなしなら no-profile" "$WORK/init-noprof.json" '.mode == "no-profile" and .basis.profile_sha256 == null'

# 前回の助言の結果の記録（followup）
jq '.followup = [
  {action_id: "1", adopted: "yes", result: "met", evidence: "g.incident_labeled_issues_count = 4", next: "continue"},
  {action_id: "2", adopted: "partial", result: "not_met", evidence: "c.adr_duplicates = [\"0012\"]", next: "revise"}]' "$WORK/advice.json" > "$WORK/next.json"
expect_ok "前回の施策すべてに結果があれば通る" "$WORK/next.json" "$WORK/profile.json" "$WORK/advice.json"
jq '.followup |= .[:1]' "$WORK/next.json" > "$WORK/next-missing.json"
run_check "$WORK/next-missing.json" "$WORK/profile.json" "$WORK/advice.json"
check_json "検査: 前回の施策の結果が欠けていたら違反（followup）" "$WORK/check.out" 'any(.violations[]; .rule == "followup")'
jq '.followup[1] |= del(.next)' "$WORK/next.json" > "$WORK/next-nonext.json"
run_check "$WORK/next-nonext.json" "$WORK/profile.json" "$WORK/advice.json"
check_json "検査: 未達なのに次の手が無ければ違反（followup）" "$WORK/check.out" 'any(.violations[]; .rule == "followup")'
jq '.followup[0].evidence = "記録が増えた"' "$WORK/next.json" > "$WORK/next-noev.json"
run_check "$WORK/next-noev.json" "$WORK/profile.json" "$WORK/advice.json"
check_json "検査: 判定の根拠に証拠キーが無ければ違反（followup）" "$WORK/check.out" 'any(.violations[]; .rule == "followup")'

# KVA の対応表
check_json "KVA の対応表: A〜P の全項目が CV・UV・T2M・A2I に対応している" "$ROOT/skills/advising-ai-sdlc-improvements/references/kva-map.json" \
  '(.items | keys) == ["A","B","C","D","E","F","G","H","I","J","K","L","M","N","O","P"] and ([.items[][]] | all(. as $k | ["CV","UV","T2M","A2I"] | index($k)))'

# 入力の誤りは終了コード 2
"$PY" "$CHECK" --result "$WORK/missing.json" --advice "$WORK/advice.json" > /dev/null 2>&1
if [ "$?" = "2" ]; then pass "検査: 存在しない結果ファイルは終了コード 2"; else fail "検査: 存在しない結果ファイルは終了コード 2"; fi

if [ "$FAILED" -ne 0 ]; then echo "テストに失敗しました"; exit 1; fi
echo "すべてのテストに合格しました"

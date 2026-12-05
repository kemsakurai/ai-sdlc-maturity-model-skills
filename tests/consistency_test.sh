#!/usr/bin/env bash
# リポジトリ内のファイル間の整合性を検査する。
# - 版番号: plugin.json / テンプレート（Python 版と凍結した bash 版）/ criteria.md / evidence-keys.md / CHANGELOG.md の先頭の版がそろっている
# - 証拠キー: テンプレート（Python 版と bash 版）が emit するキー、evidence-keys.md の表、criteria.md の「参照する証拠キー」が一致する
# - プラグイン定義: JSON として正しく、参照するスキルのディレクトリに SKILL.md がある
#
# 使い方: bash tests/consistency_test.sh
# 必要なコマンド: bash, jq, grep, sed
set -u

# Windows ネイティブの jq.exe は出力の改行を CRLF にするので、LF のまま出させる（-b は Windows のときだけ付ける）。
# 子プロセス（偽の gh など）でも効くように export する
case "${OSTYPE:-}" in msys*|cygwin*|win32*) jq() { command jq -b "$@"; }; export -f jq ;; esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL_DIR="$ROOT/skills/assessing-ai-sdlc-maturity"
TPL="$SKILL_DIR/templates/collect_evidence.template.py"
# 凍結した bash 版（差分テストの比較対象）。版とキーは Python 版とそろえる
TPL_SH="$SKILL_DIR/templates/collect-evidence.template.sh"

FAILED=0
pass() { printf 'ok   - %s\n' "$1"; }
fail() { printf 'FAIL - %s\n' "$1"; FAILED=1; }

# --- プラグイン定義 -----------------------------------------------------------
for f in .claude-plugin/plugin.json .claude-plugin/marketplace.json; do
  if jq -e . "$ROOT/$f" >/dev/null 2>&1; then pass "$f は正しい JSON"; else fail "$f は正しい JSON"; fi
done
while IFS= read -r p; do
  if [ -f "$ROOT/$p/SKILL.md" ]; then pass "plugin.json の skills: $p に SKILL.md がある"; else fail "plugin.json の skills: $p に SKILL.md がある"; fi
done < <(jq -r '.skills[]' "$ROOT/.claude-plugin/plugin.json")

# --- 版番号 -------------------------------------------------------------------
V_PLUGIN="$(jq -r .version "$ROOT/.claude-plugin/plugin.json")"
V_SKILL="$(sed -nE 's/^SKILL_VERSION = "([^"]+)"/\1/p' "$TPL")"
V_CRIT_TPL="$(sed -nE 's/^CRITERIA_VERSION = "([^"]+)"/\1/p' "$TPL")"
V_TPL_HEADER="$(sed -nE 's/.*criteria\.md ([0-9]+\.[0-9]+\.[0-9]+) 準拠.*/\1/p' "$TPL")"
V_SH_SKILL="$(sed -nE 's/^SKILL_VERSION="([^"]+)"/\1/p' "$TPL_SH")"
V_SH_CRIT="$(sed -nE 's/^CRITERIA_VERSION="([^"]+)"/\1/p' "$TPL_SH")"
V_SH_HEADER="$(sed -nE 's/.*criteria\.md ([0-9]+\.[0-9]+\.[0-9]+) 準拠.*/\1/p' "$TPL_SH")"
V_CRITERIA="$(sed -nE '1s/^# 判定基準シート ([0-9]+\.[0-9]+\.[0-9]+)$/\1/p' "$SKILL_DIR/criteria.md")"
V_KEYS_DOC="$(sed -nE 's/.*"skill_version": "([^"]+)".*/\1/p' "$SKILL_DIR/references/evidence-keys.md")"
V_CHANGELOG="$(sed -nE 's/^## \[([0-9]+\.[0-9]+\.[0-9]+)\].*/\1/p' "$ROOT/CHANGELOG.md" | head -1)"

echo "     plugin.json=$V_PLUGIN SKILL_VERSION=$V_SKILL CRITERIA_VERSION=$V_CRIT_TPL template-header=$V_TPL_HEADER bash-template=$V_SH_SKILL/$V_SH_CRIT/$V_SH_HEADER criteria.md=$V_CRITERIA evidence-keys.md=$V_KEYS_DOC CHANGELOG=$V_CHANGELOG"
ALL_SAME=1
for v in "$V_SKILL" "$V_CRIT_TPL" "$V_TPL_HEADER" "$V_SH_SKILL" "$V_SH_CRIT" "$V_SH_HEADER" "$V_CRITERIA" "$V_KEYS_DOC" "$V_CHANGELOG"; do
  [ "$v" = "$V_PLUGIN" ] || ALL_SAME=0
done
if [ -n "$V_PLUGIN" ] && [ "$ALL_SAME" = "1" ]; then pass "版番号がすべてのファイルでそろっている"; else fail "版番号がすべてのファイルでそろっている"; fi

# --- 証拠キー -----------------------------------------------------------------
# キーを出力する関数（emit / emit_gh_failure / gh_int_key / label_key）の第 1 引数を拾う
KEYS_TPL="$(grep -oE '(emit|emit_gh_failure|gh_int_key|label_key)\("[a-p]\.[a-z0-9_]+"' "$TPL" | sed -E 's/^[a-z_]+\("(.*)"$/\1/' | sort -u)"
KEYS_SH="$(grep -oE '(emit|emit_gh_failure|gh_int_key|label_key) "[a-p]\.[a-z0-9_]+"' "$TPL_SH" | sed -E 's/^[a-z_]+ "(.*)"$/\1/' | sort -u)"
KEYS_DOC="$(grep -oE '^\| `[a-p]\.[a-z0-9_]+`' "$SKILL_DIR/references/evidence-keys.md" | sed -E 's/^\| `(.*)`/\1/' | sort -u)"
KEYS_CRIT="$(grep -E '^参照する証拠キー' "$SKILL_DIR/criteria.md" | grep -oE '`[a-p]\.[a-z0-9_]+`' | tr -d '`' | sort -u)"

N_TPL="$(printf '%s\n' "$KEYS_TPL" | grep -c .)"
echo "     template=$N_TPL evidence-keys.md=$(printf '%s\n' "$KEYS_DOC" | grep -c .) criteria.md=$(printf '%s\n' "$KEYS_CRIT" | grep -c .)"
if [ "$KEYS_TPL" = "$KEYS_SH" ]; then pass "Python 版と bash 版のテンプレートのキーが一致"; else fail "Python 版と bash 版のテンプレートのキーが一致"; diff <(printf '%s\n' "$KEYS_TPL") <(printf '%s\n' "$KEYS_SH") | sed 's/^/     /'; fi
if [ "$KEYS_TPL" = "$KEYS_DOC" ]; then pass "テンプレートと evidence-keys.md のキーが一致"; else fail "テンプレートと evidence-keys.md のキーが一致"; diff <(printf '%s\n' "$KEYS_TPL") <(printf '%s\n' "$KEYS_DOC") | sed 's/^/     /'; fi
if [ "$KEYS_TPL" = "$KEYS_CRIT" ]; then pass "テンプレートと criteria.md のキーが一致"; else fail "テンプレートと criteria.md のキーが一致"; diff <(printf '%s\n' "$KEYS_TPL") <(printf '%s\n' "$KEYS_CRIT") | sed 's/^/     /'; fi

# --- 各スキルの SKILL.md の相対参照ファイル・見出しアンカー --------------------
# 本文中の `references/…`・`scripts/…`・`templates/…`・`criteria.md` と、`python3 scripts/…` 形式のコマンド中のスクリプトを検査する
for skill_dir in "$ROOT"/skills/*/; do
  skill_dir="${skill_dir%/}"
  skill="${skill_dir##*/}"
  REF_TARGETS="$( {
    grep -oE '`(criteria\.md|(references|scripts|templates)/[A-Za-z0-9_.-]+(#[^` ]+)?)( [^`]+)?`' "$skill_dir/SKILL.md" | sed -E 's/^`([^` ]+).*`$/\1/'
    grep -oE '`python3 scripts/[A-Za-z0-9_.-]+' "$skill_dir/SKILL.md" | sed -E 's/^`python3 //'
  } | sort -u)"
  while IFS= read -r ref; do
    [ -n "$ref" ] || continue
    ref_file="${ref%%#*}"
    if [ -f "$skill_dir/$ref_file" ]; then
      pass "$skill/SKILL.md の相対参照 $ref_file が存在する"
    else
      fail "$skill/SKILL.md の相対参照 $ref_file が存在する"
      continue
    fi
    if [ "$ref" != "$ref_file" ]; then
      ref_heading="${ref#*#}"
      if grep -qE "^#+ ${ref_heading}$" "$skill_dir/$ref_file"; then
        pass "$skill/SKILL.md の参照見出し $ref が存在する"
      else
        fail "$skill/SKILL.md の参照見出し $ref が存在する"
      fi
    fi
  done <<< "$REF_TARGETS"
  # frontmatter の name とディレクトリ名、plugin.json への登録
  if grep -qx "name: $skill" "$skill_dir/SKILL.md"; then pass "$skill/SKILL.md の name がディレクトリ名と一致"; else fail "$skill/SKILL.md の name がディレクトリ名と一致"; fi
  if jq -e --arg p "./skills/$skill" '.skills | index($p) != null' "$ROOT/.claude-plugin/plugin.json" >/dev/null; then pass "plugin.json に $skill が登録されている"; else fail "plugin.json に $skill が登録されている"; fi
done

# --- JSON のテンプレート ------------------------------------------------------
for f in "$ROOT"/skills/*/templates/*.json; do
  [ -e "$f" ] || continue
  if jq -e . "$f" >/dev/null 2>&1; then pass "${f#"$ROOT"/} は正しい JSON"; else fail "${f#"$ROOT"/} は正しい JSON"; fi
done

# --- README（英語版と日本語版） -----------------------------------------------
N_H2_EN="$(grep -c '^## ' "$ROOT/README.md")"
N_H2_JA="$(grep -c '^## ' "$ROOT/README.ja.md")"
echo "     README.md=$N_H2_EN README.ja.md=$N_H2_JA (## 見出しの数)"
if [ "$N_H2_EN" = "$N_H2_JA" ]; then pass "README.md と README.ja.md の ## 見出しの数が一致"; else fail "README.md と README.ja.md の ## 見出しの数が一致"; fi
if grep -qF '(README.ja.md)' "$ROOT/README.md"; then pass "README.md から README.ja.md へのリンクがある"; else fail "README.md から README.ja.md へのリンクがある"; fi
if grep -qF '(README.md)' "$ROOT/README.ja.md"; then pass "README.ja.md から README.md へのリンクがある"; else fail "README.ja.md から README.md へのリンクがある"; fi

if [ "$FAILED" -ne 0 ]; then echo "テストに失敗しました"; exit 1; fi
echo "すべてのテストに合格しました"

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""collect_evidence.template.py の回帰テスト（template_test.sh の Python 版。期待値は同じ）。

境界ケースを入れた使い捨ての git リポジトリを作り、テンプレートから生成したスクリプトの出力を検査する。
GitHub API には触れない。偽の gh（tests/fake_gh.py）を COLLECT_EVIDENCE_GH で渡し、成功・一時的な失敗・継続的な失敗を再現する。

使い方: python3 tests/collector_test.py
必要なもの: Python 3.8 以上、git (2.22 以上)。jq・bash は要らない（Windows でもそのまま動く）。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collector_fixture as fx  # noqa: E402

FAILED = False


def ok(desc: str) -> None:
    print("ok   - " + desc)


def ng(desc: str, detail: str = "") -> None:
    global FAILED
    FAILED = True
    print("FAIL - " + desc)
    if detail:
        for line in detail.rstrip("\n").split("\n"):
            print("     " + line)


def check(desc: str, cond_fn, doc) -> None:
    try:
        cond = cond_fn(doc)
    except Exception as e:  # 想定外の形でも、テストとして失敗にする
        cond = False
        desc = desc + " (" + type(e).__name__ + ": " + str(e) + ")"
    if cond:
        ok(desc)
    else:
        ng(desc)


def ev(doc: dict, key: str) -> dict:
    return doc["evidence"][key]


def val(doc: dict, key: str):
    return doc["evidence"][key]["value"]


class Env:
    def __init__(self, work: str) -> None:
        self.work = work
        self.counter = os.path.join(work, "gh-calls")
        self.log = os.path.join(work, "gh-log")

    def reset_gh(self) -> None:
        for f in (self.counter, self.log):
            if os.path.exists(f):
                os.remove(f)

    def gh_calls(self) -> int:
        try:
            with open(self.counter, encoding="utf-8") as f:
                return int(f.read().strip() or 0)
        except OSError:
            return 0

    def gh_log(self) -> list:
        try:
            with open(self.log, encoding="utf-8") as f:
                return f.read().splitlines()
        except OSError:
            return []

    def run(self, script: str, args: list, mode: str = "unauth", extra_env=None, path=None, fake_gh=True, cwd=None):
        env = fx.git_env(self.work)
        env.update({"FAKE_GH_MODE": mode, "FAKE_GH_COUNTER": self.counter, "FAKE_GH_LOG": self.log, "GH_RETRY_SLEEP": "0"})
        env.pop("GH_REPO", None)
        if fake_gh:
            env["COLLECT_EVIDENCE_GH"] = fx.FAKE_GH
        else:
            env.pop("COLLECT_EVIDENCE_GH", None)
        if path is not None:
            env["PATH"] = path
        env.update(extra_env or {})
        p = subprocess.run([sys.executable, script] + args, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        try:
            doc = json.loads(out) if out.strip() else None
        except ValueError:
            doc = None
        return p.returncode, doc, out, err


def only_warnings(err: str) -> bool:
    return all(re.match(r"^警告: |^  - ", line) for line in err.splitlines())


def main() -> int:
    work = tempfile.mkdtemp()
    try:
        return run_tests(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_tests(work: str) -> int:
    e = Env(work)
    # --- テンプレートから 2 通りのスクリプトを生成する ---------------------------
    default = os.path.join(work, "default.py")
    example = os.path.join(work, "example.py")
    fx.generate(fx.PY_TPL, default)
    fx.generate(fx.PY_TPL, example, {
        "TEST_FILE_FIND_EXPR": '-name "test_*.py" -o -name "*.test.ts" -o -name "*_test.go"',
        "TEST_CASE_REGEX": r"def test_|it\(|test\(",
    })
    for name, path in (("default", default), ("example", example)):
        p = subprocess.run([sys.executable, "-m", "py_compile", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode == 0:
            ok(name + ": py_compile")
        else:
            ng(name + ": py_compile", p.stderr.decode("utf-8", "replace"))

    repo = fx.build_repo(work)
    env_git = fx.git_env(work)

    def g(*a):
        return fx.git(repo, *a, env=env_git)

    # --- 実行して検査する ---------------------------------------------------
    results = {}
    for name, path in (("default", default), ("example", example)):
        rc, doc, out, err = e.run(path, [repo])
        results[name] = doc
        if doc is None:
            ng(name + ": JSON を出力する", err)
            continue
        if only_warnings(err):
            ok(name + ": stderr は警告だけ")
        else:
            ng(name + ": stderr は警告だけ", err)
        v = name
        check(v + ": 証拠キーが %d 個" % fx.N_KEYS, lambda d: len(d["evidence"]) == fx.N_KEYS, doc)
        check(v + ": header の版がそろっている", lambda d: d["header"]["skill_version"] == d["header"]["criteria_version"], doc)
        check(v + ": c.adr_count は索引・テンプレートを除き、日本語名も数える", lambda d: val(d, "c.adr_count") == 5, doc)
        check(v + ": 日本語名の文書を o.value_metric_mentions_count で数える", lambda d: val(d, "o.value_metric_mentions_count") == 1, doc)
        check(v + ": c.adr_duplicates は番号 3 だけ", lambda d: val(d, "c.adr_duplicates") == ["3"], doc)
        check(v + ": c.arch_lint_enforced（pre-commit のみ）", lambda d: val(d, "c.arch_lint_enforced") is True, doc)
        check(v + ": h.data_integrity_gate_configured", lambda d: val(d, "h.data_integrity_gate_configured") is True, doc)
        check(v + ": e.test_files_count は worktree と未追跡を除く", lambda d: val(d, "e.test_files_count") == 1, doc)
        check(v + ": e.test_cases_count（ファイル 1 件）", lambda d: val(d, "e.test_cases_count") == 2, doc)
        check(v + ": JVM のカバレッジ下限を検出", lambda d: val(d, "e.coverage_gate_configured") is True, doc)
        check(v + ": f.rollback_doc_present（2 件中 1 件）", lambda d: val(d, "f.rollback_doc_present") is True, doc)
        check(v + ": f.smoke_steps", lambda d: val(d, "f.smoke_steps") == 1, doc)
        check(v + ": 未追跡の監視設定は数えない", lambda d: val(d, "g.monitoring_configured") is False, doc)
        check(v + ": d.pr_commit_ratio_window（squash と merge の混在）", lambda d: val(d, "d.pr_commit_ratio_window") == 0.4, doc)
        check(v + ": 窓内にコミットがあれば note は付かない",
              lambda d: "note" not in ev(d, "d.pr_commit_ratio_window") and "note" not in ev(d, "d.commits_window"), doc)
        check(v + ": k.coauthored_count は AI の共著者だけ", lambda d: val(d, "k.coauthored_count") == 2, doc)
        check(v + ": k.coauthored_by_model",
              lambda d: sorted(m["model"] for m in val(d, "k.coauthored_by_model")) == ["Claude Opus", "GitHub Copilot"], doc)
        check(v + ": k.coauthored_ratio_window はマージコミットを除く", lambda d: val(d, "k.coauthored_ratio_window") == 0.4, doc)
        check(v + ": i.local_guardrail_hooks_count", lambda d: val(d, "i.local_guardrail_hooks_count") == 1, doc)
        check(v + ": i.agent_hooks_count", lambda d: val(d, "i.agent_hooks_count") == 2, doc)
        check(v + ": i.agent_permission_denies_count", lambda d: val(d, "i.agent_permission_denies_count") == 3, doc)
        check(v + ": 実名がそのまま出る（匿名化なし）",
              lambda d: d["header"]["authors_anonymized"] is False and d["header"]["authors_top5"][0]["author"] == "Alice Example", doc)
        check(v + ": .mailmap で名寄せして単独メンテナ",
              lambda d: len(d["header"]["authors_top5"]) == 1 and d["header"]["single_author"] is True
              and d["header"]["single_author_basis"] == "commit_authors", doc)
        check(v + ": header.last_commit_date", lambda d: re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", d["header"]["last_commit_date"]), doc)
        check(v + ": header.evaluated_ref", lambda d: (lambda r: r["branch"] == "main" and r["sha"] == d["header"]["head_sha"]
                                                       and r["default_branch"] is None and r["behind_default"] is None
                                                       and r["uncommitted_changes"] is False)(d["header"]["evaluated_ref"]), doc)
        check(v + ": framework_checked_at は指定が無ければ null", lambda d: d["header"]["framework_checked_at"] is None, doc)
        check(v + ": Copilot のパス別指示書を A で検出", lambda d: ".github/instructions" in val(d, "a.agent_instruction_files"), doc)
        check(v + ": 未追跡の AGENTS.md は数えない", lambda d: "AGENTS.md" not in val(d, "a.agent_instruction_files"), doc)
        check(v + ": a.skills_count（.github/skills のディレクトリと symlink。README は数えない）", lambda d: val(d, "a.skills_count") == 2, doc)
        check(v + ": a.rule_files_count（.mdc と .instructions.md）", lambda d: val(d, "a.rule_files_count") == 2, doc)
        check(v + ": a.rule_change_commits_window", lambda d: val(d, "a.rule_change_commits_window") == 1, doc)
        check(v + ": ルート直下の PR テンプレートを検出",
              lambda d: val(d, "b.pr_template_exists") is True and val(d, "b.issue_template_exists") is False, doc)
        check(v + ": Copilot のパス別指示書を I で検出", lambda d: ".github/instructions" in val(d, "i.tool_integration_files"), doc)
        check(v + ": Copilot のパス別指示書で J が true", lambda d: val(d, "j.governance_docs_present") is True, doc)
        check(v + ": header.config に設定ブロックの全項目", lambda d: len(d["header"]["config"]) == 27, doc)
        check(v + ": header.preflight は Python で動いたことを示す",
              lambda d: d["header"]["preflight"]["runtime"] == "python" and d["header"]["preflight"]["python_version"] is not None, doc)
    check("default: header.config は空文字（既定値）", lambda d: d["header"]["config"]["TEST_FILE_FIND_EXPR"] == "", results["default"])
    check("example: header.config に埋めた値が残る",
          lambda d: d["header"]["config"]["TEST_FILE_FIND_EXPR"] == '-name "test_*.py" -o -name "*.test.ts" -o -name "*_test.go"',
          results["example"])

    # 設定ブロックを埋めずにテンプレートをそのまま動かしたら、既定値を使い、警告を出す
    rc, doc, _, err = e.run(fx.PY_TPL, [repo])
    check("テンプレートのまま: 既定値で動く", lambda d: d is not None and d["header"]["config"]["ADR_DIR"] == "" and val(d, "c.adr_count") == 5, doc)
    if "設定ブロックに埋めていない項目" in err:
        ok("テンプレートのまま: 警告を出す")
    else:
        ng("テンプレートのまま: 警告を出す", err)

    # 解釈できない find の式はエラーにする
    bad_find = os.path.join(work, "bad-find.py")
    fx.generate(fx.PY_TPL, bad_find, {"TEST_FILE_FIND_EXPR": "-newer x"})
    rc, doc, _, err = e.run(bad_find, [repo])
    if rc == 1 and "TEST_FILE_FIND_EXPR" in err:
        ok("解釈できない find の式はエラー")
    else:
        ng("解釈できない find の式はエラー", "rc=%d\n%s" % (rc, err))

    # --framework-checked-at
    rc, doc, _, _ = e.run(default, [repo, "--framework-checked-at", "2026-09-01"])
    check("framework_checked_at を記録する", lambda d: d["header"]["framework_checked_at"] == "2026-09-01", doc)
    rc, _, _, _ = e.run(default, [repo, "--framework-checked-at", "9/1"])
    if rc != 0:
        ok("framework_checked_at の形式が違えばエラー")
    else:
        ng("framework_checked_at の形式が違えばエラー")

    # --out: 標準出力ではなくファイルに UTF-8 で書く（相対パスは呼び出し元のディレクトリから見る）
    # 呼び出し元のディレクトリを work にして相対パスで渡す（Windows では一時ディレクトリとチェックアウト先のドライブが違うことがある）
    rc, doc, out, _ = e.run(default, [repo, "--out", "out.json"], cwd=work)
    try:
        with open(os.path.join(work, "out.json"), encoding="utf-8") as f:
            out_doc = json.load(f)
    except (OSError, ValueError):
        out_doc = None
    if rc == 0 and out == "" and out_doc is not None and out_doc["evidence"]["c.adr_count"]["value"] == 5:
        ok("--out: ファイルに書き、標準出力には何も出さない")
    else:
        ng("--out: ファイルに書き、標準出力には何も出さない（rc=%d）" % rc)

    # --anonymize-authors
    rc, doc, out, _ = e.run(default, [repo, "--anonymize-authors"], mode="ok")
    check("anonymize: authors_anonymized が true", lambda d: d["header"]["authors_anonymized"] is True, doc)
    check("anonymize: 著者名が author-N になる", lambda d: [a["author"] for a in d["header"]["authors_top5"]] == ["author-1"], doc)
    check("anonymize: PR 作成者が pr-author-N になり、bot はそのまま",
          lambda d: (lambda a: a[0] == "app/copilot-swe-agent" and a[1].startswith("pr-author-"))(
              sorted(x["author"] for x in val(d, "l.pr_authors_window"))), doc)
    if re.search(r"Alice Example|alice-alt|bob", out):
        ng("anonymize: 出力に実名が残っていない")
    else:
        ok("anonymize: 出力に実名が残っていない")

    # --- 既定ブランチとのずれ -------------------------------------------------------
    # origin/main を 1 コミット先に進め、origin/HEAD を origin/main に向ける
    ahead = g("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "ahead")
    g("update-ref", "refs/remotes/origin/main", ahead)
    g("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    rc, doc, _, err = e.run(default, [repo])
    check("遅れ: behind_default が 1", lambda d: (lambda r: r["default_branch"] == "main" and r["is_default_branch"] is True
                                                 and r["behind_default"] == 1)(d["header"]["evaluated_ref"]), doc)
    if re.search(r"^警告: HEAD は origin/main より 1 コミット遅れています", err, re.M):
        ok("遅れ: stderr に警告が出る")
    else:
        ng("遅れ: stderr に警告が出る", err)
    # SKILL.md の手順どおり origin/main を取り出すと detached HEAD になる。それでも既定ブランチとみなす
    g("checkout", "-q", "--detach", ahead)
    rc, doc, _, err = e.run(default, [repo])
    check("detached HEAD（origin/main と同じ）: 既定ブランチとみなす",
          lambda d: (lambda r: r["branch"] is None and r["is_default_branch"] is True and r["behind_default"] == 0)(d["header"]["evaluated_ref"]), doc)
    if "既定ブランチ" in err:
        ng("detached HEAD（origin/main と同じ）: 警告を出さない", err)
    else:
        ok("detached HEAD（origin/main と同じ）: 警告を出さない")
    g("checkout", "-q", "main")
    g("checkout", "-q", "-b", "feature")
    rc, doc, _, err = e.run(default, [repo])
    check("別ブランチ: is_default_branch が false",
          lambda d: d["header"]["evaluated_ref"]["branch"] == "feature" and d["header"]["evaluated_ref"]["is_default_branch"] is False, doc)
    if re.search(r"^警告: 評価したのは既定ブランチ（main）ではなく feature です", err, re.M):
        ok("別ブランチ: stderr に警告が出る")
    else:
        ng("別ブランチ: stderr に警告が出る", err)
    g("checkout", "-q", "main")
    g("branch", "-q", "-D", "feature")
    # メインのチェックアウトで fetch → origin/main を worktree に取り出す手順でも、最後に fetch した日時が取れる
    wt = os.path.join(work, "wt")
    g("worktree", "add", "-q", "--detach", wt, "refs/remotes/origin/main")
    rc, doc, _, _ = e.run(default, [wt])
    check("worktree: fetch していなければ last_fetch_at は null", lambda d: d["header"]["evaluated_ref"]["last_fetch_at"] is None, doc)
    open(os.path.join(repo, ".git", "FETCH_HEAD"), "w").close()
    rc, doc, _, _ = e.run(default, [wt])
    check("worktree: メインのチェックアウトでの fetch の日時を取る",
          lambda d: re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T", d["header"]["evaluated_ref"]["last_fetch_at"]), doc)
    g("worktree", "remove", "--force", wt)
    os.remove(os.path.join(repo, ".git", "FETCH_HEAD"))
    g("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    g("update-ref", "-d", "refs/remotes/origin/main")

    # git log が失敗したら a.rule_change_commits_window は 0 ではなく null と note（不正なパス指定で失敗させる）
    bad = os.path.join(work, "bad-pathspec.py")
    fx.generate(fx.PY_TPL, bad, {"RULE_HISTORY_FILES": ":(bogus)x"})
    rc, doc, _, _ = e.run(bad, [repo])
    check("git log の失敗は null と note", lambda d: val(d, "a.rule_change_commits_window") is None
          and "git log failed" in ev(d, "a.rule_change_commits_window")["note"], doc)

    # --- gh の取得 ---------------------------------------------------------------
    # すべて成功: REST で取った値
    e.reset_gh()
    rc, doc, _, err = e.run(default, [repo], mode="ok")
    check("成功: gh_available が true", lambda d: d["header"]["gh_available"] is True and d["header"]["repository"] == "example/repo", doc)
    check("成功: collection_errors が空", lambda d: d["header"]["collection_errors"] == [], doc)
    check("成功: 件数は検索 API の total_count", lambda d: val(d, "b.issues_open_count") == 3 and ev(d, "b.issues_open_count")["limit"] is None, doc)
    check("成功: ラベルは PR を除いた Issue だけから数える",
          lambda d: val(d, "h.data_management_labels_count") == 1 and val(d, "p.roadmap_label_count") == 1, doc)
    check("成功: incident / postmortem ラベルの Issue", lambda d: val(d, "g.incident_labeled_issues_count") == 2, doc)
    check("成功: f.deploy_runs", lambda d: val(d, "f.deploy_runs")["deploy-a.yml"] == {"success": 2, "failure": 1}, doc)
    check("成功: l は GraphQL で取る", lambda d: "GraphQL" in ev(d, "l.pr_review_stats_window")["command"]
          and val(d, "l.pr_review_stats_window") == {"count": 2, "with_review": 2, "with_comments": 1, "avg_additions": 20}, doc)
    check("成功: l.ai_pr_stats_window（人の承認が AI のレビューより前なら数えない）",
          lambda d: val(d, "l.ai_pr_stats_window") == {"count": 2, "ai_authored": 1, "ai_reviewed": 2, "human_approved_after_ai_review": 1}, doc)
    if err.strip():
        ng("成功: stderr が空", err)
    else:
        ok("成功: stderr が空")
    if any(re.match(r"^(repo view|issue list)", line) for line in e.gh_log()):
        ng("成功: GraphQL を使う gh repo view / gh issue list を呼ばない")
    else:
        ok("成功: GraphQL を使う gh repo view / gh issue list を呼ばない")
    if any("--jq" in line or " -q " in line for line in e.gh_log()):
        ng("成功: gh の --jq / -q を使わない（jq に頼らない）")
    else:
        ok("成功: gh の --jq / -q を使わない（jq に頼らない）")

    # GraphQL が使えない（Claude Code on the web 等）: REST で全キーを取得できる。l は REST で取り直す
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [repo], mode="nographql", extra_env={"GH_RETRY_MAX": "3"})
    check("GraphQL なし: gh_available が true", lambda d: d["header"]["gh_available"] is True, doc)
    check("GraphQL なし: collection_errors が空", lambda d: d["header"]["collection_errors"] == [], doc)
    check("GraphQL なし: GitHub の 12 キーに null が無い", lambda d: all(val(d, k) is not None for k in fx.GH_KEYS), doc)
    check("GraphQL なし: l は REST で取る", lambda d: "REST" in ev(d, "l.pr_review_stats_window")["command"], doc)
    check("GraphQL なし: l.pr_review_stats_window",
          lambda d: val(d, "l.pr_review_stats_window") == {"count": 2, "with_review": 1, "with_comments": 1, "avg_additions": 20}, doc)
    check("GraphQL なし: bot のログインを app/<name> にそろえる",
          lambda d: sorted(val(d, "l.pr_authors_window"), key=lambda x: x["author"])
          == [{"author": "app/copilot-swe-agent", "count": 1}, {"author": "bob", "count": 1}], doc)
    check("GraphQL なし: l.ai_pr_stats_window",
          lambda d: val(d, "l.ai_pr_stats_window") == {"count": 2, "ai_authored": 1, "ai_reviewed": 1, "human_approved_after_ai_review": 1}, doc)
    n_pr_list = len([line for line in e.gh_log() if line.startswith("pr list")])
    if n_pr_list == 1:
        ok("GraphQL なし: 403 の gh pr list を再試行しない")
    else:
        ng("GraphQL なし: 403 の gh pr list を再試行しない（%d 回）" % n_pr_list)
    # 疎通確認 1 + ラベル 1 ページ + b×2 + f×2（ワークフロー 2 件）+ g + l（GraphQL 1 + 検索 1 + PR 2 件 × 2）+ m + n = 15
    if e.gh_calls() == 15:
        ok("GraphQL なし: gh の呼び出しは 15 回")
    else:
        ng("GraphQL なし: gh の呼び出しは 15 回（%d 回）" % e.gh_calls())

    # gh を使えない（未認証）: GitHub 由来の 12 キーが null + error。再試行はしない
    e.reset_gh()
    rc, unauth_doc, _, err = e.run(default, [repo], mode="unauth")
    doc = unauth_doc
    check("gh 使えない: gh_available が false", lambda d: d["header"]["gh_available"] is False, doc)
    check("gh 使えない: collection_errors が GitHub の 12 キー", lambda d: sorted(d["header"]["collection_errors"]) == fx.GH_KEYS, doc)
    check("gh 使えない: 値は 0 ではなく null", lambda d: all(val(d, k) is None for k in fx.GH_KEYS), doc)
    check("gh 使えない: error に理由が入る", lambda d: "gh auth login" in ev(d, "b.issues_open_count")["error"], doc)
    # Windows では gh の標準エラーが CRLF になる。理由は 1 行にし、\r を残さない
    check("gh 使えない: error に改行・\\r が残らない",
          lambda d: all("\r" not in v["error"] and "\n" not in v["error"] for v in d["evidence"].values() if v.get("error")), doc)
    check("gh 使えない: GitHub 以外のキーは取得できている",
          lambda d: len([k for k, v in d["evidence"].items() if v.get("error") is None]) == fx.N_LOCAL_KEYS, doc)
    if e.gh_calls() == 1:
        ok("gh 使えない: 最初の確認の 1 回しか gh を呼ばない")
    else:
        ng("gh 使えない: 最初の確認の 1 回しか gh を呼ばない（%d 回）" % e.gh_calls())
    if re.search(r"^警告: ", err, re.M):
        ok("gh 使えない: stderr に警告が出る")
    else:
        ng("gh 使えない: stderr に警告が出る")

    # 一時的な失敗: 再試行で全キーを取得できる
    for mode in ("flaky", "ratelimit"):
        e.reset_gh()
        rc, doc, _, err = e.run(default, [repo], mode=mode)
        check("一時的な失敗（%s）: gh_available が true" % mode, lambda d: d["header"]["gh_available"] is True, doc)
        check("一時的な失敗（%s）: collection_errors が空" % mode, lambda d: d["header"]["collection_errors"] == [], doc)
        check("一時的な失敗（%s）: 値が取れている" % mode,
              lambda d: val(d, "b.issues_open_count") == 3 and val(d, "h.data_management_labels_count") == 1, doc)
        check("一時的な失敗（%s）: f.deploy_runs" % mode, lambda d: val(d, "f.deploy_runs")["deploy-a.yml"] == {"success": 2, "failure": 1}, doc)
        if err.strip():
            ng("一時的な失敗（%s）: stderr が空" % mode, err)
        else:
            ok("一時的な失敗（%s）: stderr が空" % mode)

    # 継続的な失敗（502）: 疎通確認以外は GH_RETRY_MAX 回試して null + error
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [repo], mode="down", extra_env={"GH_RETRY_MAX": "2"})
    check("継続的な失敗: collection_errors が GitHub の 12 キー", lambda d: sorted(d["header"]["collection_errors"]) == fx.GH_KEYS, doc)
    check("継続的な失敗: error に HTTP 502", lambda d: "502" in ev(d, "n.retro_prs_window_count")["error"], doc)
    check("継続的な失敗: f.deploy_runs の error にワークフロー名", lambda d: ev(d, "f.deploy_runs")["error"].startswith("deploy-a.yml: "), doc)
    # 疎通確認 1 回 + gh を呼ぶ 9 か所（ラベル一覧・b×2・f・g・l の GraphQL・l の REST・m・n）× 2 回 = 19
    if e.gh_calls() == 19:
        ok("継続的な失敗: 1 か所あたり GH_RETRY_MAX 回だけ試す")
    else:
        ng("継続的な失敗: 1 か所あたり GH_RETRY_MAX 回だけ試す（%d 回）" % e.gh_calls())

    # 再試行しても直らない失敗（404）: 再試行しない
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [repo], mode="notfound", extra_env={"GH_RETRY_MAX": "3"})
    check("404: collection_errors が GitHub の 12 キー", lambda d: sorted(d["header"]["collection_errors"]) == fx.GH_KEYS, doc)
    if e.gh_calls() == 10:
        ok("404: 再試行しない（1 か所 1 回）")
    else:
        ng("404: 再試行しない（1 か所 1 回。実際は %d 回）" % e.gh_calls())

    # --- 変更履歴のフラグメント（CHANGELOG_FRAGMENT_DIR） ------------------------------
    # 直下の .md（README は除く）を 1 ファイル 1 行として n に足し、定量的な改善の行を o に足す。設定しなければ数えない
    fx.write(os.path.join(repo, "changes", "README.md"), "3 秒短縮のように書く\n")
    fx.write(os.path.join(repo, "changes", "2026-01-01-a.md"), "ビルドを 3 秒短縮した\nほか\n")
    fx.write(os.path.join(repo, "changes", "2026-01-02-b.md"), "文書の手直し\n")
    fx.write(os.path.join(repo, "changes", "sub", "c.md"), "10 秒短縮\n")
    g("add", "changes")
    g("commit", "-q", "-m", "docs: changelog fragments")
    frag = os.path.join(work, "fragments.py")
    fx.generate(fx.PY_TPL, frag, {"CHANGELOG_FRAGMENT_DIR": "changes"})
    rc, doc, _, _ = e.run(frag, [repo])
    check("フラグメント: n.changelog_lines に直下の .md の数（README・サブディレクトリは除く）を足す",
          lambda d: val(d, "n.changelog_lines") == 2 and "changes" in ev(d, "n.changelog_lines")["command"], doc)
    check("フラグメント: o.changelog_measurement_lines_count にフラグメントの定量的な行を足す",
          lambda d: val(d, "o.changelog_measurement_lines_count") == 1, doc)
    rc, doc, _, _ = e.run(default, [repo])
    check("フラグメント: 設定しなければ数えない",
          lambda d: val(d, "n.changelog_lines") == 0 and val(d, "o.changelog_measurement_lines_count") == 0
          and d["header"]["config"]["CHANGELOG_FRAGMENT_DIR"] == "", doc)

    # --- 設定ファイルの壊れた JSON ---------------------------------------------------
    settings = os.path.join(repo, ".claude", "settings.json")
    shutil.copy(settings, os.path.join(work, "settings.json.bak"))
    fx.write(settings, "{ broken\n")
    rc, doc, _, _ = e.run(default, [repo])
    check("settings.json が壊れていれば null と note", lambda d: val(d, "i.agent_hooks_count") is None
          and "invalid JSON" in ev(d, "i.agent_hooks_count")["note"], doc)
    shutil.copy(os.path.join(work, "settings.json.bak"), settings)

    # --- 自分自身への一致 ---------------------------------------------------------
    # スクリプトを既定の配置先 scripts/ai-sdlc/ に置いてコミットする。default は MONITORING_DIRS の既定値に scripts が入っている。
    # scripts-dirs はドキュメントの探索先（DOC_DIRS）にも scripts を指定する
    scripts_dirs = os.path.join(work, "scripts-dirs.py")
    fx.generate(fx.PY_TPL, scripts_dirs, {"MONITORING_DIRS": "scripts", "DOC_DIRS": "scripts"})
    dest_dir = os.path.join(repo, "scripts", "ai-sdlc")
    os.makedirs(dest_dir)
    shutil.copy(fx.PY_TPL, dest_dir)
    # 移行の途中で bash 版の収集器が残っていても、その本文に一致しない
    shutil.copy(fx.SH_TPL, os.path.join(dest_dir, "collect-evidence.sh"))
    dest = os.path.join(dest_dir, "collect_evidence.py")
    for name, path in (("default", default), ("scripts-dirs", scripts_dirs)):
        shutil.copy(path, dest)
        g("add", "scripts")
        g("commit", "-q", "-m", "chore: add evidence script (" + name + ")")
        rc, doc, _, _ = e.run(dest, [repo])
        check("自分自身（%s）: g.monitoring_configured が false" % name, lambda d: val(d, "g.monitoring_configured") is False, doc)
        # default は docs/メトリクス.md の 1 行だけ。scripts-dirs は scripts だけを探すので 0
        expected = 0 if name == "scripts-dirs" else 1
        check("自分自身（%s）: ドキュメントの検索にも一致しない" % name,
              lambda d: val(d, "n.retro_docs_count") == 0 and val(d, "o.value_metric_mentions_count") == expected, doc)
    # 自分自身を除いても、ほかの追跡されているファイルの監視設定は検出する
    fx.write(os.path.join(repo, "scripts", "probe.sh"), "#!/bin/sh\ncurl -fsS https://example.com/healthcheck\n")
    g("add", "scripts/probe.sh")
    g("commit", "-q", "-m", "chore: probe")
    for name, path in (("default", default), ("scripts-dirs", scripts_dirs)):
        shutil.copy(path, dest)
        rc, doc, _, _ = e.run(dest, [repo])
        check("自分自身を除いてもほかのファイルは検出する（%s）" % name, lambda d: val(d, "g.monitoring_configured") is True, doc)
    g("checkout", "-q", "--", "scripts")
    g("rm", "-r", "-q", "scripts")
    g("commit", "-q", "-m", "chore: remove scripts")

    # --- 単独メンテナの判定（PR の作成者） -----------------------------------------
    fx.git(repo, "-c", "user.name=Carol Other", "-c", "user.email=carol@example.com", "commit", "-q", "--allow-empty", "-m", "docs: carol", env=env_git)
    rc, doc, _, _ = e.run(default, [repo], mode="ok")
    check("PR の作成者が 1 名なら単独メンテナ",
          lambda d: d["header"]["single_author"] is True and d["header"]["single_author_basis"] == "pr_authors", doc)
    rc, doc, _, _ = e.run(default, [repo], mode="unauth")
    check("PR の作成者が分からず著者が 2 名なら単独メンテナではない",
          lambda d: d["header"]["single_author"] is False and d["header"]["single_author_basis"] is None, doc)

    # --- リモートが無い・休眠中のリポジトリ ----------------------------------------
    old = fx.build_old_repo(work)
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [old], mode="ok")
    check("リモートが無い: gh_available が false", lambda d: d["header"]["gh_available"] is False, doc)
    check("リモートが無い: error に理由が入る", lambda d: "no git remotes" in ev(d, "b.issues_open_count")["error"], doc)
    if e.gh_calls() == 0:
        ok("リモートが無い: gh を呼ばない")
    else:
        ng("リモートが無い: gh を呼ばない（%d 回）" % e.gh_calls())
    check("休眠中: header.last_commit_date", lambda d: d["header"]["last_commit_date"] == "2020-01-01", doc)
    check("休眠中: d.commits_window は 0 で note に理由",
          lambda d: val(d, "d.commits_window") == 0 and "2020-01-01" in ev(d, "d.commits_window")["note"], doc)
    check("休眠中: d.pr_commit_ratio_window は null で note に理由",
          lambda d: val(d, "d.pr_commit_ratio_window") is None and "no first-parent commits" in ev(d, "d.pr_commit_ratio_window")["note"], doc)
    check("休眠中: k.coauthored_ratio_window は null で note に理由",
          lambda d: val(d, "k.coauthored_ratio_window") is None and "2020-01-01" in ev(d, "k.coauthored_ratio_window")["note"], doc)
    check("休眠中: note だけのキーは collection_errors に入らない",
          lambda d: "d.pr_commit_ratio_window" not in d["header"]["collection_errors"], doc)

    # デプロイ系ワークフローが 0 件なら rollback は false
    g("rm", "-q", ".github/workflows/deploy-a.yml", ".github/workflows/deploy-b.yml")
    g("commit", "-q", "-m", "chore: remove deploy workflows")
    rc, doc, _, _ = e.run(default, [repo], mode="ok")
    check("デプロイ系ワークフロー 0 件で f.rollback_doc_present が false", lambda d: val(d, "f.rollback_doc_present") is False, doc)
    check("デプロイ系ワークフロー 0 件で f.deploy_runs は {}（gh を呼ばない）",
          lambda d: val(d, "f.deploy_runs") == {} and "error" not in ev(d, "f.deploy_runs"), doc)

    # --- リポジトリ正式名の解決（改名・リダイレクト） ------------------------------
    e.reset_gh()
    rc, doc, _, err = e.run(default, [repo], mode="redirect", extra_env={"GH_REPO": "example/old-repo"})
    check("改名解決: header.repository が正式名になる",
          lambda d: d["header"]["repository"] == "example/repo" and d["header"]["repository_input"] == "example/old-repo", doc)
    check("改名解決: collection_errors が空（全 API が正式名に向いた）", lambda d: d["header"]["collection_errors"] == [], doc)
    if re.search(r"^警告: リポジトリ名が example/old-repo から example/repo に解決", err, re.M):
        ok("改名解決: stderr に警告が出る")
    else:
        ng("改名解決: stderr に警告が出る", err)

    # --- PR 集計の部分失敗（GraphQL 502 → REST 検索成功 → reviews 502） ------------
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [repo], mode="partial_l", extra_env={"GH_RETRY_MAX": "1"})
    check("部分失敗: l.pr_authors_window は保持される",
          lambda d: sorted(val(d, "l.pr_authors_window"), key=lambda x: x["author"])
          == [{"author": "app/copilot-swe-agent", "count": 1}, {"author": "bob", "count": 1}]
          and "error" not in ev(d, "l.pr_authors_window"), doc)
    check("部分失敗: 欠けた統計キーは 0 ではなく null と error",
          lambda d: val(d, "l.pr_review_stats_window") is None and "502" in ev(d, "l.pr_review_stats_window")["error"]
          and val(d, "l.ai_pr_stats_window") is None and "502" in ev(d, "l.ai_pr_stats_window")["error"], doc)
    check("部分失敗: collection_errors は欠けた 2 キーだけ",
          lambda d: sorted(d["header"]["collection_errors"]) == ["l.ai_pr_stats_window", "l.pr_review_stats_window"], doc)

    # --- プリフライトと採点モデルの記録 --------------------------------------------
    e.reset_gh()
    rc, doc, _, _ = e.run(default, [repo, "--scoring-model", "test-model-1"], mode="ok")
    check("プリフライト: header.preflight に git・Python の版と gh の有無が入る",
          lambda d: (lambda p: p["git_version"] is not None and p["python_version"] is not None and p["gh_found"] is True
                     and isinstance(p["windows"], bool))(d["header"]["preflight"]), doc)
    check("プリフライト: gh が使えるときは理由が null", lambda d: d["header"]["preflight"]["gh_unavailable_reason"] is None, doc)
    check("採点モデル: header.scoring_model に入る", lambda d: d["header"]["scoring_model"] == "test-model-1", doc)
    check("プリフライト: gh が使えない理由が header に残る",
          lambda d: "auth login" in d["header"]["preflight"]["gh_unavailable_reason"], unauth_doc)
    check("採点モデル: 指定しなければ null", lambda d: d["header"]["scoring_model"] is None, unauth_doc)

    # 必要なコマンドが無い環境: 何も収集せず、導入コマンドを示して終了コード 3 で止まる
    windows = os.name == "nt"
    empty_bin = os.path.join(work, "emptybin")
    old_git_bin = os.path.join(work, "oldgit")
    os.makedirs(empty_bin)
    os.makedirs(old_git_bin)
    if windows:
        fx.write(os.path.join(old_git_bin, "git.bat"), "@echo git version 2.20.1.windows.1\r\n")
        hint_re = r"winget install --id Git\.Git"
    else:
        fx.write(os.path.join(old_git_bin, "git"), "#!/bin/sh\necho 'git version 2.20.1'\n")
        os.chmod(os.path.join(old_git_bin, "git"), 0o755)
        hint_re = r"brew install git"

    rc, doc, out, err = e.run(default, [repo], path=empty_bin, fake_gh=False)
    if rc == 3:
        ok("プリフライト（git なし）: 終了コード 3")
    else:
        ng("プリフライト（git なし）: 終了コード 3（%d）" % rc, err)
    if not out:
        ok("プリフライト（git なし）: 標準出力に何も出さない")
    else:
        ng("プリフライト（git なし）: 標準出力に何も出さない")
    if "git が見つかりません" in err and "gh も見つかりません" in err:
        ok("プリフライト（git なし）: git と（任意の）gh を診断する")
    else:
        ng("プリフライト（git なし）: git と（任意の）gh を診断する", err)
    if re.search(hint_re, err):
        ok("プリフライト（git なし）: OS に合った導入コマンドを示す")
    else:
        ng("プリフライト（git なし）: OS に合った導入コマンドを示す（%s）" % hint_re, err)

    rc, doc, out, err = e.run(default, [repo], path=old_git_bin)
    if rc == 3 and "2.20.1 は古すぎます" in err and not out:
        ok("プリフライト（古い git）: 終了コード 3 で版を示す")
    else:
        ng("プリフライト（古い git）: 終了コード 3 で版を示す（%d）" % rc, err)

    if FAILED:
        print("テストに失敗しました")
        return 1
    print("すべてのテストに合格しました")
    return 0


if __name__ == "__main__":
    sys.exit(main())

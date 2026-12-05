# -*- coding: utf-8 -*-
"""収集器のテストで共通に使う、境界ケースを入れた使い捨ての git リポジトリと、テンプレートからの生成。"""
import os
import re
import shutil
import subprocess
import sys

# テストの結果（日本語）を、Windows のコンソール（cp1252 など）でも落ちずに出す
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

ROOT =os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, "skills", "assessing-ai-sdlc-maturity", "templates")
PY_TPL = os.path.join(TEMPLATES, "collect_evidence.template.py")
SH_TPL = os.path.join(TEMPLATES, "collect-evidence.template.sh")
FAKE_GH = os.path.join(ROOT, "tests", "fake_gh.py")

# 証拠キーの数と、そのうち GitHub から取る 12 キー
N_KEYS = 50
GH_KEYS = sorted([
    "b.issues_closed_count", "b.issues_open_count", "f.deploy_runs", "g.incident_labeled_issues_count",
    "h.data_management_labels_count", "l.ai_pr_stats_window", "l.pr_authors_window", "l.pr_review_stats_window",
    "m.user_research_issues_count", "m.user_research_labels_count", "n.retro_prs_window_count", "p.roadmap_label_count",
])
N_LOCAL_KEYS = 38


def generate(template: str, out_path: str, values=None) -> None:
    """テンプレートの {{...}} を values で埋め、残りを空にしてファイルに書く（LF のまま）。"""
    with open(template, encoding="utf-8", newline="") as f:
        text = f.read()
    for k, v in (values or {}).items():
        text = text.replace("{{" + k + "}}", v)
    text = re.sub(r"\{\{[A-Z_]+\}\}", "", text)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def git_env(work: str) -> dict:
    """手元の git 設定（core.quotePath=false・core.autocrlf など）に左右されないよう、グローバル・システムの設定を読まない。"""
    cfg = os.path.join(work, "gitconfig")
    if not os.path.exists(cfg):
        open(cfg, "w").close()
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = cfg
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def git(repo: str, *args: str, env=None) -> str:
    p = subprocess.run(["git", "-C", repo] + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("git " + " ".join(args) + ": " + p.stderr.decode("utf-8", "replace"))
    return p.stdout.decode("utf-8", "replace").strip()


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def make_symlink_dir(target_rel: str, link_path: str) -> None:
    """ディレクトリへの symlink を作る。権限が無い Windows では、Git Bash の ln -s と同じくコピーで代える。"""
    try:
        os.symlink(target_rel, link_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        src = os.path.normpath(os.path.join(os.path.dirname(link_path), target_rel))
        shutil.copytree(src, link_path)


def build_repo(work: str) -> str:
    """境界ケースを入れたリポジトリを作る（template_test.sh と同じ中身）。"""
    env = git_env(work)
    repo = os.path.join(work, "repo")
    os.makedirs(repo)
    g = lambda *a: git(repo, *a, env=env)  # noqa: E731
    g("init", "-q", "-b", "main")
    g("config", "user.name", "Alice Example")
    g("config", "user.email", "alice@example.com")
    g("config", "commit.gpgsign", "false")
    g("config", "core.autocrlf", "false")
    g("remote", "add", "origin", "https://github.com/example/repo.git")

    p = lambda rel: os.path.join(repo, *rel.split("/"))  # noqa: E731
    # 同じ人が別の名前・メールアドレスでもコミットしている（.mailmap で名寄せする）
    write(p(".mailmap"), "Alice Example <alice@example.com> alice-alt <alice.alt@example.com>\n")
    # GitHub Copilot のパス別指示書・スキルと Cursor のルール（AGENTS.md 等は無い）
    write(p(".github/instructions/x.instructions.md"), '---\napplyTo: "**"\n---\nDo not commit secrets.\n')
    write(p(".github/skills/review/SKILL.md"), "---\nname: review\n---\n")
    # スキル置き場の直下の通常ファイルはスキルとして数えない。symlink のスキルは数える
    write(p(".github/skills/README.md"), "# skills\n")
    os.makedirs(p(".agents/skills"))
    make_symlink_dir("../../.github/skills/review", p(".agents/skills/linked"))
    # 日本語のファイル名（git の既定の core.quotePath=true では引用符付きで出力される）
    write(p("docs/adr/0004-認証方式.md"), "e\n")
    write(p("docs/メトリクス.md"), "リードタイム: lead time を週次で追う\n")
    write(p(".cursor/rules/r1.mdc"), "---\ndescription: r1\n---\n")
    # Claude Code の設定：hooks 2 件（イベント 2 種）と権限の拒否ルール 3 件
    write(p(".claude/settings.json"),
          '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"a"}]}],'
          '"Stop":[{"hooks":[{"type":"command","command":"b"}]}]},'
          '"permissions":{"deny":["Read(.env)","Read(**/secrets/**)","Bash(rm -rf:*)"]}}\n')
    # PR テンプレートはリポジトリのルートに置く（大文字）
    write(p("PULL_REQUEST_TEMPLATE.md"), "## 概要\n")
    # JVM のカバレッジ下限
    write(p("build.gradle.kts"), 'kover { verify { rule { minBound(80) } } }\ntasks.named("check") { dependsOn("koverVerify") }\n')
    # ADR: 索引・テンプレートは数えない。adr-NNN 形式と NNNN 形式が混ざり、3 番が重複している
    write(p("docs/adr/README.md"), "# index\n")
    write(p("docs/adr/template.md"), "# template\n")
    write(p("docs/adr/adr-001-a.md"), "a\n")
    write(p("docs/adr/adr-002-b.md"), "b\n")
    write(p("docs/adr/0003-c.md"), "c\n")
    write(p("docs/adr/0003-d.md"), "d\n")
    # テストファイルは 1 件だけ（worktree 内の同じファイルは数えない）
    write(p("tests/test_x.py"), "def test_a():\n    pass\ndef test_b():\n    pass\n")
    write(p(".claude/worktrees/x/tests/test_x.py"), "def test_a():\n    pass\ndef test_b():\n    pass\n")
    # 検査を呼ぶのは pre-commit だけ（Taskfile / Makefile は無い）
    write(p(".pre-commit-config.yaml"),
          "repos:\n- repo: local\n  hooks:\n  - id: lint-imports\n    entry: lint-imports\n  - id: drift\n    entry: check-drift\n")
    write(p(".importlinter"), "[importlinter]\n")
    # デプロイ系ワークフロー 2 件。rollback の記載は片方だけ
    write(p(".github/workflows/deploy-a.yml"), "jobs:\n  a:\n    steps:\n    - run: curl health\n")
    write(p(".github/workflows/deploy-b.yml"), "jobs:\n  b:\n    steps:\n    - run: echo rollback\n")

    g("add", "-A")
    g("commit", "-q", "-m", "init")
    # AI と人間の共著者が混在。キーの大文字小文字も混在
    g("commit", "-q", "--allow-empty", "-m",
      "feat: x (#1)\n\nCo-authored-by: Claude Opus <noreply@anthropic.com>\nCo-authored-by: Human Friend <friend@example.com>")
    g("commit", "-q", "--allow-empty", "-m", "feat: y\n\nCo-Authored-By: GitHub Copilot <copilot@github.com>")
    g("commit", "-q", "--allow-empty", "-m", "chore: z\n\nCo-authored-by: Only Human <h@example.com>")
    # merge commit 方式の PR
    g("checkout", "-q", "-b", "topic")
    g("commit", "-q", "--allow-empty", "--author=alice-alt <alice.alt@example.com>", "-m", "topic work")
    g("checkout", "-q", "main")
    g("merge", "-q", "--no-ff", "topic", "-m", "Merge pull request #2 from x/topic")

    # 追跡していないファイル（ローカルにしかない指示書・テスト・監視スクリプト）は数えない
    write(p("AGENTS.md"), "# local only\n")
    write(p("tests/test_untracked.py"), "def test_c():\n    pass\n")
    write(p("infra/sentry.tf"), 'sentry_dsn = "x"\n')
    return repo


def build_old_repo(work: str) -> str:
    """リモートが無い・休眠中のリポジトリ。"""
    env = git_env(work)
    old = os.path.join(work, "old")
    os.makedirs(old)
    git(old, "init", "-q", "-b", "main", env=env)
    git(old, "config", "user.name", "Dora Mant", env=env)
    git(old, "config", "user.email", "dora@example.com", env=env)
    git(old, "config", "commit.gpgsign", "false", env=env)
    env2 = dict(env, GIT_AUTHOR_DATE="2020-01-01T00:00:00Z", GIT_COMMITTER_DATE="2020-01-01T00:00:00Z")
    git(old, "commit", "-q", "--allow-empty", "-m", "old (#1)", env=env2)
    return old


def python_cmd() -> list:
    return [sys.executable]

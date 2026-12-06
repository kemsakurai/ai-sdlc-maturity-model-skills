#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# =============================================================================
# 証拠収集スクリプト（読み取り専用、criteria.md 0.3.7 準拠）
# このファイルは assessing-ai-sdlc-maturity スキルによりプロジェクト固有に生成されました。
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方: python3 collect_evidence.py [対象リポジトリのパス] [--window-days N] [--anonymize-authors]
#                                    [--framework-checked-at YYYY-MM-DD] [--scoring-model <モデルの版>] [--out <ファイル>]
#   Windows では python3 の代わりに py -3 または python で起動する。
#   --anonymize-authors     コミット著者名と PR 作成者のログイン名を author-1, author-2, … に置き換える。
#                           証拠 JSON を公開の Issue などに投稿するときに使う。
#   --framework-checked-at  上流フレームワーク（DEFRA / Gigacore）との差分を最後に確認した日。header.framework_checked_at に入る。
#   --scoring-model         この証拠 JSON を採点するモデルの版（例: claude-opus-5-5）。header.scoring_model に入る。
#   --out                   証拠 JSON を標準出力ではなく、このファイルに UTF-8 で書く。Windows の PowerShell 5.1 は
#                           外部コマンドの出力をリダイレクト・パイプの途中でコードページに変換して日本語を化けさせるので、--out を使う。
# 必要なもの: Python 3.8 以上（標準ライブラリだけを使う）、git (2.22 以上)、gh (認証済み。無くても動くが GitHub 由来のキーは null になる)
#   jq・bash・grep・sed などのコマンドは使わない（Windows でもそのまま動く）。
#   起動時に検査し（プリフライト）、git が無いか古ければ導入コマンドを示して終了コード 3 で止まる。結果は header.preflight に入る。
# 環境変数: GH_RETRY_MAX（gh の最大試行回数、既定 3）、GH_RETRY_SLEEP（再試行の基本間隔の秒数、既定 3）、
#           GH_REPO（対象の owner/name を明示する）
#
# ファイルの有無と中身は、git で追跡されているファイルだけを見る（未追跡のファイルは数えない）。
# 評価したブランチ・コミットと、既定ブランチからの遅れは header.evaluated_ref に入る。
# GitHub からの取得は REST API（gh api / gh run list）で行う。GraphQL API が使えない環境（Claude Code on the web 等）でも
# 取得できるようにするため。GraphQL を使うのは l.* の PR 一覧だけで、失敗したら REST で取り直す。
# gh で取得できなかったキーは、値を null にして error に理由を残す（0 とは書かない）。
# 取得できなかったキーの一覧は header.collection_errors に入る。
# =============================================================================
from __future__ import annotations

import fnmatch
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

CRITERIA_VERSION = "0.3.7"
SKILL_VERSION = "0.3.7"

# =============================================================================
# [プロジェクト固有設定ブロック]
# 初回実行時に、エージェントが対象リポジトリを調べて {{...}} を埋めます。
# - 空文字のままにした項目は、各セクションの既定値が使われます。
# - 値は r'''...''' の中に書きます。値に ''' を入れたり、値の末尾を \ にしたりしないでください（それ以外の引用符・\ はそのまま書けます）。
# - 正規表現は Python の re で評価します（ERE と同じ書き方でよい。[[:space:]] などの POSIX 文字クラスも読み替えます）。
#   ただし c.arch_lint_enforced などファイルの中身を git grep で探す項目は、git grep の ERE で評価します。
# - ここで埋めた値は、出力 JSON の header.config にそのまま記録されます（スクリプトを残さなくても再生成できるように）。
#   キー名は bash 版（collect-evidence.sh）と同じなので、bash 版の header.config からも同じ値で生成できます。
# =============================================================================
CONFIG = {
    # ADR（設計決定記録）ディレクトリ
    "ADR_DIR": r'''{{ADR_DIR}}''',
    # 変更履歴・リリースログのファイルパス
    "CHANGELOG_FILE": r'''{{CHANGELOG_FILE}}''',
    # 変更履歴を PR ごとの小さなファイル（フラグメント）に分けて置くディレクトリ（changelog.d/ や .changeset/ など。無ければ空）。
    # 直下の .md（README・index・template を除く）の数を n.changelog_lines に、その中の定量的な改善の行を
    # o.changelog_measurement_lines_count に足す。CHANGELOG_FILE だけでは最近の記録が見えないリポジトリで使う
    "CHANGELOG_FRAGMENT_DIR": r'''{{CHANGELOG_FRAGMENT_DIR}}''',
    # ルール履歴ドキュメントのパス候補（空白区切り）
    "RULE_HISTORY_FILES": r'''{{RULE_HISTORY_FILES}}''',
    # 識別子付きのルールファイルを見分ける正規表現（リポジトリのルートからの相対パスに一致させる）
    "RULE_FILES_REGEX": r'''{{RULE_FILES_REGEX}}''',
    # テストファイルの探索条件（find の式。-name / -iname / -path / -ipath / -regex / -o / -a / ! / ( ) を解釈する）
    # 例: -name "test_*.py" -o -name "*.test.ts" -o -name "*_test.go"
    "TEST_FILE_FIND_EXPR": r'''{{TEST_FILE_FIND_EXPR}}''',
    # テストケース（関数・メソッド）のカウント用正規表現
    # 例: def test_|it\(|test\(
    "TEST_CASE_REGEX": r'''{{TEST_CASE_REGEX}}''',
    # カバレッジの下限設定を探すファイル（空白区切り）
    "COVERAGE_GATE_FILES": r'''{{COVERAGE_GATE_FILES}}''',
    # アーキテクチャ静的検査の設定ファイル（空白区切り、glob 可）と、それを呼ぶ行の正規表現
    "ARCH_LINT_CONFIG_FILES": r'''{{ARCH_LINT_CONFIG_FILES}}''',
    "ARCH_LINT_ENFORCE_PATTERN": r'''{{ARCH_LINT_ENFORCE_PATTERN}}''',
    # 検査・ゲートを実行する場所（pre-commit・タスクランナー・CI の定義。空白区切り）
    "ENFORCEMENT_FILES": r'''{{ENFORCEMENT_FILES}}''',
    # デプロイ・リリース関連ワークフローのファイル名の正規表現
    "DEPLOY_WORKFLOW_REGEX": r'''{{DEPLOY_WORKFLOW_REGEX}}''',
    # ロールバック手順ドキュメントのパス候補（空白区切り）
    "ROLLBACK_DOC_FILES": r'''{{ROLLBACK_DOC_FILES}}''',
    # 監視の設定・スクリプトを示す語の正規表現と、探すディレクトリ（空白区切り）
    "MONITORING_PATTERNS": r'''{{MONITORING_PATTERNS}}''',
    "MONITORING_DIRS": r'''{{MONITORING_DIRS}}''',
    # データ・スキーマ管理に関連する Issue ラベルの正規表現
    "DATA_LABELS_REGEX": r'''{{DATA_LABELS_REGEX}}''',
    # データ整合性ゲートを示す語の正規表現
    "DATA_GATE_PATTERN": r'''{{DATA_GATE_PATTERN}}''',
    # ユーザーリサーチに関連するキーワードの正規表現（`|` 区切り。GitHub 検索では OR に変換する）
    "USER_RESEARCH_REGEX": r'''{{USER_RESEARCH_REGEX}}''',
    # ふりかえりのキーワード正規表現（ドキュメント）と PR タイトルの検索クエリ（GitHub 検索構文）
    "RETRO_DOC_REGEX": r'''{{RETRO_DOC_REGEX}}''',
    "RETRO_PR_SEARCH": r'''{{RETRO_PR_SEARCH}}''',
    # 価値計測・定量的改善のキーワード正規表現（ドキュメント/変更履歴）
    "VALUE_METRIC_REGEX": r'''{{VALUE_METRIC_REGEX}}''',
    "QUANTITATIVE_IMPACT_REGEX": r'''{{QUANTITATIVE_IMPACT_REGEX}}''',
    # ロードマップ・探索のラベル正規表現
    "ROADMAP_LABELS_REGEX": r'''{{ROADMAP_LABELS_REGEX}}''',
    # 設計・運用ドキュメントを置くディレクトリ（空白区切り。ふりかえり・価値計測の検索対象）
    "DOC_DIRS": r'''{{DOC_DIRS}}''',
    # AI エージェントの Co-authored-by トレーラーを見分ける正規表現（名前またはメールに一致させる）
    "AI_COAUTHOR_REGEX": r'''{{AI_COAUTHOR_REGEX}}''',
    # AI のレビュアー・PR を作る AI エージェントの GitHub ログインを見分ける正規表現
    "AI_REVIEWER_REGEX": r'''{{AI_REVIEWER_REGEX}}''',
    "AI_AGENT_LOGIN_REGEX": r'''{{AI_AGENT_LOGIN_REGEX}}''',
}
# =============================================================================

TEMPLATE_NAME = "collect_evidence.template.py"
# 設定ファイルの検索から外すファイル名（自分の本文にある既定の検索語に一致しないように）。
# 移行の途中で同じリポジトリに残っていることがあるので、bash 版の収集器とテンプレートも外す
SELF_EXCLUDE_NAMES = sorted({
    os.path.basename(__file__), TEMPLATE_NAME, "collect_evidence.py",
    "collect-evidence.sh", "collect-evidence.template.sh",
})

# gh の一覧取得の安全上限（値が上限に張り付いていたら、実数はもっと多い）
GH_LIMIT = 500
GH_LABEL_LIMIT = 1000
# GitHub の検索 API が返す結果の上限
GH_SEARCH_LIMIT = 1000

# 再試行しても直らない失敗（未認証、権限が無い、GraphQL が使えない、リモートが無い、リポジトリが無い等）
GH_PERMANENT_ERROR_REGEX = (
    r"auth login|not logged|authentication|no git remotes|none of the git remotes|could not resolve to a repository"
    r"|not a git repository|HTTP 401|HTTP 403|HTTP 404|GraphQL is not available"
)
# レート制限（HTTP 403 で返ることがある）は待てば直るので、上の正規表現に一致しても再試行する
GH_RATE_LIMIT_REGEX = r"rate limit"
# bot の名前・ログイン（`[bot]` で終わるもの、`app/` で始まるもの）
BOT_NAME_REGEX = r"\[bot\]$|^app/"

IS_WINDOWS = os.name == "nt" or sys.platform in ("win32", "cygwin", "msys")


# ---------------------------------------------------------------------------
# 小道具
# ---------------------------------------------------------------------------
def setup_stdio() -> None:
    """標準出力は常に UTF-8 にする（Windows でリダイレクトすると既定が cp932 などになるため）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def warn(msg: str) -> None:
    sys.stderr.write(msg + "\n")


def die(msg: str, code: int = 1) -> None:
    warn(msg)
    sys.exit(code)


_POSIX_CLASSES = {
    "[:space:]": r"\s", "[:digit:]": "0-9", "[:alpha:]": "A-Za-z", "[:alnum:]": "A-Za-z0-9",
    "[:upper:]": "A-Z", "[:lower:]": "a-z", "[:blank:]": r" \t", "[:xdigit:]": "0-9A-Fa-f",
}


def ere(pattern: str) -> str:
    """ERE の POSIX 文字クラス（[[:space:]] 等）を Python の re で読める形にする。それ以外はそのまま。"""
    for k, v in _POSIX_CLASSES.items():
        pattern = pattern.replace(k, v)
    return pattern


def rx(pattern: str, icase: bool = False) -> "re.Pattern[str]":
    return re.compile(ere(pattern), re.IGNORECASE if icase else 0)


def count_matching_lines(text: str, regex: "re.Pattern[str]") -> int:
    """grep -c と同じく、正規表現に一致する行の数。"""
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return sum(1 for line in lines if regex.search(line))


def nonempty_lines(text: str) -> list:
    return [line for line in text.split("\n") if line != ""]


def ratio3(a: int, b: int):
    """a / b を小数第 3 位に丸める（jq の round と同じく四捨五入）。整数になれば int で返す。"""
    v = math.floor((a / b) * 1000 + 0.5) / 1000
    return int(v) if v == int(v) else v


def read_text(path: str):
    """作業ツリーのファイルを読む（無ければ None）。"""
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return None


def sort_counted(counter: Counter) -> list:
    """`sort | uniq -c | sort -rn` と同じ順（件数の多い順、同数は名前の降順）に (名前, 件数) を並べる。"""
    return sorted(counter.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)


def parse_json_stream(text: str) -> list:
    """gh api --paginate のように、JSON が複数続けて出力されたものを順に読む。"""
    dec = json.JSONDecoder()
    docs = []
    i, n = 0, len(text)
    while True:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            return docs
        doc, i = dec.raw_decode(text, i)
        docs.append(doc)


def flatten_pages(docs: list) -> list:
    out = []
    for d in docs:
        if isinstance(d, list):
            out.extend(d)
    return out


def run(args: list, cwd=None, env=None):
    """コマンドを実行して (終了コード, 標準出力, 標準エラー) を返す。見つからなければ 127。"""
    try:
        p = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        return 127, "", str(e)
    return (p.returncode, p.stdout.decode("utf-8", errors="replace"),
            p.stderr.decode("utf-8", errors="replace"))


def one_line(err: str) -> str:
    """エラーメッセージを 1 行・最大 300 文字にする（Windows の CRLF の \\r も残さない）。"""
    s = re.sub(r" +", " ", re.sub(r"\r\n|\r|\n", " ", err)).rstrip(" ")
    return s[:300]


def install_hint(cmd: str) -> str:
    if IS_WINDOWS:
        return {
            "git": "winget install --id Git.Git -e",
            "gh": "winget install --id GitHub.cli -e （導入後に gh auth login）",
            "python": "winget install --id Python.Python.3.12 -e",
        }[cmd]
    return {
        "git": "brew install git / sudo apt-get install git",
        "gh": "brew install gh / https://github.com/cli/cli#installation （導入後に gh auth login）",
        "python": "brew install python / sudo apt-get install python3",
    }[cmd]


# ---------------------------------------------------------------------------
# find の式（TEST_FILE_FIND_EXPR）の解釈
# ---------------------------------------------------------------------------
class FindExpr:
    """find の式のうち、ファイルの選別に使う述語だけを解釈する（-name / -iname / -path / -ipath / -wholename /
    -iwholename / -regex / -iregex / -type / -o / -or / -a / -and / ! / -not / ( )）。"""

    def __init__(self, expr: str) -> None:
        self.tokens = shlex.split(expr)
        self.pos = 0
        if not self.tokens:
            raise ValueError("空の式")
        self.tree = self._or()
        if self.pos != len(self.tokens):
            raise ValueError("解釈できないトークン: " + self.tokens[self.pos])

    def _peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _next(self) -> str:
        if self.pos >= len(self.tokens):
            raise ValueError("式が途中で終わっています")
        t = self.tokens[self.pos]
        self.pos += 1
        return t

    def _or(self):
        node = self._and()
        while self._peek() in ("-o", "-or"):
            self._next()
            node = ("or", node, self._and())
        return node

    def _and(self):
        node = self._unary()
        while self._peek() is not None and self._peek() not in ("-o", "-or", ")"):
            if self._peek() in ("-a", "-and"):
                self._next()
            node = ("and", node, self._unary())
        return node

    def _unary(self):
        t = self._next()
        if t in ("!", "-not"):
            return ("not", self._unary())
        if t == "(":
            node = self._or()
            if self._next() != ")":
                raise ValueError("括弧が閉じていません")
            return node
        if t in ("-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex", "-type"):
            return (t, self._next())
        raise ValueError("対応していない述語: " + t)

    def match(self, path: str) -> bool:
        """path はリポジトリのルートからの相対パス。find と同じく ./ を付けたパスで評価する。"""
        return self._eval(self.tree, "./" + path, path.rsplit("/", 1)[-1])

    def _eval(self, node, dotpath: str, name: str) -> bool:
        op = node[0]
        if op == "or":
            return self._eval(node[1], dotpath, name) or self._eval(node[2], dotpath, name)
        if op == "and":
            return self._eval(node[1], dotpath, name) and self._eval(node[2], dotpath, name)
        if op == "not":
            return not self._eval(node[1], dotpath, name)
        arg = node[1]
        if op == "-name":
            return fnmatch.fnmatchcase(name, arg)
        if op == "-iname":
            return fnmatch.fnmatchcase(name.lower(), arg.lower())
        if op in ("-path", "-wholename"):
            return fnmatch.fnmatchcase(dotpath, arg)
        if op in ("-ipath", "-iwholename"):
            return fnmatch.fnmatchcase(dotpath.lower(), arg.lower())
        if op == "-regex":
            return re.fullmatch(arg, dotpath) is not None
        if op == "-iregex":
            return re.fullmatch(arg, dotpath, re.IGNORECASE) is not None
        if op == "-type":
            return arg == "f"  # 対象は通常のファイルだけ
        return False


# テストファイルを探さないディレクトリ（find の -prune と同じく、このパスの下は見ない）
EXCLUDE_DIR_PATTERNS = [
    "*/node_modules", "*/.worktrees", "*/.claude/worktrees", "*/.git", "*/vendor", "*/.venv", "*/venv",
    "*/site-packages", "*/.tox", "*/target", "*/dist", "*/build",
]
DEFAULT_TEST_FIND = (
    "-name 'test_*.py' -o -name '*_test.py' -o -name '*.test.ts' -o -name '*.test.tsx' -o -name '*.test.js'"
    " -o -name '*.spec.ts' -o -name '*.spec.js' -o -name '*_test.go' -o -name '*Test.java' -o -name '*Test.kt'"
    " -o -name '*_spec.rb'"
)


def under_excluded_dir(path: str) -> bool:
    parts = ("./" + path).split("/")
    for i in range(2, len(parts) + 1):
        prefix = "/".join(parts[:i])
        if any(fnmatch.fnmatchcase(prefix, p) for p in EXCLUDE_DIR_PATTERNS):
            return True
    return False


# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------
class Collector:
    def __init__(self, argv: list) -> None:
        self.window_days = 90
        self.target = "."
        self.anonymize = False
        self.framework_checked_at = ""
        self.scoring_model = ""
        self.out_path = ""
        self._parse_args(argv)
        self.evidence: dict = {}
        self.gh_err = ""
        self._tracked_cache: dict = {}
        self.retry_max = self._env_number("GH_RETRY_MAX", 3)
        self.retry_sleep = self._env_number("GH_RETRY_SLEEP", 3)
        self.gh_available = False
        self.gh_unavailable_reason = ""

    # --- 引数 ---------------------------------------------------------------
    def _parse_args(self, argv: list) -> None:
        i = 0

        def value() -> str:
            if i + 1 >= len(argv):
                die("エラー: " + argv[i] + " には値が要ります")
            return argv[i + 1]

        while i < len(argv):
            a = argv[i]
            if a == "--window-days":
                v = value()
                if not re.fullmatch(r"[0-9]+", v):
                    die("エラー: --window-days は 0 以上の整数で指定してください")
                self.window_days = int(v)
                i += 2
            elif a == "--anonymize-authors":
                self.anonymize = True
                i += 1
            elif a == "--framework-checked-at":
                self.framework_checked_at = value()
                i += 2
            elif a == "--scoring-model":
                self.scoring_model = value()
                i += 2
            elif a == "--out":
                # 対象リポジトリへ移動する前に、呼び出し元から見たパスを絶対パスにしておく
                self.out_path = os.path.abspath(value())
                i += 2
            else:
                self.target = a
                i += 1

    @staticmethod
    def _env_number(name: str, default):
        v = os.environ.get(name, "")
        try:
            return float(v) if "." in v else int(v)
        except ValueError:
            return default

    # --- プリフライト -------------------------------------------------------
    def preflight(self) -> None:
        """必要なコマンドがそろっているかを、何かを集める前に確かめる。"""
        problems = []
        self.pf_git_version = ""
        git_path = shutil.which("git")
        if git_path:
            rc, out, _ = run([git_path, "--version"])
            m = re.search(r"([0-9]+)\.([0-9]+)(\.[0-9]+)?", out)
            if m:
                self.pf_git_version = m.group(0)
                if (int(m.group(1)), int(m.group(2))) < (2, 22):
                    problems.append("git " + self.pf_git_version + " は古すぎます（2.22 以上が必要）。更新: " + install_hint("git"))
        else:
            problems.append("git が見つかりません。導入: " + install_hint("git"))

        # テストでは COLLECT_EVIDENCE_GH に偽の gh（Python スクリプト）を指定できる
        fake = os.environ.get("COLLECT_EVIDENCE_GH", "")
        if fake:
            self.gh_cmd = [sys.executable, fake] if fake.endswith(".py") else [fake]
        else:
            gh_path = shutil.which("gh")
            self.gh_cmd = [gh_path] if gh_path else []
        self.pf_gh_found = bool(self.gh_cmd)

        if problems:
            lines = ["エラー: 証拠を集める前のプリフライト検査で、必要なコマンドが足りませんでした（何も収集していません）。"]
            lines += ["  - " + p for p in problems]
            if not self.pf_gh_found:
                lines.append("  - （任意）gh も見つかりません。無いと GitHub 由来のキーは null になります。導入: " + install_hint("gh"))
            if IS_WINDOWS:
                lines.append("  導入後はターミナルを開き直してから、py -3 <このスクリプトのパス> で再実行してください。")
            die("\n".join(lines), 3)
        if not self.pf_gh_found:
            warn("警告: gh が見つかりません。GitHub 由来のキーは null（未取得）になります。導入: " + install_hint("gh"))

    # --- git ----------------------------------------------------------------
    def git_run(self, *args: str):
        # git が ASCII 以外のパスを "\350\252..." のように引用符付きで出力しないようにする
        return run(["git", "-c", "core.quotePath=false"] + list(args), cwd=self.root)

    def git(self, *args: str) -> str:
        return self.git_run(*args)[1]

    def tracked(self, path: str) -> bool:
        """そのパス（ディレクトリならその下、glob 可）に追跡されているファイルがあれば True。"""
        if path not in self._tracked_cache:
            self._tracked_cache[path] = self.git("ls-files", "--", path) != ""
        return self._tracked_cache[path]

    def list_file_names(self, d: str) -> list:
        """ディレクトリ直下の追跡されているファイル名（名前順）。"""
        prefix = d.rstrip("/") + "/"
        names = []
        for line in nonempty_lines(self.git("ls-files", "--", d)):
            if line.startswith(prefix):
                r = line[len(prefix):]
                if "/" not in r:
                    names.append(r)
        return sorted(names)

    def grep_any(self, pattern: str, paths: list, icase: bool = False) -> bool:
        """追跡されているファイルのうち、指定したパスの下を git grep で探し、1 件でも一致すれば True。
        このスクリプト自身とテンプレートは検索しない（本文にある既定の検索語に一致してしまうため）。"""
        found = [p for p in paths if self.tracked(p)]
        if not found:
            return False
        args = ["grep", "-q", "-E"] + (["-i"] if icase else []) + ["-e", pattern, "--"] + found + self.self_excludes
        return self.git_run(*args)[0] == 0

    # --- 出力 ---------------------------------------------------------------
    def emit(self, key: str, cmd: str, limit, value, note: str = "") -> None:
        entry = {"value": value, "command": cmd, "limit": limit, "collected_at": self.run_ts}
        if note:
            entry["note"] = note
        self.evidence[key] = entry

    def emit_gh_failure(self, key: str, cmd: str, limit, reason: str = "") -> None:
        if not reason:
            reason = self.gh_failure_reason()
        self.evidence[key] = {"value": None, "error": reason, "command": cmd, "limit": limit, "collected_at": self.run_ts}

    # --- gh -----------------------------------------------------------------
    def gh_retry(self, args: list):
        """gh を最大 GH_RETRY_MAX 回実行する。成功したら標準出力、失敗したら None（理由は self.gh_err）。"""
        attempt = 1
        while True:
            rc, out, err = run(self.gh_cmd + args)
            if rc == 0:
                return out
            self.gh_err = err
            if attempt >= self.retry_max:
                return None
            if not re.search(GH_RATE_LIMIT_REGEX, err, re.IGNORECASE):
                if re.search(GH_PERMANENT_ERROR_REGEX, err, re.IGNORECASE):
                    return None
            time.sleep(self.retry_sleep * attempt)
            attempt += 1

    def gh_json(self, args: list):
        """gh を実行して JSON（複数続くときはその一覧）を返す。失敗したら None。"""
        out = self.gh_retry(args)
        if out is None:
            return None
        try:
            return parse_json_stream(out)
        except ValueError as e:
            self.gh_err = "gh returned invalid JSON: " + str(e)
            return None

    def gh_last_error(self) -> str:
        return one_line(self.gh_err)

    def gh_failure_reason(self) -> str:
        if self.gh_available:
            return self.gh_last_error()
        return "gh unavailable: " + self.gh_unavailable_reason

    def gh_int_key(self, key: str, cmd: str, limit, args: list) -> None:
        """検索 API の total_count をキーの値にする。取得できなければ null で記録する。"""
        docs = self.gh_json(args) if self.gh_available else None
        if docs:
            self.emit(key, cmd, limit, int(docs[0].get("total_count") or 0))
        else:
            self.emit_gh_failure(key, cmd, limit)

    def search_args(self, q: str, per_page: int, paginate: bool = False) -> list:
        return ["api", "-X", "GET"] + (["--paginate"] if paginate else []) + [
            "search/issues", "-f", "q=" + q, "-f", "per_page=" + str(per_page)]

    def label_key(self, key: str, cmd: str, pattern: str) -> None:
        """ラベルの延べ数をキーの値にする。ラベル一覧を取得できなかったら null で記録する。"""
        if self.labels is not None:
            r = rx(pattern, icase=True)
            self.emit(key, cmd, GH_LABEL_LIMIT, sum(1 for name in self.labels if r.search(name)))
        else:
            self.emit_gh_failure(key, cmd, GH_LABEL_LIMIT, self.labels_failure_reason)

    def anonymize_authors(self, rows: list, prefix: str) -> list:
        """[{author, count}, …] の author を <prefix>-1, <prefix>-2, … に置き換える（bot はそのまま）。"""
        if not self.anonymize:
            return rows
        out = []
        for i, row in enumerate(rows):
            if re.search(BOT_NAME_REGEX, row["author"], re.IGNORECASE):
                out.append(row)
            else:
                out.append({"author": prefix + "-" + str(i + 1), "count": row["count"]})
        return out

    # --- 実行 ---------------------------------------------------------------
    def main(self) -> None:
        self.preflight()
        if self.framework_checked_at and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", self.framework_checked_at):
            die("エラー: --framework-checked-at は YYYY-MM-DD で指定してください")
        if not os.path.isdir(self.target):
            die("エラー: " + self.target + " に移動できません")
        rc, out, _ = run(["git", "rev-parse", "--show-toplevel"], cwd=self.target)
        if rc != 0 or not out.strip():
            die("エラー: " + os.path.abspath(self.target) + " は git リポジトリではありません")
        # パスはすべてリポジトリのルートからの相対で扱う
        self.root = out.strip()
        os.chdir(self.root)
        self.self_excludes = [":(exclude,glob)**/" + n for n in SELF_EXCLUDE_NAMES]

        unfilled = [k for k, v in CONFIG.items() if re.fullmatch(r"\{\{[A-Z_]+\}\}", v)]
        if unfilled:
            warn("警告: 設定ブロックに埋めていない項目があるため既定値を使います: " + ", ".join(unfilled))
        self.config = {k: ("" if k in unfilled else v) for k, v in CONFIG.items()}
        c = self.config

        now = datetime.now(timezone.utc)
        self.run_ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assessed_date = now.strftime("%Y-%m-%d")
        self.window_start = (now.date() - timedelta(days=self.window_days)).strftime("%Y-%m-%d")
        ws = self.window_start

        self.head_sha = self.git("rev-parse", "HEAD").strip()
        self.last_commit_date = self.git("log", "-1", "--format=%cs").strip()

        self.collect_ref()
        all_tracked = nonempty_lines(self.git("ls-files"))
        self.resolve_repo()

        # コミット著者は .mailmap で名寄せしてから数える
        commit_authors = sort_counted(Counter(nonempty_lines(self.git("log", "--use-mailmap", "--format=%aN"))))
        self.authors_top5 = self.anonymize_authors(
            [{"author": a, "count": n} for a, n in commit_authors[:5]], "author")
        human_commit_authors = len([a for a, _ in commit_authors if not re.search(BOT_NAME_REGEX, a, re.IGNORECASE)])

        # Issue に付いたラベル名の一覧（延べ。対象は最大 GH_LABEL_LIMIT 件の Issue）。H・M・P で使い回す
        self.labels = self.fetch_issue_labels() if self.gh_available else None
        self.labels_failure_reason = "" if self.labels is not None else self.gh_failure_reason()

        enforce_targets = (c["ENFORCEMENT_FILES"] or
                           ".pre-commit-config.yaml .husky lefthook.yml Taskfile.yml Makefile justfile package.json .github/workflows").split()

        # -------------------------------------------------------------------
        # A. エージェント運用知識の蓄積と継承
        # -------------------------------------------------------------------
        agent_paths = ("AGENTS.md CLAUDE.md GEMINI.md .agents .claude .cursor .github/copilot-instructions.md "
                       ".github/instructions .github/prompts .github/chatmodes .github/skills .windsurfrules .clinerules CONVENTIONS.md")
        self.emit("a.agent_instruction_files", "git ls-files " + agent_paths, None,
                  [p for p in agent_paths.split() if self.tracked(p)])

        # スキルはディレクトリ（またはその symlink）単位で数え、同名は 1 つにまとめる。直下の通常ファイルは数えない
        skill_dirs = ".agents/skills .claude/skills .github/skills skills"
        skills = set()
        for d in skill_dirs.split():
            prefix = d + "/"
            for line in nonempty_lines(self.git("ls-files", "-s", "--", d)):
                meta, _, path = line.partition("\t")
                if not path.startswith(prefix):
                    continue
                r = path[len(prefix):]
                if "/" in r:
                    skills.add(r.split("/", 1)[0])
                elif meta.split(" ")[0] == "120000":
                    skills.add(r)
        self.emit("a.skills_count", "git ls-files " + skill_dirs + ": distinct first-level entries", None, len(skills))

        rule_history = (c["RULE_HISTORY_FILES"] or "docs/rule-history.md rule-history.md").split()
        self.emit("a.rule_history_doc_present", "check rule-history docs", None, any(self.tracked(f) for f in rule_history))

        rule_ptn = rx(c["RULE_FILES_REGEX"] or (
            r"^\.cursor/rules/.+\.mdc$|^\.github/instructions/.+\.instructions\.md$|^\.claude/rules/.+\.md$"
            r"|^\.agents/rules/.+\.md$|^\.windsurf/rules/.+\.md$|^\.clinerules/.+\.md$"))
        self.emit("a.rule_files_count", "git ls-files | grep -E RULE_FILES_REGEX", None,
                  sum(1 for p in all_tracked if rule_ptn.search(p)))

        # 窓内に、指示書・ルール・ルール履歴のパスを変えた既定ブランチのコミット（squash なら PR）の数
        rule_cmd = "git log --first-parent --since=<window-start> -- <agent instruction paths> <rule history files> | wc -l"
        rc, out, err = self.git_run("log", "--first-parent", "--since=" + ws, "--format=%H", "--",
                                    *(agent_paths.split() + rule_history))
        if rc == 0:
            self.emit("a.rule_change_commits_window", rule_cmd, None, len(nonempty_lines(out)))
        else:
            self.emit("a.rule_change_commits_window", rule_cmd, None, None, "git log failed: " + one_line(err))

        # -------------------------------------------------------------------
        # B. 要件定義
        # -------------------------------------------------------------------
        # GitHub はリポジトリのルート・docs/・.github/ のどこに置いたテンプレートでも使う（大文字小文字は問わない）
        issue_tmpl = re.compile(r"^(\.github/|docs/)?issue_template(\.md$|/)", re.IGNORECASE)
        pr_tmpl = re.compile(r"^(\.github/|docs/)?pull_request_template(\.md$|/)", re.IGNORECASE)
        self.emit("b.issue_template_exists",
                  "git ls-files: issue_template.md or ISSUE_TEMPLATE/ in root, docs/ or .github/ (case-insensitive)", None,
                  any(issue_tmpl.search(p) for p in all_tracked))
        self.emit("b.pr_template_exists",
                  "git ls-files: pull_request_template.md or PULL_REQUEST_TEMPLATE/ in root, docs/ or .github/ (case-insensitive)", None,
                  any(pr_tmpl.search(p) for p in all_tracked))
        self.gh_int_key("b.issues_open_count", "gh api search/issues q='type:issue state:open' --jq .total_count", None,
                        self.search_args("repo:" + self.nwo + " type:issue state:open", 1))
        self.gh_int_key("b.issues_closed_count", "gh api search/issues q='type:issue state:closed' --jq .total_count", None,
                        self.search_args("repo:" + self.nwo + " type:issue state:closed", 1))

        # -------------------------------------------------------------------
        # C. システム設計・アーキテクチャ
        # -------------------------------------------------------------------
        adr_target = c["ADR_DIR"] or "docs/adr"
        # 索引・テンプレートは ADR として数えない（ファイル名だけでもパスでも一致する）
        adr_non_record = re.compile(r"(^|/)(readme|index|template)[^/]*\.md$", re.IGNORECASE)
        adr_files = [f for f in self.list_file_names(adr_target) if f.endswith(".md") and not adr_non_record.search(f)]
        self.emit("c.adr_count", "git ls-files " + adr_target + " | grep '\\.md$' (excluding README/index/template) | wc -l",
                  None, len(adr_files))
        # ファイル名の最初の数字列を ADR 番号とみなし（先頭のゼロは無視）、同じ番号が複数あるものを列挙する
        numbers = Counter()
        for f in adr_files:
            m = re.match(r"^[^0-9]*([0-9]+)", f)
            if m:
                numbers[re.sub(r"^0+([0-9])", r"\1", m.group(1))] += 1
        self.emit("c.adr_duplicates", "detect duplicate ADR numbers (first digit run in the file name)", None,
                  sorted(n for n, k in numbers.items() if k > 1))

        arch_cfgs = (c["ARCH_LINT_CONFIG_FILES"] or ".importlinter .dependency-cruiser.* .eslintrc-boundaries.* archunit.properties").split()
        self.emit("c.arch_lint_configured", "check arch lint configs", None, any(self.tracked(f) for f in arch_cfgs))
        arch_ptn = c["ARCH_LINT_ENFORCE_PATTERN"] or "lint-imports|import-linter|depcruise|dependency-cruiser|archunit"
        self.emit("c.arch_lint_enforced", "grep arch lint invocation in pre-commit / task runner / CI", None,
                  self.grep_any(arch_ptn, enforce_targets))

        # -------------------------------------------------------------------
        # D. コーディング・開発
        # -------------------------------------------------------------------
        commit_total = int(self.git("rev-list", "--count", "HEAD").strip() or 0)
        self.emit("d.commit_count_total", "git rev-list --count HEAD", None, commit_total)

        commits_window = len(nonempty_lines(self.git("log", "--since=" + ws, "--oneline")))
        self.emit("d.commits_window", "git log --since=<window-start> --oneline | wc -l", None, commits_window,
                  "" if commits_window else "no commits in the window (last commit: " + self.last_commit_date + ")")

        months = Counter(nonempty_lines(self.git("log", "--format=%ad", "--date=format:%Y-%m")))
        self.emit("d.commits_by_month", "git log --format='%ad' --date=format:'%Y-%m' | sort | uniq -c | tail -12", 12,
                  dict(sorted(months.items())[-12:]))

        # 既定ブランチの first-parent 履歴のうち、PR 由来のコミット（squash の `(#N)` / merge commit の `Merge pull request #N`）の割合
        subjects = nonempty_lines(self.git("log", "--first-parent", "--since=" + ws, "--format=%s"))
        pr_subject = re.compile(r"\(#[0-9]+\)|^Merge pull request #[0-9]+")
        pr_cmd = "git log --first-parent --since=<window-start>: subjects with (#N) or 'Merge pull request #N' / all subjects"
        if subjects:
            self.emit("d.pr_commit_ratio_window", pr_cmd, None, ratio3(sum(1 for s in subjects if pr_subject.search(s)), len(subjects)))
        else:
            self.emit("d.pr_commit_ratio_window", pr_cmd, None, None,
                      "no first-parent commits in the window (last commit: " + self.last_commit_date + ")")

        # -------------------------------------------------------------------
        # E. テスト・QA
        # -------------------------------------------------------------------
        try:
            find_expr = FindExpr(c["TEST_FILE_FIND_EXPR"] or DEFAULT_TEST_FIND)
        except ValueError as e:
            die("エラー: TEST_FILE_FIND_EXPR を解釈できません（" + str(e) + "）")
        # 追跡されているファイルのうち、除外ディレクトリの下に無い通常のファイル（symlink は除く）で式に一致するもの
        test_files = [p for p in all_tracked
                      if not under_excluded_dir(p) and os.path.isfile(p) and not os.path.islink(p) and find_expr.match(p)]
        self.emit("e.test_files_count", "find test files (tracked only)", None, len(test_files))

        case_rx = rx(c["TEST_CASE_REGEX"] or r"def test_|it\(|test\(|func Test|#\[test\]|@Test")
        self.emit("e.test_cases_count", "grep test cases across test files", None,
                  sum(count_matching_lines(read_text(p) or "", case_rx) for p in test_files))

        cov_files = (c["COVERAGE_GATE_FILES"] or
                     "pytest.ini pyproject.toml setup.cfg .coveragerc jest.config.js jest.config.ts vitest.config.ts "
                     "vitest.config.js build.gradle build.gradle.kts pom.xml").split()
        self.emit("e.coverage_gate_configured", "check coverage gate in config/workflows", None, self.grep_any(
            "fail-under|fail_under|cov-fail|minimum-coverage|coverageThreshold|jacoco.*minimum"
            "|jacocoTestCoverageVerification|violationRules|koverVerify", cov_files + enforce_targets))

        # -------------------------------------------------------------------
        # F. デプロイ・リリース
        # -------------------------------------------------------------------
        deploy_rx = rx(c["DEPLOY_WORKFLOW_REGEX"] or r"deploy|release|publish|^cd[-_.]", icase=True)
        workflows = self.list_file_names(".github/workflows")
        deploy_files = [w for w in workflows if deploy_rx.search(w)]

        smoke_rx = re.compile(r"smoke|curl|health|verify", re.IGNORECASE)
        self.emit("f.smoke_steps", "grep smoke/health/verify in deploy workflows", None,
                  sum(count_matching_lines(read_text(".github/workflows/" + w) or "", smoke_rx) for w in deploy_files))

        # デプロイ系ワークフローのどれか 1 つに記載があるか、ロールバック手順のドキュメントがあれば true
        rollback = any("rollback" in (read_text(".github/workflows/" + w) or "").lower() for w in deploy_files)
        if not rollback:
            rollback = any(self.tracked(f) for f in (
                c["ROLLBACK_DOC_FILES"] or "docs/rollback.md docs/ops/rollback.md docs/runbooks/rollback.md").split())
        self.emit("f.rollback_doc_present", "check rollback documentation in deploy workflows and docs", None, rollback)

        # デプロイ系ワークフローが 1 件も無ければ gh を呼ばずに {} とする。1 件でも取得できなければキー全体を null で記録する
        deploy_runs: dict = {}
        deploy_failure = ""
        for w in deploy_files:
            if not self.gh_available:
                deploy_failure = self.gh_failure_reason()
                break
            docs = self.gh_json(["run", "list", "-R", self.nwo, "--workflow", w, "--created", ">=" + ws,
                                 "-L", str(GH_LIMIT), "--json", "conclusion"])
            if docs is None:
                deploy_failure = w + ": " + self.gh_last_error()
                break
            concl = Counter()
            for run_ in flatten_pages(docs):
                v = run_.get("conclusion")
                v = "null" if v is None else str(v)
                if v != "":
                    concl[v] += 1
            deploy_runs[w] = dict(sorted(concl.items()))
        if not deploy_failure:
            self.emit("f.deploy_runs", "gh run list for deploy workflows in window", GH_LIMIT, deploy_runs)
        else:
            self.emit_gh_failure("f.deploy_runs", "gh run list for deploy workflows in window", GH_LIMIT, deploy_failure)

        # -------------------------------------------------------------------
        # G. 監視・インシデント対応
        # -------------------------------------------------------------------
        mon_ptn = c["MONITORING_PATTERNS"] or "sentry|uptime|healthcheck|health-check|datadog|newrelic|prometheus|grafana|pagerduty|opentelemetry"
        mon_dirs = (c["MONITORING_DIRS"] or ".github/workflows terraform infra deploy k8s helm scripts").split()
        # scripts には証拠収集スクリプト自身も入るが、grep_any が自分自身を除くので誤検知しない
        self.emit("g.monitoring_configured", "check monitoring configuration", None, self.grep_any(mon_ptn, mon_dirs, icase=True))

        # 窓内に作られた Issue を検索 API で取り、incident / postmortem ラベルが付いたものを数える
        inc_cmd = "gh api --paginate search/issues q='type:issue created:>=<window-start>' | labels matching incident|postmortem"
        docs = self.gh_json(self.search_args("repo:" + self.nwo + " type:issue created:>=" + ws, 100, paginate=True)) \
            if self.gh_available else None
        if docs is not None:
            inc = re.compile(r"incident|postmortem", re.IGNORECASE)
            n = 0
            for d in docs:
                for item in (d.get("items") or []) if isinstance(d, dict) else []:
                    if any(inc.search(lb.get("name") or "") for lb in item.get("labels") or []):
                        n += 1
            self.emit("g.incident_labeled_issues_count", inc_cmd, GH_SEARCH_LIMIT, n)
        else:
            self.emit_gh_failure("g.incident_labeled_issues_count", inc_cmd, GH_SEARCH_LIMIT)

        # -------------------------------------------------------------------
        # H. データ管理
        # -------------------------------------------------------------------
        self.label_key("h.data_management_labels_count", "gh issue list labels matching data management keywords",
                       c["DATA_LABELS_REGEX"] or "dataset|data-pipeline|data-quality|schema|migration|etl")
        self.emit("h.data_integrity_gate_configured", "check data/schema integrity gate in pre-commit / task runner / CI", None,
                  self.grep_any(c["DATA_GATE_PATTERN"] or
                                "validate-data|data-validation|drift|integrity|schema-check|great_expectations|dbt test",
                                enforce_targets))

        # -------------------------------------------------------------------
        # I. 開発環境・パイプラインへの AI 組み込み
        # -------------------------------------------------------------------
        tool_paths = (".claude/settings.json .cursor .cursorrules .github/copilot-instructions.md .github/instructions "
                      ".github/prompts .github/chatmodes .gemini .aider.conf.yml .continue .windsurfrules .clinerules")
        self.emit("i.tool_integration_files", "check AI tool config files (" + tool_paths + ")", None,
                  [p for p in tool_paths.split() if self.tracked(p)])

        # ローカルで強制されるガードレール: pre-commit の repo: local フック数 + .husky のフックファイル数 + lefthook.yml の有無
        precommit_local = 0
        if self.tracked(".pre-commit-config.yaml"):
            precommit_local = sum(1 for line in (read_text(".pre-commit-config.yaml") or "").split("\n") if "repo: local" in line)
        husky = len([f for f in self.list_file_names(".husky") if not f.startswith(".")])
        lefthook = 1 if self.tracked("lefthook.yml") else 0
        self.emit("i.local_guardrail_hooks_count", "count pre-commit repo: local + .husky hooks + lefthook.yml", None,
                  precommit_local + husky + lefthook)

        # AI エージェントの設定で強制されるガードレール（settings.json の hooks、Claude Code の権限の拒否ルール）
        settings_files = ".claude/settings.json .gemini/settings.json"
        hooks, denies, broken = 0, 0, []
        for sf in settings_files.split():
            if not self.tracked(sf):
                continue
            try:
                data = json.loads(read_text(sf) or "")
            except ValueError:
                data = None
            if data is None or data is False:
                broken.append(sf)
                continue
            if isinstance(data, dict):
                hooks += count_agent_hooks(data)
                denies += jq_length((data.get("permissions") or {}).get("deny") or []
                                    if isinstance(data.get("permissions") or {}, dict) else [])
        hooks_cmd = "count hooks in " + settings_files
        denies_cmd = "count permissions.deny rules in " + settings_files
        if not broken:
            self.emit("i.agent_hooks_count", hooks_cmd, None, hooks)
            self.emit("i.agent_permission_denies_count", denies_cmd, None, denies)
        else:
            note = "invalid JSON: " + ", ".join(broken)
            self.emit("i.agent_hooks_count", hooks_cmd, None, None, note)
            self.emit("i.agent_permission_denies_count", denies_cmd, None, None, note)

        # -------------------------------------------------------------------
        # J. AI 利用ポリシーと機械的強制
        # -------------------------------------------------------------------
        gov_paths = ("AGENTS.md CLAUDE.md GEMINI.md .github/copilot-instructions.md .github/instructions .windsurfrules "
                     ".clinerules CONVENTIONS.md docs/ai-policy.md docs/governance.md docs/ai-guidelines.md")
        self.emit("j.governance_docs_present", "check governance docs (" + gov_paths + ")", None,
                  any(self.tracked(p) for p in gov_paths.split()))
        self.emit("j.dependabot_or_renovate_present", "check dependabot/renovate", None, any(self.tracked(p) for p in (
            ".github/dependabot.yml", ".github/dependabot.yaml", ".github/renovate.json", "renovate.json")))
        # キー名は互換のため codeql のままだが、CodeQL 以外のセキュリティ系ワークフローも対象にする
        sec_rx = re.compile(r"codeql|security|audit|snyk|trivy|semgrep", re.IGNORECASE)
        self.emit("j.codeql_security_workflow_present", "check security workflows (codeql/snyk/trivy/semgrep/...)", None,
                  any(sec_rx.search(w) for w in workflows))

        # -------------------------------------------------------------------
        # K. 透明性・監査証跡
        # -------------------------------------------------------------------
        # Co-authored-by トレーラー（キーの大文字小文字は区別しない）のうち、AI エージェントのものだけを数える。
        # 1 コミットに AI の共著者が複数いても 1 件と数える
        ai_co = rx(c["AI_COAUTHOR_REGEX"] or r"claude|anthropic|copilot|openai|codex|chatgpt|gemini|cursor|devin|aider|\[bot\]", icase=True)
        trailer_fmt = "%(trailers:key=Co-authored-by,valueonly,separator=%x1f)"
        trailers = self.git("log", "--format=" + trailer_fmt)
        coauthored = count_matching_lines(trailers, ai_co)
        self.emit("k.coauthored_count", "git log: commits with an AI agent Co-authored-by trailer", None, coauthored)

        models = Counter()
        for v in re.split(r"[\x1f\n]", trailers):
            if v and ai_co.search(v):
                models[re.sub(r"\s*<[^>]*>\s*$", "", v)] += 1
        self.emit("k.coauthored_by_model", "git log: AI agent Co-authored-by names (top 10)", 10,
                  [{"model": m, "count": n} for m, n in sort_counted(models)[:10]])
        self.emit("k.coauthored_ratio_lower_bound", "coauthored_count / commit_count_total", None,
                  ratio3(coauthored, commit_total) if commit_total > 0 else None)

        # 窓内の、マージコミットを除いたコミットに限った割合（歴史の長いリポジトリで、最近の実態を見るため）
        win = self.git("log", "--no-merges", "--since=" + ws, "--format=" + trailer_fmt + "%x1e")
        win_total = win.count("\x1e")
        win_cmd = "git log --no-merges --since=<window-start>: commits with an AI agent Co-authored-by trailer / all commits"
        if win_total > 0:
            win_ai = sum(1 for rec in win.split("\x1e") if ai_co.search(rec))
            self.emit("k.coauthored_ratio_window", win_cmd, None, ratio3(win_ai, win_total))
        else:
            self.emit("k.coauthored_ratio_window", win_cmd, None, None,
                      "no non-merge commits in the window (last commit: " + self.last_commit_date + ")")

        # -------------------------------------------------------------------
        # L. 人間–AI・AI–AI の協働プロトコル
        # -------------------------------------------------------------------
        human_pr_authors = self.collect_l(c)

        # 単独メンテナか：bot を除いたコミット著者（名寄せ後）が 1 名以下なら true。
        # そうでなくても、窓内にマージされた PR の作成者（bot を除く）が 1 名だけなら true とし、判定の根拠を残す
        if human_commit_authors <= 1:
            self.single_author, self.single_author_basis = True, "commit_authors"
        elif human_pr_authors == 1:
            self.single_author, self.single_author_basis = True, "pr_authors"
        else:
            self.single_author, self.single_author_basis = False, None

        # -------------------------------------------------------------------
        # M. 合成ユーザーリサーチ
        # -------------------------------------------------------------------
        ur_ptn = c["USER_RESEARCH_REGEX"] or "persona|ペルソナ|user-research|ux-research|user-interview|usability"
        self.gh_int_key("m.user_research_issues_count",
                        "gh api search/issues q='type:issue created:>=<window-start> <keywords joined with OR>' --jq .total_count", None,
                        self.search_args("repo:" + self.nwo + " type:issue created:>=" + ws + " " + ur_ptn.replace("|", " OR "), 1))
        self.label_key("m.user_research_labels_count", "gh issue list labels matching user research", ur_ptn)

        # -------------------------------------------------------------------
        # N. 継続的改善のフィードバックループ
        # -------------------------------------------------------------------
        doc_targets = c["DOC_DIRS"] or "docs"
        doc_tracked = [d for d in doc_targets.split() if self.tracked(d)]
        retro_ptn = c["RETRO_DOC_REGEX"] or "ふりかえり|振り返り|retrospect|postmortem"
        retro_docs = 0
        if doc_tracked:
            retro_docs = len(nonempty_lines(self.git("grep", "-l", "-i", "-E", "-e", retro_ptn, "--", *(doc_tracked + self.self_excludes))))
        self.emit("n.retro_docs_count", "git grep retro docs in DOC_DIRS (" + doc_targets + ")", None, retro_docs)

        changelog = c["CHANGELOG_FILE"] or "CHANGELOG.md"
        changelog_text = read_text(changelog) if self.tracked(changelog) and os.path.isfile(changelog) else None
        changelog_lines = changelog_text.count("\n") if changelog_text is not None else 0
        changelog_cmd = "wc -l " + changelog
        # 変更履歴のフラグメント（設定したときだけ）：1 ファイルを 1 行と数えて足す
        fragment_dir = c["CHANGELOG_FRAGMENT_DIR"]
        fragments = []
        if fragment_dir:
            fragments = [fragment_dir.rstrip("/") + "/" + f for f in self.list_file_names(fragment_dir)
                         if f.endswith(".md") and not adr_non_record.search(f)]
            changelog_lines += len(fragments)
            changelog_cmd += " + count of fragment files in " + fragment_dir
        self.emit("n.changelog_lines", changelog_cmd, None, changelog_lines)

        retro_pr = c["RETRO_PR_SEARCH"] or "retro OR retrospective OR postmortem OR ふりかえり OR 振り返り in:title"
        self.gh_int_key("n.retro_prs_window_count",
                        "gh api search/issues q='type:pr is:merged merged:>=<window-start> " + retro_pr + "' --jq .total_count", None,
                        self.search_args("repo:" + self.nwo + " type:pr is:merged merged:>=" + ws + " " + retro_pr, 1))

        # -------------------------------------------------------------------
        # O. 価値計測
        # -------------------------------------------------------------------
        val_ptn = c["VALUE_METRIC_REGEX"] or "lead time|リードタイム|サイクルタイム|cycle time|throughput|スループット|dora|deployment frequency|change failure rate|mttr"
        value_mentions = 0
        if doc_tracked:
            # Markdown だけを数える（git grep -n の出力は「パス:行番号:本文」）
            out = self.git("grep", "-n", "-E", "-i", "-e", val_ptn, "--", *(doc_tracked + self.self_excludes))
            md_line = re.compile(r"^[^:]*\.md:[0-9]+:")
            value_mentions = sum(1 for line in nonempty_lines(out) if md_line.search(line))
        self.emit("o.value_metric_mentions_count", "git grep value metrics mentions in DOC_DIRS (" + doc_targets + ")", None, value_mentions)

        quant_rx = rx(c["QUANTITATIVE_IMPACT_REGEX"] or r"[0-9]+(\.[0-9]+)? ?(%|ms|sec|min|秒|分)|短縮|削減|speedup|faster|reduction", icase=True)
        measurement = 0
        if self.tracked(changelog):
            measurement = count_matching_lines(read_text(changelog) or "", quant_rx)
        measurement_cmd = "grep quantitative impact in changelog"
        if fragment_dir:
            measurement += sum(count_matching_lines(read_text(f) or "", quant_rx) for f in fragments)
            measurement_cmd += " and fragments in " + fragment_dir
        self.emit("o.changelog_measurement_lines_count", measurement_cmd, None, measurement)

        # -------------------------------------------------------------------
        # P. ビジョンと適応
        # -------------------------------------------------------------------
        self.label_key("p.roadmap_label_count", "gh issue list labels matching roadmap/explore",
                       c["ROADMAP_LABELS_REGEX"] or "roadmap|explore|探索|rfc|proposal|spike")
        changed = set(nonempty_lines(self.git("log", "--since=" + ws, "--name-only", "--format=", "--", adr_target)))
        self.emit("p.adr_recent_count_window", "git log: ADR files changed in window (excluding README/index/template)", None,
                  len([f for f in changed if f.endswith(".md") and not adr_non_record.search(f)]))

        self.output()

    # -----------------------------------------------------------------------
    def collect_ref(self) -> None:
        """評価したブランチと、既定ブランチとのずれ。"""
        self.current_branch = self.git("branch", "--show-current").strip()
        rc, out, _ = self.git_run("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
        self.default_branch = re.sub(r"^origin/", "", out.strip()) if rc == 0 else ""
        if not self.default_branch:
            for b in ("main", "master"):
                if self.git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/" + b)[0] == 0:
                    self.default_branch = b
                    break
        self.behind_default = None
        # 既定ブランチを評価しているか：ブランチ名が同じか、HEAD が origin/<既定ブランチ> と同じコミットなら true
        # （origin/<既定ブランチ> を git worktree add で取り出すと detached HEAD になり、ブランチ名は空になるため）
        self.is_default_branch = None
        if self.default_branch:
            self.is_default_branch = self.current_branch == self.default_branch
            rc, out, _ = self.git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/" + self.default_branch)
            if rc == 0:
                self.behind_default = int(self.git("rev-list", "--count", "HEAD..refs/remotes/origin/" + self.default_branch).strip() or 0)
                if out.strip() == self.head_sha:
                    self.is_default_branch = True
        # 最後に fetch した日時は FETCH_HEAD の更新日時。メインのチェックアウトで fetch すると共通の git ディレクトリに、
        # worktree で fetch するとその worktree 専用のディレクトリに書かれる。両方を見て新しい方を採る
        mtimes = []
        for p in (os.path.join(self.git("rev-parse", "--git-common-dir").strip(), "FETCH_HEAD"),
                  self.git("rev-parse", "--git-path", "FETCH_HEAD").strip()):
            if p and os.path.exists(p):
                mtimes.append(int(os.path.getmtime(p)))
        self.last_fetch_at = (datetime.fromtimestamp(max(mtimes), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                              if mtimes else "")
        self.uncommitted = self.git("status", "--porcelain", "--untracked-files=no") != ""

    def resolve_repo(self) -> None:
        """対象の owner/name を決め、gh を使えるかを REST API で確かめる。"""
        repo_input = os.environ.get("GH_REPO", "")
        if not repo_input:
            rc, remote, _ = self.git_run("remote", "get-url", "origin")
            remote = remote.strip() if rc == 0 else ""
            if not remote:
                remotes = nonempty_lines(self.git("remote"))
                if remotes:
                    rc, remote, _ = self.git_run("remote", "get-url", remotes[0])
                    remote = remote.strip() if rc == 0 else ""
            s = re.sub(r"/+$", "", remote)
            s = re.sub(r"\.git$", "", s)
            repo_input = re.sub(r"^.*[:/]([^/]+/[^/]+)$", r"\1", s)
        self.repo_input = repo_input
        self.nwo = repo_input
        self.redirected = False
        # 改名・リダイレクトに備え、疎通確認の REST API (repos/<owner/name>) が返す .full_name で正式名を解決する
        if not self.gh_cmd:
            self.gh_unavailable_reason = "gh command not found"
        elif not self.nwo:
            self.gh_unavailable_reason = "no git remotes found"
        else:
            docs = self.gh_json(["api", "repos/" + self.nwo])
            full = docs[0].get("full_name") if docs and isinstance(docs[0], dict) else None
            if full:
                self.gh_available = True
                if full != self.nwo:
                    self.nwo = full
                    self.redirected = True
            else:
                self.gh_unavailable_reason = self.gh_last_error()

    def fetch_issue_labels(self):
        """新しい順に最大 GH_LABEL_LIMIT 件の Issue（PR を除く）に付いたラベル名（REST API）。失敗したら None。"""
        labels, issues, page = [], 0, 1
        while True:
            docs = self.gh_json(["api", "repos/" + self.nwo + "/issues?state=all&per_page=100&page=" + str(page)])
            if docs is None:
                return None
            items = flatten_pages(docs)
            rest = GH_LABEL_LIMIT - issues
            # PR は pull_request キーを持つ（中身が {} でも PR。jq の真偽に合わせ、null・false だけを Issue とみなす）
            selected = [i for i in items if i.get("pull_request") in (None, False)][:max(rest, 0)]
            for i in selected:
                labels.extend(lb.get("name") or "" for lb in i.get("labels") or [])
            issues += len(selected)
            if len(items) < 100 or issues >= GH_LABEL_LIMIT:
                return labels
            page += 1

    def collect_l(self, c: dict):
        """窓内にマージされた PR の一覧を 1 回だけ取得し、レビュー状況・作成者・AI の関与に使う。
        まず GraphQL（gh pr list、1 回で済む）で取り、失敗したら REST（検索 API + PR ごとに 2 回）で取り直す。
        bot のログインは GraphQL の表記（app/<name>）にそろえる（REST では <name>[bot] になる）。
        戻り値は bot を除いた PR 作成者の人数（分からなければ None）。"""
        prs, route, rest_items, detail_error, authors_route = None, "", None, "", ""
        if self.gh_available:
            prs = self.l_merged_prs_graphql()
            if prs is not None:
                route = "gh pr list --state merged --search 'merged:>=<window-start>' (GraphQL)"
            else:
                prs, rest_items, detail_error = self.l_merged_prs_rest()
                if prs is not None:
                    route = "gh api search/issues 'type:pr is:merged merged:>=<window-start>' + pulls/{n} + pulls/{n}/reviews (REST)"
                elif rest_items is not None:
                    authors_route = "gh api search/issues 'type:pr is:merged merged:>=<window-start>' (REST)"

        ai = rx(c["AI_REVIEWER_REGEX"] or "copilot|coderabbit|claude|gemini|codex|cursor|devin|sourcery|qodo|greptile|ellipsis", icase=True)
        agent = rx(c["AI_AGENT_LOGIN_REGEX"] or "copilot|devin|claude|codex|cursor|jules|openhands|sweep|gemini", icase=True)
        bot = re.compile(BOT_NAME_REGEX, re.IGNORECASE)

        def authors_of(rows: list) -> list:
            counted = sort_counted(Counter(r["author"] for r in rows))
            return self.anonymize_authors([{"author": a, "count": n} for a, n in counted], "pr-author")

        def humans_of(rows: list) -> int:
            return len({r["author"] for r in rows if not bot.search(r["author"])})

        if route:
            n = len(prs)
            stats = {"count": n,
                     "with_review": sum(1 for p in prs if p["reviews"] > 0),
                     "with_comments": sum(1 for p in prs if p["comments"] > 0),
                     "avg_additions": (sum(p["additions"] for p in prs) // n) if n else 0}

            def is_ai(login: str) -> bool:
                return ai.search(login) is not None

            def is_human(login: str) -> bool:
                return not is_ai(login) and not bot.search(login)

            approved_after = 0
            for p in prs:
                ai_times = [r["at"] for r in p["rv"] if is_ai(r["login"])]
                if not ai_times:
                    continue
                t = min(ai_times)
                if any(is_human(r["login"]) and r["state"] == "APPROVED" and r["at"] >= t for r in p["rv"]):
                    approved_after += 1
            ai_stats = {"count": n,
                        "ai_authored": sum(1 for p in prs if agent.search(p["author"])),
                        "ai_reviewed": sum(1 for p in prs if any(is_ai(r["login"]) for r in p["rv"])),
                        "human_approved_after_ai_review": approved_after}
            self.emit("l.pr_review_stats_window", route + ": review stats", GH_LIMIT, stats)
            self.emit("l.pr_authors_window", route + ": authors", GH_LIMIT, authors_of(prs))
            self.emit("l.ai_pr_stats_window", route + ": AI-authored / AI-reviewed / human-approved-after-AI-review PRs", GH_LIMIT, ai_stats)
            return humans_of(prs)
        if authors_route:
            reason = detail_error or self.gh_failure_reason()
            self.emit_gh_failure("l.pr_review_stats_window", "gh pr list / gh api: merged PR review stats in window", GH_LIMIT, reason)
            self.emit("l.pr_authors_window", authors_route + ": authors", GH_LIMIT, authors_of(rest_items))
            self.emit_gh_failure("l.ai_pr_stats_window", "gh pr list / gh api: AI involvement in merged PRs in window", GH_LIMIT, reason)
            return humans_of(rest_items)
        reason = self.gh_failure_reason()
        self.emit_gh_failure("l.pr_review_stats_window", "gh pr list / gh api: merged PR review stats in window", GH_LIMIT, reason)
        self.emit_gh_failure("l.pr_authors_window", "gh pr list / gh api: merged PR authors in window", GH_LIMIT, reason)
        self.emit_gh_failure("l.ai_pr_stats_window", "gh pr list / gh api: AI involvement in merged PRs in window", GH_LIMIT, reason)
        return None

    def l_merged_prs_graphql(self):
        docs = self.gh_json(["pr", "list", "-R", self.nwo, "--state", "merged", "--search", "merged:>=" + self.window_start,
                             "--json", "reviews,comments,additions,author", "-L", str(GH_LIMIT)])
        if docs is None:
            return None
        rows = []
        for p in flatten_pages(docs):
            reviews = p.get("reviews") or []
            rows.append({
                "reviews": len(reviews),
                "comments": len(p.get("comments") or []),
                "additions": p.get("additions") or 0,
                # 削除されたユーザーは author が null になる（GitHub の表示に合わせて ghost とする）
                "author": (p.get("author") or {}).get("login") or "ghost",
                "rv": [{"login": (r.get("author") or {}).get("login") or "", "state": r.get("state"),
                        "at": r.get("submittedAt") or ""} for r in reviews],
            })
        return rows

    def l_merged_prs_rest(self):
        """REST フォールバック。戻り値は (PR の行 | None, 検索で取れた作成者の行 | None, 詳細取得の失敗理由)。
        一覧が取れれば作成者は確定できるため、PR ごとの詳細取得で部分失敗しても l.pr_authors_window は保持する。"""
        docs = self.gh_json(self.search_args("repo:" + self.nwo + " type:pr is:merged merged:>=" + self.window_start, 100, paginate=True))
        if docs is None:
            return None, None, ""
        items = []
        for d in docs:
            for it in (d.get("items") or []) if isinstance(d, dict) else []:
                items.append({"number": it.get("number"), "comments": it.get("comments") or 0,
                              "author": rest_login(it.get("user") or {})})
        items = items[:GH_LIMIT]
        rows = []
        for it in items:
            pr = self.gh_json(["api", "repos/" + self.nwo + "/pulls/" + str(it["number"])])
            if pr is None:
                return None, items, "PR #" + str(it["number"]) + " additions: " + self.gh_last_error()
            rv_docs = self.gh_json(["api", "--paginate", "repos/" + self.nwo + "/pulls/" + str(it["number"]) + "/reviews?per_page=100"])
            if rv_docs is None:
                return None, items, "PR #" + str(it["number"]) + " reviews: " + self.gh_last_error()
            rv = [{"login": rest_login(r.get("user") or {}), "state": r.get("state"), "at": r.get("submitted_at") or ""}
                  for r in flatten_pages(rv_docs)]
            additions = pr[0].get("additions") if pr and isinstance(pr[0], dict) else 0
            rows.append({"reviews": len(rv), "comments": it["comments"], "additions": additions or 0,
                         "author": it["author"], "rv": rv})
        return rows, items, ""

    # -----------------------------------------------------------------------
    def output(self) -> None:
        def nz(v: str):
            return v if v else None

        doc = {
            "header": {
                "repository": self.nwo,
                "repository_input": nz(self.repo_input),
                "head_sha": self.head_sha,
                "evaluated_ref": {
                    "branch": nz(self.current_branch),
                    "sha": self.head_sha,
                    "default_branch": nz(self.default_branch),
                    "is_default_branch": self.is_default_branch,
                    "behind_default": self.behind_default,
                    "last_fetch_at": nz(self.last_fetch_at),
                    "uncommitted_changes": self.uncommitted,
                },
                "assessed_at": self.assessed_date,
                "criteria_version": CRITERIA_VERSION,
                "skill_version": SKILL_VERSION,
                "framework_checked_at": nz(self.framework_checked_at),
                "scoring_model": nz(self.scoring_model),
                "preflight": {
                    "platform": sys.platform,
                    "windows": IS_WINDOWS,
                    "runtime": "python",
                    "python_version": "%d.%d.%d" % sys.version_info[:3],
                    "git_version": nz(self.pf_git_version),
                    "gh_found": self.pf_gh_found,
                    "gh_unavailable_reason": nz(self.gh_unavailable_reason),
                },
                "window": {"start": self.window_start, "end": self.assessed_date, "days": self.window_days},
                "last_commit_date": self.last_commit_date,
                "authors_top5": self.authors_top5,
                "single_author": self.single_author,
                "single_author_basis": self.single_author_basis,
                "authors_anonymized": self.anonymize,
                "gh_available": self.gh_available,
                "collection_errors": [k for k, v in self.evidence.items() if v.get("error") is not None],
                "config": self.config,
            },
            "evidence": self.evidence,
        }
        text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        if self.out_path:
            with open(self.out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
            sys.stdout.flush()

        # 評価したコミットが既定ブランチの最新と違えば、標準エラーに知らせる（出力 JSON は壊さない）
        if self.redirected:
            warn("警告: リポジトリ名が " + self.repo_input + " から " + self.nwo + " に解決されたため、正式名で取得しました。")
        if self.behind_default:
            warn("警告: HEAD は origin/" + self.default_branch + " より " + str(self.behind_default) + " コミット遅れています（最終 fetch: "
                 + (self.last_fetch_at or "不明") + "）。最新を評価するなら fetch してから origin/" + self.default_branch
                 + " を別の worktree に取り出して実行してください。")
        if self.is_default_branch is False:
            warn("警告: 評価したのは既定ブランチ（" + self.default_branch + "）ではなく " + (self.current_branch or "detached HEAD") + " です。")
        if self.uncommitted:
            warn("警告: 追跡されているファイルに未コミットの変更があります。ファイルの中身は作業ツリーの内容で数えています。")
        errors = [k + ": " + str(v["error"]) for k, v in self.evidence.items() if v.get("error") is not None]
        if errors:
            warn("警告: 次のキーは GitHub から取得できなかったため null にしました。採点では 0 ではなく「未取得」として扱ってください。")
            for e in errors:
                warn("  - " + e)


def rest_login(user: dict) -> str:
    """REST API のユーザーを GraphQL の表記にそろえる（bot は app/<name>）。"""
    login = user.get("login") or ""
    if user.get("type") == "Bot":
        return "app/" + re.sub(r"\[bot\]$", "", login)
    return login


def _iter_values(x):
    if isinstance(x, dict):
        return list(x.values())
    if isinstance(x, list):
        return x
    return []


def count_agent_hooks(settings: dict) -> int:
    """settings.json の hooks の数（jq の [(.hooks // {}) | .[]? | .[]? | .hooks[]?] | length と同じ）。"""
    n = 0
    for event in _iter_values(settings.get("hooks") or {}):
        for matcher in _iter_values(event):
            if isinstance(matcher, dict):
                n += len(_iter_values(matcher.get("hooks")))
    return n


def jq_length(x) -> int:
    if isinstance(x, (list, dict, str)):
        return len(x)
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return int(abs(x))
    return 0


if __name__ == "__main__":
    if sys.version_info < (3, 8):
        sys.stderr.write("エラー: Python 3.8 以上が必要です。導入: " + install_hint("python") + "\n")
        sys.exit(3)
    setup_stdio()
    Collector(sys.argv[1:]).main()

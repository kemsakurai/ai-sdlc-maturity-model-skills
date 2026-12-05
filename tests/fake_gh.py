#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""収集器のテストで本物の gh の代わりに呼ばれる偽の gh。

FAKE_GH_MODE で振る舞いを切り替える。呼ばれた回数を FAKE_GH_COUNTER に数え、引数を FAKE_GH_LOG に 1 行ずつ残す。
gh api には REST API の生の応答（JSON）を返す。--jq / -q が付いたとき（bash 版の収集器）は、本物の jq で式を評価する。
  unauth    : 常に「未認証」で失敗する（再試行しても直らない失敗）
  ok        : 常に成功する
  flaky     : 奇数回目の呼び出しは HTTP 502 で失敗し、偶数回目は成功する（一時的な失敗）
  ratelimit : 奇数回目の呼び出しは HTTP 403 のレート制限で失敗し、偶数回目は成功する（一時的な失敗）
  down      : 最初の疎通確認だけ成功し、ほかは常に HTTP 502 で失敗する（継続的な失敗）
  notfound  : 最初の疎通確認だけ成功し、ほかは常に HTTP 404 で失敗する（再試行しても直らない失敗）
  nographql : GraphQL を使う gh pr list だけ HTTP 403 で失敗し、REST は成功する（Claude Code on the web 等）
  redirect  : repos/example/old-repo が example/repo を返し、以降の API は example/repo でだけ成功する
  partial_l : GraphQL が 502 で失敗し、REST の検索一覧は成功するが pulls/*/reviews が 502 で失敗する（部分失敗）
"""
import json
import os
import re
import subprocess
import sys

# PR 7（bob）は AI のレビューの後に人が承認。PR 8 は AI エージェントが作り、レビューが無い
SEARCH_MERGED = {"total_count": 2, "items": [
    {"number": 7, "comments": 0, "user": {"login": "bob", "type": "User"}},
    {"number": 8, "comments": 2, "user": {"login": "copilot-swe-agent[bot]", "type": "Bot"}},
]}
SEARCH_OTHER = {"total_count": 3, "items": [
    {"labels": [{"name": "incident"}]}, {"labels": [{"name": "Postmortem"}]}, {"labels": [{"name": "bug"}]},
]}
# bob の PR は AI のレビューの後に人が承認。AI エージェントの PR は、人が承認した後に AI がレビュー
PR_LIST = [
    {"reviews": [{"author": {"login": "copilot-pull-request-reviewer"}, "state": "COMMENTED", "submittedAt": "2026-01-01T00:00:00Z"},
                 {"author": {"login": "carol"}, "state": "APPROVED", "submittedAt": "2026-01-02T00:00:00Z"}],
     "comments": [], "additions": 10, "author": {"login": "bob"}},
    {"reviews": [{"author": {"login": "carol"}, "state": "APPROVED", "submittedAt": "2026-01-01T00:00:00Z"},
                 {"author": {"login": "copilot-pull-request-reviewer"}, "state": "COMMENTED", "submittedAt": "2026-01-02T00:00:00Z"}],
     "comments": [1], "additions": 30, "author": {"login": "app/copilot-swe-agent"}},
]
RUNS = [{"conclusion": "success"}, {"conclusion": "success"}, {"conclusion": "failure"}]


def api_response(endpoint, q):
    if endpoint in ("repos/example/old-repo", "repos/example/repo"):
        return {"full_name": "example/repo"}
    if endpoint.startswith("repos/example/repo/issues?") and endpoint.endswith("page=1"):
        return [{"labels": [{"name": "dataset"}, {"name": "roadmap"}]}, {"pull_request": {}, "labels": [{"name": "dataset"}]}]
    if endpoint.startswith("repos/example/repo/issues?"):
        return []
    if endpoint == "repos/example/repo/pulls/7":
        return {"additions": 10}
    if endpoint == "repos/example/repo/pulls/8":
        return {"additions": 30}
    if endpoint.startswith("repos/example/repo/pulls/7/reviews?"):
        return [{"user": {"login": "Copilot", "type": "Bot"}, "state": "COMMENTED", "submitted_at": "2026-01-01T00:00:00Z"},
                {"user": {"login": "carol", "type": "User"}, "state": "APPROVED", "submitted_at": "2026-01-02T00:00:00Z"}]
    if endpoint.startswith("repos/example/repo/pulls/8/reviews?"):
        return []
    if endpoint == "search/issues":
        return SEARCH_MERGED if "is:merged" in q else SEARCH_OTHER
    sys.stderr.write("fake gh: unknown endpoint " + endpoint + "\n")
    sys.exit(1)


def emit(obj, jq_expr):
    text = json.dumps(obj, ensure_ascii=False)
    if jq_expr:
        p = subprocess.run(["jq", "-r", jq_expr], input=text.encode("utf-8"), stdout=subprocess.PIPE)
        sys.stdout.buffer.write(p.stdout)
        sys.exit(p.returncode)
    sys.stdout.write(text + "\n")
    sys.exit(0)


def succeed(args):
    if args[0] == "api":
        endpoint, q, jq_expr = "", "", ""
        i = 1
        while i < len(args):
            a = args[i]
            if a == "-X":
                i += 2
            elif a == "--paginate":
                i += 1
            elif a == "-f":
                if args[i + 1].startswith("q="):
                    q = args[i + 1][2:]
                i += 2
            elif a == "--jq":
                jq_expr = args[i + 1]
                i += 2
            else:
                endpoint = a
                i += 1
        emit(api_response(endpoint, q), jq_expr)
    jq_expr = ""
    if "-q" in args:
        jq_expr = args[args.index("-q") + 1]
    if args[:2] == ["run", "list"]:
        emit(RUNS, jq_expr)
    if args[:2] == ["pr", "list"]:
        emit(PR_LIST, jq_expr)
    sys.stderr.write("fake gh: unknown command " + " ".join(args) + "\n")
    sys.exit(1)


def fail(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)


def main():
    args = sys.argv[1:]
    counter = os.environ["FAKE_GH_COUNTER"]
    try:
        with open(counter, encoding="utf-8") as f:
            n = int(f.read().strip() or 0) + 1
    except OSError:
        n = 1
    with open(counter, "w", encoding="utf-8") as f:
        f.write(str(n))
    with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as f:
        f.write(" ".join(args) + "\n")

    # 疎通確認（repos/<owner/name> だけを取る呼び出し）
    is_probe = len(args) >= 2 and args[0] == "api" and args[1] == "repos/example/repo"
    mode = os.environ.get("FAKE_GH_MODE", "unauth")
    joined = " ".join(args)
    if mode == "unauth":
        fail("To get started with GitHub CLI, please run:  gh auth login")
    if mode == "ok":
        succeed(args)
    if mode == "flaky":
        if n % 2 == 0:
            succeed(args)
        fail("HTTP 502: Bad Gateway")
    if mode == "ratelimit":
        if n % 2 == 0:
            succeed(args)
        fail("HTTP 403: API rate limit exceeded for user ID 1.")
    if mode == "down":
        if is_probe:
            succeed(args)
        fail("HTTP 502: Bad Gateway")
    if mode == "notfound":
        if is_probe:
            succeed(args)
        fail("HTTP 404: Not Found")
    if mode == "nographql":
        if args[:2] == ["pr", "list"]:
            fail("HTTP 403: Forbidden (https://api.github.com/graphql)")
        succeed(args)
    if mode == "redirect":
        if len(args) >= 2 and args[0] == "api" and args[1] == "repos/example/old-repo":
            succeed(args)
        if "example/old-repo" in joined:
            fail("fake gh: unredirected old-repo in " + joined)
        if args[:2] in (["pr", "list"], ["run", "list"]) and not re.search(r"(^| )-R example/repo( |$)", joined):
            fail("fake gh: missing -R example/repo in " + joined)
        succeed(args)
    if mode == "partial_l":
        if args[:2] == ["pr", "list"]:
            fail("HTTP 502: Bad Gateway (https://api.github.com/graphql)")
        if "/reviews" in joined:
            fail("HTTP 502: Bad Gateway")
        succeed(args)
    fail("fake gh: unknown mode " + mode)


if __name__ == "__main__":
    main()

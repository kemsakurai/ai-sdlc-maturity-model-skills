#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bash 版（collect-evidence.template.sh）と Python 版（collect_evidence.template.py）が同じ証拠 JSON を出すことを確かめる差分テスト。

比べないのは、実行環境を表す header.preflight と、取得時刻（evidence.*.collected_at・header.assessed_at）だけ。
それ以外（値・command・limit・note・error・header の残り）はすべて一致しなければならない。

使い方:
  python3 tests/collector_parity_test.py                 # 偽の gh を使った fixture で比べる
  python3 tests/collector_parity_test.py --real <path>…  # 加えて、実在のリポジトリを本物の gh で比べる（認証済みの gh が要る）
必要なもの: Python 3.8 以上、git、bash、jq（bash 版を動かすため。Windows では Git Bash）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collector_fixture as fx  # noqa: E402

FAILED = False
# Python 版で足した設定キー（0.3.6〜）。bash 版には無い
PY_ONLY_CONFIG_KEYS = ["CHANGELOG_FRAGMENT_DIR"]


def strip_volatile(doc: dict) -> dict:
    doc = json.loads(json.dumps(doc))
    doc["header"].pop("preflight", None)
    doc["header"].pop("assessed_at", None)
    for v in doc["evidence"].values():
        v.pop("collected_at", None)
    return doc


def diff(a, b, path="") -> list:
    """2 つの JSON の違う場所を列挙する。"""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        if list(a.keys()) != list(b.keys()) and set(a.keys()) == set(b.keys()):
            out.append(path + ": キーの順序が違う")
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(path + "/" + k + ": bash に無い")
            elif k not in b:
                out.append(path + "/" + k + ": python に無い")
            else:
                out.extend(diff(a[k], b[k], path + "/" + k))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out.extend(diff(x, y, path + "[" + str(i) + "]"))
        return out
    if a != b or type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return [path + ": bash=" + json.dumps(a, ensure_ascii=False)[:200] + " python=" + json.dumps(b, ensure_ascii=False)[:200]]
    return []


def run(cmd: list, env: dict, desc: str):
    p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        return json.loads(p.stdout.decode("utf-8")), p.stderr.decode("utf-8", "replace")
    except ValueError:
        print("FAIL - " + desc + ": JSON を出力しなかった (rc=%d)" % p.returncode)
        print(p.stderr.decode("utf-8", "replace"))
        return None, ""


def compare(desc: str, sh: str, py: str, target: str, env: dict, args=None) -> None:
    global FAILED
    args = args or []
    # 並べ替えの同順位の扱いをそろえるため、bash 版は C ロケールで動かす（Python 版はコードポイント順で並べる）
    env_sh = dict(env, LC_ALL="C")
    a, err_a = run(["bash", sh, target] + args, env_sh, desc + " (bash)")
    b, err_b = run([sys.executable, py, target] + args, env, desc + " (python)")
    if a is None or b is None:
        FAILED = True
        return
    # Python 版で足した設定キー（bash 版に無い）は、空なら値に影響しないので比べない
    for k in PY_ONLY_CONFIG_KEYS:
        if k not in a["header"]["config"] and b["header"]["config"].get(k) == "":
            del b["header"]["config"][k]
    d = diff(strip_volatile(a), strip_volatile(b))
    if d:
        FAILED = True
        print("FAIL - " + desc)
        for line in d[:40]:
            print("     " + line)
    else:
        print("ok   - " + desc + "（%d キー）" % len(a["evidence"]))
    if err_a.replace("\r", "") != err_b.replace("\r", ""):
        FAILED = True
        print("FAIL - " + desc + ": 標準エラーの警告が違う")
        print("     bash:   " + err_a.replace("\n", "\n             "))
        print("     python: " + err_b.replace("\n", "\n             "))


def main(argv: list) -> int:
    real = []
    if argv[:1] == ["--real"]:
        real = argv[1:]
    if not shutil.which("bash") or not shutil.which("jq"):
        print("skip - bash と jq が無いので差分テストを飛ばします")
        return 0
    work = tempfile.mkdtemp()
    try:
        sh = os.path.join(work, "default.sh")
        py = os.path.join(work, "default.py")
        fx.generate(fx.SH_TPL, sh)
        fx.generate(fx.PY_TPL, py)
        repo = fx.build_repo(work)
        old = fx.build_old_repo(work)

        # bash 版にも同じ偽の gh を使わせる（PATH の先頭に置く）
        bindir = os.path.join(work, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8", newline="\n") as f:
            f.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable.replace("\\", "/"), fx.FAKE_GH.replace("\\", "/")))
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        base = fx.git_env(work)
        base.update({"PATH": bindir + os.pathsep + base["PATH"], "COLLECT_EVIDENCE_GH": fx.FAKE_GH, "GH_RETRY_SLEEP": "0",
                     "FAKE_GH_COUNTER": os.path.join(work, "gh-calls"), "FAKE_GH_LOG": os.path.join(work, "gh-log")})
        base.pop("GH_REPO", None)
        for mode in ("unauth", "ok", "nographql", "partial_l", "down", "notfound"):
            env = dict(base, FAKE_GH_MODE=mode, GH_RETRY_MAX="1")
            compare("fixture（gh: %s）" % mode, sh, py, repo, env)
        compare("fixture（匿名化）", sh, py, repo, dict(base, FAKE_GH_MODE="ok"), ["--anonymize-authors", "--scoring-model", "m-1"])
        compare("fixture（改名）", sh, py, repo, dict(base, FAKE_GH_MODE="redirect", GH_REPO="example/old-repo"))
        compare("休眠中・リモートなし", sh, py, old, dict(base, FAKE_GH_MODE="ok"))
        compare("fixture（窓 3650 日）", sh, py, repo, dict(base, FAKE_GH_MODE="unauth"), ["--window-days", "3650"])

        # 実在のリポジトリを本物の gh で比べる
        for path in real:
            env = dict(os.environ)
            env.pop("COLLECT_EVIDENCE_GH", None)
            compare("実リポジトリ " + path, sh, py, path, env)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if FAILED:
        print("テストに失敗しました")
        return 1
    print("すべてのテストに合格しました")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

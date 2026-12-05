#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 改善アドバイスの制約違反を検査するスクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 check_advice.py --result <assessment-result.json> --advice <advice.json> [--profile <context-profile.json>]
#
# 検査すること（違反が 1 件でもあれば終了コード 1）:
#   - 助言が、渡された凍結結果（assessment-result.json のハッシュと証拠 JSON のハッシュ）に対するものか
#   - スコア・レベルを書き換える欄（score / scores / level / new_score / expected_level）が無いか
#   - 「レベル N になる」のような昇格の断言が無いか
#   - 施策の対象が、採点済み（N/A・保留でない）の項目か。本人が「上げなくてよい」と申告した項目でないか
#   - 施策の証拠キーが証拠 JSON に実在するか。現在 2 以上の項目には運用実績の閾値（証拠キーを含む式）があるか
#   - 前提がプロファイルの回答に対応しているか。申告でない（推測・不明の）回答に頼る前提が未確認の一覧に載っているか
#   - プロファイルなしのモードで前提を使っていないか。依存する施策の id が実在するか。「やらない方がよいこと」の欄があるか
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ）
# =============================================================================
"""改善アドバイス（advice.json）が凍結した採点結果と文脈プロファイルの制約を守っているかを検査する。"""

import argparse
import hashlib
import json
import re
import sys
from typing import Any, Dict, Iterator, List, Optional, Tuple

ADVICE_SCHEMA = "ai-sdlc-advice/1"
RESULT_SCHEMA = "ai-sdlc-assessment-result/1"
PROFILE_SCHEMA = "ai-sdlc-context-profile/1"
FORBIDDEN_FIELDS = {"score", "scores", "level", "new_score", "expected_level", "target_level"}
# 昇格の断言（「レベル 3 になる」「レベル3に上がる」「will reach level 3」など）
ASSERTION_RE = re.compile(
    r"(レベル\s*[-−]?\d\s*(に|へ)\s*(なる|なります|上がる|上がります|昇格|到達)|"
    r"\b(will|would)\s+(reach|become|be\s+raised\s+to|move\s+to)\s+level\s*\d)",
    re.IGNORECASE,
)
EVIDENCE_KEY_RE = re.compile(r"\b[a-p]\.[a-z0-9_]+\b")


class InputError(Exception):
    """入力の誤り。メッセージを標準エラーに出して終了コード 2 で終える。"""


def load(path: str, what: str) -> Tuple[Any, str]:
    """JSON を読み、内容とファイルの sha256 を返す。"""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise InputError(f"{what}が見つかりません: {path}") from None
    try:
        return json.loads(data.decode("utf-8-sig")), hashlib.sha256(data).hexdigest()
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InputError(f"{what}が正しい JSON ではありません: {path}") from None


def walk(obj: Any, path: str = "") -> Iterator[Tuple[str, Any]]:
    """入れ子の辞書・配列を (パス, 値) で辿る。辞書のキーも値として返す。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            yield p, k
            yield from walk(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def check(result: Dict[str, Any], result_sha: str, advice: Dict[str, Any], profile: Optional[Dict[str, Any]],
          profile_sha: Optional[str]) -> Dict[str, Any]:
    """違反と警告の一覧を作る。"""
    violations: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def bad(rule: str, detail: str, where: str = "") -> None:
        violations.append({"rule": rule, "where": where, "detail": detail})

    if result.get("schema") != RESULT_SCHEMA:
        raise InputError(f"assessment-result.json の schema が {RESULT_SCHEMA} ではありません")
    if advice.get("schema") != ADVICE_SCHEMA:
        bad("schema", f"advice.json の schema は {ADVICE_SCHEMA} にしてください")
    if profile is not None and profile.get("schema") != PROFILE_SCHEMA:
        bad("schema", f"context-profile.json の schema は {PROFILE_SCHEMA} にしてください")

    # 1. 凍結した結果に対する助言か
    basis = advice.get("basis") or {}
    if basis.get("result_sha256") != result_sha:
        bad("frozen-basis", "basis.result_sha256 が渡された assessment-result.json のハッシュと一致しません（凍結後に結果が変わったか、別の結果への助言）")
    if basis.get("evidence_sha256") != (result.get("basis") or {}).get("evidence_sha256"):
        bad("frozen-basis", "basis.evidence_sha256 が凍結結果の証拠 JSON のハッシュと一致しません")

    # 2. スコアの書き換え欄と昇格の断言
    for path, v in walk(advice):
        if isinstance(v, str) and path.split(".")[-1] == v and v.lower() in FORBIDDEN_FIELDS:
            bad("no-rescoring", f"スコア・レベルを書く欄 {v!r} は置けません", path)
        elif isinstance(v, str) and ASSERTION_RE.search(v):
            bad("no-level-assertion", f"昇格の断言があります: {ASSERTION_RE.search(v).group(0)!r}（効く証拠キーまでを書く）", path)

    # 3. モードとプロファイル
    mode = advice.get("mode")
    answers: Dict[str, Any] = (profile or {}).get("answers") or {}
    if mode not in ("profile", "no-profile"):
        bad("mode", 'mode は "profile" か "no-profile" にしてください')
    if mode == "profile":
        if profile is None:
            bad("mode", 'mode が "profile" なのに context-profile.json が渡されていません')
        elif basis.get("profile_sha256") != profile_sha:
            bad("frozen-basis", "basis.profile_sha256 が渡された context-profile.json のハッシュと一致しません")
    unverified = set(advice.get("unverified_assumptions") or [])
    deprioritized = set()
    dep = answers.get("deprioritized_items") or {}
    if dep.get("source") == "declared":
        for x in dep.get("value") or []:
            deprioritized.add(x.get("item") if isinstance(x, dict) else x)

    # 4. 施策
    items: Dict[str, Any] = result.get("items") or {}
    ev_keys = set(result.get("evidence_keys") or [])
    actions = advice.get("actions")
    if not isinstance(actions, list):
        bad("actions", "actions は配列にしてください")
        actions = []
    ids = [a.get("id") for a in actions if isinstance(a, dict)]
    if len(ids) != len(set(ids)):
        bad("actions", "actions の id が重複しています")
    for i, a in enumerate(actions):
        where = f"actions[{i}]"
        if not isinstance(a, dict):
            bad("actions", "施策はオブジェクトにしてください", where)
            continue
        targets = a.get("target_items") or []
        if not targets:
            bad("target", "target_items が空です", where)
        for t in targets:
            it = items.get(t)
            if it is None:
                bad("target", f"項目 {t!r} は A〜P にありません", where)
                continue
            if it.get("status") != "scored":
                bad("target", f"項目 {t} は {it.get('status')}（N/A・保留）なので施策の対象にできません", where)
            if t in deprioritized:
                bad("respect-profile", f"項目 {t} は本人が「上げなくてよい」と申告しています", where)
            if isinstance(it.get("score"), int) and it["score"] >= 2:
                thr = a.get("operational_threshold") or ""
                if not [k for k in EVIDENCE_KEY_RE.findall(thr) if k in ev_keys]:
                    bad("operational-threshold", f"項目 {t} は現在 {it['score']} なので、operational_threshold に運用実績の閾値（実在する証拠キーを含む式）が要ります", where)
        keys = a.get("evidence_keys") or []
        if not keys:
            bad("evidence-keys", "evidence_keys が空です（施策がどの証拠キーに効くかを書く）", where)
        for k in keys:
            if k not in ev_keys:
                bad("evidence-keys", f"証拠キー {k} は証拠 JSON にありません", where)
        if keys and targets and not any(k in (items.get(t) or {}).get("reference_keys", []) for t in targets for k in keys):
            warnings.append({"rule": "evidence-keys", "where": where, "detail": "対象項目の「参照する証拠キー」を 1 つも含んでいません"})
        for d in a.get("depends_on") or []:
            if d not in ids:
                bad("depends-on", f"依存先の施策 {d!r} がありません", where)
        for asm in a.get("assumptions") or []:
            if mode == "no-profile":
                bad("assumptions", f"プロファイルなしのモードでは前提 {asm!r} を使えません", where)
            elif asm not in answers:
                bad("assumptions", f"前提 {asm!r} はプロファイルの回答にありません", where)
            elif (answers[asm] or {}).get("source") != "declared" and asm not in unverified:
                bad("assumptions", f"前提 {asm!r} は申告ではない回答（{(answers[asm] or {}).get('source')}）なので unverified_assumptions に載せてください", where)

    if not isinstance(advice.get("avoid"), list):
        bad("avoid", "「やらない方がよいこと」の欄 avoid（配列。無ければ空配列）がありません")

    return {"ok": not violations, "violations": violations, "warnings": warnings}


def main(argv: Optional[List[str]] = None) -> int:
    """引数を解釈して検査し、結果の JSON を標準出力に出す。違反があれば 1、入力の誤りは 2。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="改善アドバイスの制約違反を検査する")
    parser.add_argument("--result", required=True, help="凍結した assessment-result.json")
    parser.add_argument("--advice", required=True, help="検査する advice.json")
    parser.add_argument("--profile", help="context-profile.json（プロファイルなしのモードでは省略）")
    args = parser.parse_args(argv)
    try:
        result, result_sha = load(args.result, "assessment-result.json ")
        advice, _ = load(args.advice, "advice.json ")
        profile, profile_sha = load(args.profile, "context-profile.json ") if args.profile else (None, None)
        report = check(result, result_sha, advice, profile, profile_sha)
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

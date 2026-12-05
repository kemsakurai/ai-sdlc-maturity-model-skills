#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 成熟度アセスメントのスコア集計・検算・証拠 JSON 検査スクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 verify_assessment.py [--scores <scores.json> | --scores-json '<json>'] [--evidence <evidence.json>]
#   （Windows では `py -3 verify_assessment.py ...` または `python verify_assessment.py ...`）
#
#   --scores / --scores-json : A〜P の 16 項目のスコア（-1〜5 の整数または "N/A"）
#     オブジェクト形式 {"A":3,"B":2,...,"P":3} または 16 要素の配列形式 [3,2,3,...,3] を受け付ける。
#   --evidence : 証拠収集スクリプト（collect_evidence.py）が出力した証拠 JSON ファイル。
#     未取得キー（value == null）、取得上限到達（value >= limit）、件数の矛盾を検出する。
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ。jq・awk は不要）
#
# 集計は順序尺度（-1〜5）として扱い、中央値と最小値だけを出す。平均は順序尺度では意味を持たないため出さない。
# =============================================================================
"""AI-SDLC 成熟度アセスメントのスコア集計・検算と証拠 JSON の検査を行う。"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Union

KEYS16 = list("ABCDEFGHIJKLMNOP")
AXES = [
    ("AI リテラシー・コンピテンシー", ["A"]),
    ("ワークフロー・SDLC 統合", ["B", "C", "D", "E", "F", "G", "H"]),
    ("ツーリング統合", ["I"]),
    ("信頼・安全・ガバナンス", ["J", "K"]),
    ("AI 協働", ["L", "M"]),
    ("事業インパクト・革新", ["N", "O", "P"]),
]

Score = Union[int, str]


class InputError(Exception):
    """入力の誤り。メッセージを標準エラーに出して終了コード 1 で終える。"""


def is_valid_score(v: Any) -> bool:
    """-1〜5 の整数、または "N/A" なら True。"""
    if v == "N/A":
        return True
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return -1 <= v <= 5
    if isinstance(v, float):
        return v.is_integer() and -1 <= v <= 5
    return False


def normalize_number(v: Any) -> Any:
    """3.0 のような整数値の float を int にする（JSON 出力を jq 版と同じ見た目にするため）。"""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def median(values: List[float]) -> Union[float, int, str]:
    """中央値。要素が無ければ "N/A"。"""
    if not values:
        return "N/A"
    s = sorted(values)
    n = len(s)
    if n % 2 == 1:
        return normalize_number(s[(n - 1) // 2])
    return normalize_number((s[n // 2 - 1] + s[n // 2]) / 2)


def normalize_scores(raw: Any) -> Dict[str, Score]:
    """配列（16 要素）またはオブジェクト（A..P）を {項目: スコア} に正規化して検証する。"""
    if isinstance(raw, list):
        if len(raw) != 16:
            raise InputError("スコア配列は 16 要素である必要があります")
        items = dict(zip(KEYS16, raw))
    elif isinstance(raw, dict):
        items = raw
    else:
        raise InputError("スコアはオブジェクトまたは 16 要素の配列である必要があります")

    missing = [k for k in KEYS16 if k not in items]
    if missing:
        raise InputError(f"不足している項目があります: {', '.join(missing)}")
    invalid = [k for k in KEYS16 if not is_valid_score(items[k])]
    if invalid:
        raise InputError(f'不正なスコア値があります（-1〜5 の整数または "N/A"）: {", ".join(invalid)}')
    return {k: normalize_number(items[k]) for k in KEYS16}


def summarize_scores(raw: Any) -> Dict[str, Any]:
    """16 項目のスコアから全体・軸別の中央値と最小値（階層準拠）を求める。"""
    items = normalize_scores(raw)
    na_items = [k for k in KEYS16 if items[k] == "N/A"]
    valid_keys = [k for k in KEYS16 if items[k] != "N/A"]
    vals = [items[k] for k in valid_keys]
    if not vals:
        raise InputError("N/A 以外の有効な項目が 0 件です")

    min_val = min(vals)
    axes = []
    for name, axis_keys in AXES:
        av = [items[k] for k in axis_keys if items[k] != "N/A"]
        axes.append(
            {
                "name": name,
                "items": axis_keys,
                "na_items": [k for k in axis_keys if items[k] == "N/A"],
                "min": min(av) if av else "N/A",
                "median": median(av),
            }
        )
    return {
        "valid": True,
        "items": items,
        "na_items": na_items,
        "overall": {
            "count": len(vals),
            "median": median(vals),
            "min": min_val,
            "min_items": [k for k in valid_keys if items[k] == min_val],
        },
        "axes": axes,
    }


def _num(v: Any) -> Optional[float]:
    """数値なら返し、それ以外（null・文字列・真偽値）は None。"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


def _value(ev: Dict[str, Any], key: str) -> Any:
    entry = ev.get(key)
    return entry.get("value") if isinstance(entry, dict) else None


def check_evidence(doc: Any) -> Dict[str, Any]:
    """証拠 JSON の未取得キー・取得上限到達・件数の矛盾を検出する。"""
    if not isinstance(doc, dict) or not isinstance(doc.get("evidence"), dict):
        raise InputError("証拠 JSON に .evidence オブジェクトがありません")
    ev: Dict[str, Any] = doc["evidence"]
    header = doc.get("header") if isinstance(doc.get("header"), dict) else {}
    hdr_errors = header.get("collection_errors") or []

    # 1. 未取得キー（value == null）: 0 として扱わない対象
    uncollected = []
    for key in sorted(ev):
        entry = ev[key] if isinstance(ev[key], dict) else {}
        if entry.get("value") is None:
            uncollected.append(
                {
                    "key": key,
                    "error": entry.get("error"),
                    "note": entry.get("note"),
                    "in_collection_errors": key in hdr_errors,
                }
            )

    # 2. 取得上限到達
    limit_reached: List[Dict[str, Any]] = []
    for key in ev:
        entry = ev[key] if isinstance(ev[key], dict) else {}
        lim, v = entry.get("limit"), entry.get("value")
        if lim is None or v is None or _num(lim) is None:
            continue
        if _num(v) is not None:
            if v >= lim:
                limit_reached.append({"key": key, "observed": v, "limit": lim, "reason": "value reached limit"})
        elif key == "l.pr_authors_window" and isinstance(v, list):
            total = sum((_num(a.get("count")) or 0) if isinstance(a, dict) else 0 for a in v)
            if total >= lim:
                limit_reached.append(
                    {"key": key, "observed": normalize_number(total), "limit": lim, "reason": "summed PR author counts reached limit"}
                )
        elif isinstance(v, list):
            if len(v) >= lim:
                limit_reached.append({"key": key, "observed": len(v), "limit": lim, "reason": "array length reached limit"})
        elif key == "f.deploy_runs" and isinstance(v, dict):
            for wf, counts in v.items():
                total = sum((_num(c) or 0) for c in counts.values()) if isinstance(counts, dict) else 0
                if total >= lim:
                    limit_reached.append(
                        {
                            "key": key,
                            "workflow": wf,
                            "observed": normalize_number(total),
                            "limit": lim,
                            "reason": "workflow run count reached limit",
                        }
                    )
        elif key in ("l.pr_review_stats_window", "l.ai_pr_stats_window") and isinstance(v, dict):
            count = _num(v.get("count")) or 0
            if count >= lim:
                limit_reached.append({"key": key, "observed": v.get("count"), "limit": lim, "reason": "PR count reached limit"})
    limit_reached.sort(key=lambda x: x["key"])

    # 3. 矛盾件数・整合性異常
    anomalies: List[Dict[str, Any]] = []

    def less_than(small_key: str, large_key: str, detail_extra: str = "") -> None:
        a, b = _num(_value(ev, small_key)), _num(_value(ev, large_key))
        if a is not None and b is not None and a < b:
            anomalies.append(
                {
                    "type": "count_mismatch",
                    "keys": [small_key, large_key],
                    "detail": f"{small_key} ({a}) < {large_key} ({b}){detail_extra}",
                }
            )

    less_than("c.adr_count", "p.adr_recent_count_window", ": 削除・移動された ADR 履歴を含む可能性")
    less_than("d.commit_count_total", "d.commits_window")
    co, total = _num(_value(ev, "k.coauthored_count")), _num(_value(ev, "d.commit_count_total"))
    if co is not None and total is not None and co > total:
        anomalies.append(
            {
                "type": "count_mismatch",
                "keys": ["k.coauthored_count", "d.commit_count_total"],
                "detail": f"k.coauthored_count ({co}) > d.commit_count_total ({total})",
            }
        )
    review, ai = _value(ev, "l.pr_review_stats_window"), _value(ev, "l.ai_pr_stats_window")
    if isinstance(review, dict) and isinstance(ai, dict) and review.get("count") != ai.get("count"):
        anomalies.append(
            {
                "type": "count_mismatch",
                "keys": ["l.pr_review_stats_window", "l.ai_pr_stats_window"],
                "detail": (
                    f"PR count differs between l.pr_review_stats_window ({review.get('count')}) "
                    f"and l.ai_pr_stats_window ({ai.get('count')})"
                ),
            }
        )
    if isinstance(ai, dict):
        approved = _num(ai.get("human_approved_after_ai_review")) or 0
        reviewed = _num(ai.get("ai_reviewed")) or 0
        if approved > reviewed:
            anomalies.append(
                {
                    "type": "count_mismatch",
                    "keys": ["l.ai_pr_stats_window"],
                    "detail": f"human_approved_after_ai_review ({approved}) > ai_reviewed ({reviewed})",
                }
            )

    return {"uncollected_keys": uncollected, "limit_reached": limit_reached, "anomalies": anomalies}


def load_json_file(path: str, what: str) -> Any:
    """UTF-8 の JSON ファイルを読む。BOM 付き（Windows のエディタで保存したもの）も受け付ける。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except FileNotFoundError:
        raise InputError(f"{what}が見つかりません: {path}") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise InputError(f"{what}が正しい JSON ではありません: {path}") from None


def main(argv: Optional[List[str]] = None) -> int:
    """引数を解釈して集計・検査を行い、結果の JSON を標準出力に出す。"""
    # Windows のコンソール（cp932 等）でも日本語を壊さず出せるように、出力は UTF-8 に固定する
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser =argparse.ArgumentParser(description="AI-SDLC 成熟度アセスメントのスコア集計・検算と証拠 JSON の検査")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scores", help="16 項目のスコアの JSON ファイル")
    group.add_argument("--scores-json", help="16 項目のスコアの JSON 文字列")
    parser.add_argument("--evidence", help="証拠収集スクリプト（collect_evidence.py）が出力した証拠 JSON ファイル")
    args = parser.parse_args(argv)

    if not (args.scores or args.scores_json or args.evidence):
        print("エラー: --scores / --scores-json / --evidence のいずれかを指定してください", file=sys.stderr)
        return 1
    try:
        scores_result = None
        if args.scores is not None:
            scores_result = summarize_scores(load_json_file(args.scores, "スコアファイル"))
        elif args.scores_json is not None:
            try:
                raw = json.loads(args.scores_json)
            except json.JSONDecodeError:
                raise InputError("スコアの入力が正しい JSON ではありません") from None
            scores_result = summarize_scores(raw)
        evidence_result = None
        if args.evidence is not None:
            evidence_result = check_evidence(load_json_file(args.evidence, "証拠 JSON ファイル"))
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1

    json.dump({"scores": scores_result, "evidence_checks": evidence_result}, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

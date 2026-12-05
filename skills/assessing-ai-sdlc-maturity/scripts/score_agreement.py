#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 成熟度アセスメントの再採点一致度（再現性）測定スクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 score_agreement.py <scores-1.json> <scores-2.json> [<scores-3.json> ...] [--reference <gold.json>]
#
#   同じ証拠 JSON を、互いの結果を見ない独立のコンテキストで採点した 16 項目のスコアを 2 つ以上渡す。
#   各ファイルは verify_assessment.py の --scores と同じ形式（{"A":3,...,"P":3} または 16 要素の配列）。
#   {"model": "<採点したモデルの版>", "scores": {...}} の形でもよい（model は結果にそのまま載る）。
#   --reference : 正解スコア（人が付けた基準値）。渡すと、各採点と正解の一致度も出す。
#
# 出力（JSON）:
#   items          : 項目ごとの採点値・最小〜最大の幅（spread）・完全一致したペアの割合
#   pairs          : 採点のペアごとの完全一致率・±1 以内の一致率・二次重み付き Cohen's κ
#   summary        : 全体の完全一致率・±1 一致率・κ の最小値と中央値・幅が 1 以上の項目
#   vs_reference   : --reference を渡したときの、各採点と正解の一致度
#
# N/A と保留（null）の扱い: どちらか一方でも N/A・null の項目は κ と一致率の計算から除き、
#   N/A の付け方が食い違った項目は na_mismatch として別に数える。
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ）
# =============================================================================
"""同じ証拠 JSON に対する独立の再採点どうしの一致率と重み付き κ を求める。"""

import argparse
import itertools
import json
import os
import statistics
import sys
from typing import Any, Dict, List, Optional, Tuple

KEYS16 = list("ABCDEFGHIJKLMNOP")
LEVELS = list(range(-1, 6))  # 順序尺度 -1〜5（7 段階）


class InputError(Exception):
    """入力の誤り。メッセージを標準エラーに出して終了コード 1 で終える。"""


def parse_scores(raw: Any, where: str) -> Tuple[Dict[str, Any], Optional[str]]:
    """スコアの JSON を {項目: -1〜5 の整数 | "N/A" | None} と採点したモデル名に正規化する。"""
    model = None
    if isinstance(raw, dict) and "scores" in raw:
        model = raw.get("model")
        raw = raw["scores"]
    if isinstance(raw, list):
        if len(raw) != 16:
            raise InputError(f"{where}: スコア配列は 16 要素である必要があります")
        raw = dict(zip(KEYS16, raw))
    if not isinstance(raw, dict):
        raise InputError(f"{where}: スコアはオブジェクトまたは 16 要素の配列である必要があります")
    out: Dict[str, Any] = {}
    for k in KEYS16:
        if k not in raw:
            raise InputError(f"{where}: 項目 {k} がありません（保留は null で書いてください）")
        v = raw[k]
        if v is None or v == "N/A":
            out[k] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() and -1 <= v <= 5:
            out[k] = int(v)
        else:
            raise InputError(f'{where}: 項目 {k} の値が不正です（-1〜5 の整数・"N/A"・null）: {v!r}')
    return out, model


def weighted_kappa(a: List[int], b: List[int]) -> Optional[float]:
    """二次重み付き Cohen's κ。期待不一致が 0（両者が全項目で同じ 1 値だけを使った）なら None。"""
    n = len(a)
    if n == 0:
        return None
    k = len(LEVELS)
    idx = {lv: i for i, lv in enumerate(LEVELS)}
    observed = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        observed[idx[x]][idx[y]] += 1
    row = [sum(r) for r in observed]
    col = [sum(observed[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / ((k - 1) ** 2)
            num += w * observed[i][j]
            den += w * row[i] * col[j] / n
    if den == 0:
        return None
    return round(1 - num / den, 4)


def compare(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """2 つの採点の一致度。"""
    both = [k for k in KEYS16 if isinstance(a[k], int) and isinstance(b[k], int)]
    na_mismatch = [k for k in KEYS16 if (a[k] == "N/A") != (b[k] == "N/A")]
    xs, ys = [a[k] for k in both], [b[k] for k in both]
    n = len(both)
    exact = sum(1 for x, y in zip(xs, ys) if x == y)
    within1 = sum(1 for x, y in zip(xs, ys) if abs(x - y) <= 1)
    return {
        "compared_items": n,
        "exact_agreement": round(exact / n, 4) if n else None,
        "within_one_agreement": round(within1 / n, 4) if n else None,
        "weighted_kappa": weighted_kappa(xs, ys),
        "differing_items": [k for k, x, y in zip(both, xs, ys) if x != y],
        "na_mismatch": na_mismatch,
    }


def load(path: str) -> Any:
    """UTF-8（BOM 付き可）の JSON ファイルを読む。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        raise InputError(f"ファイルが見つかりません: {path}") from None
    except json.JSONDecodeError:
        raise InputError(f"正しい JSON ではありません: {path}") from None


def analyze(runs: List[Tuple[str, Dict[str, Any], Optional[str]]], reference: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """複数の採点から項目別・ペア別・全体の一致度をまとめる。"""
    items = []
    for k in KEYS16:
        values = [r[1][k] for r in runs]
        nums = [v for v in values if isinstance(v, int)]
        pair_total = pair_same = 0
        for x, y in itertools.combinations(values, 2):
            if isinstance(x, int) and isinstance(y, int):
                pair_total += 1
                pair_same += x == y
        items.append(
            {
                "item": k,
                "values": values,
                "min": min(nums) if nums else None,
                "max": max(nums) if nums else None,
                "spread": (max(nums) - min(nums)) if nums else None,
                "pairwise_exact_agreement": round(pair_same / pair_total, 4) if pair_total else None,
                "na_inconsistent": len({v == "N/A" for v in values}) > 1,
            }
        )

    pairs = []
    for (na, a, _), (nb, b, _) in itertools.combinations(runs, 2):
        pairs.append({"a": na, "b": nb, **compare(a, b)})

    kappas = [p["weighted_kappa"] for p in pairs if p["weighted_kappa"] is not None]
    exacts = [p["exact_agreement"] for p in pairs if p["exact_agreement"] is not None]
    within = [p["within_one_agreement"] for p in pairs if p["within_one_agreement"] is not None]
    result: Dict[str, Any] = {
        "runs": [{"name": n, "model": m} for n, _, m in runs],
        "items": items,
        "pairs": pairs,
        "summary": {
            "run_count": len(runs),
            "mean_exact_agreement": round(statistics.mean(exacts), 4) if exacts else None,
            "mean_within_one_agreement": round(statistics.mean(within), 4) if within else None,
            "weighted_kappa_min": min(kappas) if kappas else None,
            "weighted_kappa_median": round(statistics.median(kappas), 4) if kappas else None,
            "unstable_items": [i["item"] for i in items if (i["spread"] or 0) >= 1 or i["na_inconsistent"]],
            "max_spread": max((i["spread"] or 0) for i in items),
        },
    }
    if reference is not None:
        result["vs_reference"] = [{"name": n, **compare(s, reference)} for n, s, _ in runs]
    return result


def main(argv: Optional[List[str]] = None) -> int:
    """引数を解釈して一致度を計算し、結果の JSON を標準出力に出す。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="同じ証拠 JSON に対する独立の再採点どうしの一致率と重み付き κ を求める")
    parser.add_argument("scores", nargs="+", help="採点ごとの 16 項目スコアの JSON ファイル（2 つ以上）")
    parser.add_argument("--reference", help="正解スコア（人が付けた基準値）の JSON ファイル")
    args = parser.parse_args(argv)
    try:
        if len(args.scores) < 2:
            raise InputError("採点のファイルを 2 つ以上渡してください")
        runs = []
        for path in args.scores:
            scores, model = parse_scores(load(path), path)
            runs.append((os.path.basename(path), scores, model))
        reference = parse_scores(load(args.reference), args.reference)[0] if args.reference else None
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    json.dump(analyze(runs, reference), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

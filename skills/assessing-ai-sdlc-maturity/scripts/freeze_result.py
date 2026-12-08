#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 成熟度アセスメントの採点結果を、改善アドバイス用に凍結するスクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 freeze_result.py --scores <scores.json> --evidence <evidence.json> [--items <items.json>] --out <assessment-result.json>
#
#   --scores   : A〜P の 16 項目のスコア。-1〜5 の整数・"N/A"・null（保留）。オブジェクトまたは 16 要素の配列
#   --evidence : 証拠収集スクリプト（collect_evidence.py）が出力した証拠 JSON（ハッシュを取って凍結の証明にする）
#   --items    : 項目ごとの補足（任意）。{"G": {"evidence_keys": [...], "na_reason": "...",
#                "pending_reason": "...", "external": "申告あり|申告なし|未回答|問いかけ未実施",
#                "operational_evidence": [...], "qualitative": {...}}}
#                （形式と検査は verify_assessment.py --items。凍結には evidence_keys・理由・external だけを写す）
#   --out      : 書き出す assessment-result.json のパス
#
# 出力には、項目ごとのスコアと、criteria.md から機械的に取り出した「参照する証拠キー」と
# 「次のレベルの基準文（原文のまま）」、それらの証拠キーの現在の値（evidence_values）を入れる。
# 所見やレポートの文章は入れない
# （改善アドバイス側に採点の物語を持ち込まないため）。
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ）
# =============================================================================
"""採点結果を、証拠 JSON のハッシュと criteria.md の基準文とともに凍結する。"""

import argparse
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_assessment import (  # noqa: E402
    KEYS16,
    InputError,
    check_evidence,
    summarize_scores,
    validate_items_format,
)

SCHEMA = "ai-sdlc-assessment-result/1"
CRITERIA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "criteria.md")


def parse_criteria(path: str) -> Dict[str, Any]:
    """criteria.md から版・項目名・参照する証拠キー・レベルごとの基準文を取り出す。"""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    m = re.match(r"^# 判定基準シート (\d+\.\d+\.\d+)$", lines[0]) if lines else None
    if not m:
        raise InputError(f"criteria.md の 1 行目から版を読めません: {path}")
    items: Dict[str, Dict[str, Any]] = {}
    current: Optional[str] = None
    for line in lines:
        h = re.match(r"^### ([A-P])\. (.+)$", line)
        if h:
            current = h.group(1)
            items[current] = {"name": h.group(2), "reference_keys": [], "levels": {}}
            continue
        if line.startswith("## "):
            current = None
            continue
        if current is None:
            continue
        if line.startswith("参照する証拠キー"):
            items[current]["reference_keys"] = re.findall(r"`([a-p]\.[a-z0-9_]+)`", line)
            continue
        lv = re.match(r"^- ([−-]?\d) (.+)$", line)
        if lv:
            items[current]["levels"][int(lv.group(1).replace("−", "-"))] = lv.group(2)
    missing = [k for k in KEYS16 if k not in items]
    if missing:
        raise InputError(f"criteria.md に項目がありません: {', '.join(missing)}")
    return {"version": m.group(1), "items": items}


def major_minor(version: Any) -> Optional[str]:
    """'0.3.4' → '0.3'。読めなければ None。"""
    m = re.match(r"^v?(\d+)\.(\d+)", str(version or ""))
    return f"{m.group(1)}.{m.group(2)}" if m else None


def load_json(path: str, what: str) -> Any:
    """UTF-8（BOM 付き可）の JSON ファイルを読む。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        raise InputError(f"{what}が見つかりません: {path}") from None
    except json.JSONDecodeError:
        raise InputError(f"{what}が正しい JSON ではありません: {path}") from None


def normalize(raw: Any) -> Dict[str, Any]:
    """スコアを {項目: 整数 | "N/A" | None} にする。"""
    if isinstance(raw, list):
        if len(raw) != 16:
            raise InputError("スコア配列は 16 要素である必要があります")
        raw = dict(zip(KEYS16, raw))
    if not isinstance(raw, dict):
        raise InputError("スコアはオブジェクトまたは 16 要素の配列である必要があります")
    out: Dict[str, Any] = {}
    for k in KEYS16:
        if k not in raw:
            raise InputError(f"項目 {k} がありません（保留は null で書いてください）")
        v = raw[k]
        if v is None or v == "N/A":
            out[k] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() and -1 <= v <= 5:
            out[k] = int(v)
        else:
            raise InputError(f'項目 {k} の値が不正です（-1〜5 の整数・"N/A"・null）: {v!r}')
    return out


def freeze(scores_raw: Any, evidence_path: str, items_extra: Dict[str, Any], criteria: Dict[str, Any]) -> Dict[str, Any]:
    """凍結した採点結果の辞書を作る。"""
    with open(evidence_path, "rb") as f:
        evidence_bytes = f.read()
    try:
        evidence = json.loads(evidence_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InputError(f"証拠 JSON ファイルが正しい JSON ではありません: {evidence_path}") from None
    checks = check_evidence(evidence)
    # 検算（verify_assessment.py --items）と同じ書式検査を通す。通らない補足は凍結しない
    items_extra = validate_items_format(items_extra, evidence.get("evidence") or {})
    header = evidence.get("header") or {}

    if major_minor(header.get("criteria_version")) != major_minor(criteria["version"]):
        raise InputError(
            f"証拠 JSON の criteria_version（{header.get('criteria_version')}）と criteria.md（{criteria['version']}）の"
            " major・minor が違います。次のレベルの基準文と証拠キーが食い違うので、同じ版の criteria.md で凍結してください"
        )

    scores = normalize(scores_raw)
    # 保留の項目は集計から外し、N/A とは別の一覧（pending_items）に持つ（verify_assessment.py と同じ集計）
    summary = summarize_scores(scores)

    ev_keys = sorted((evidence.get("evidence") or {}).keys())
    items: Dict[str, Any] = {}
    for k in KEYS16:
        c = criteria["items"][k]
        extra = items_extra.get(k, {})
        s = scores[k]
        status = "pending" if s is None else ("na" if s == "N/A" else "scored")
        next_level = None
        if status == "scored" and s < 5:
            next_level = {"level": s + 1, "criterion": c["levels"].get(s + 1)}
        unknown_keys = [x for x in extra.get("evidence_keys") or [] if x not in ev_keys]
        if unknown_keys:
            raise InputError(f"項目 {k} の evidence_keys に、証拠 JSON に無いキーがあります: {', '.join(unknown_keys)}")
        # 改善アドバイスが成功の判定の閾値を現在の値から決められるよう、参照する証拠キーと
        # 根拠にしたキーの値だけを写す（収集器の値そのもの。解釈・所見は入れない）
        ev = evidence.get("evidence") or {}
        evidence_values = {
            x: (ev.get(x) or {}).get("value")
            for x in list(dict.fromkeys(c["reference_keys"] + (extra.get("evidence_keys") or [])))
            if x in ev
        }
        items[k] = {
            "name": c["name"],
            "score": s,
            "status": status,
            "reference_keys": c["reference_keys"],
            "current_criterion": c["levels"].get(s) if status == "scored" else None,
            "next_level": next_level,
            "evidence_keys": extra.get("evidence_keys") or [],
            "evidence_values": evidence_values,
            "na_reason": extra.get("na_reason"),
            "pending_reason": extra.get("pending_reason"),
            "external": extra.get("external"),
        }
    return {
        "schema": SCHEMA,
        "basis": {
            "evidence_file": os.path.basename(evidence_path),
            "evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
            "repository": header.get("repository"),
            "head_sha": header.get("head_sha"),
            "assessed_at": header.get("assessed_at"),
            "window": header.get("window"),
            "criteria_version": header.get("criteria_version"),
            "skill_version": header.get("skill_version"),
            "scoring_model": header.get("scoring_model"),
            "single_author": header.get("single_author"),
        },
        "criteria_sheet_version": criteria["version"],
        "items": items,
        "summary": summary,
        "evidence_keys": ev_keys,
        "uncollected_keys": [u["key"] for u in checks["uncollected_keys"]],
    }


def main(argv: Optional[List[str]] = None) -> int:
    """引数を解釈して凍結ファイルを書き出し、そのハッシュを標準出力に出す。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="採点結果を改善アドバイス用に凍結する")
    parser.add_argument("--scores", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--items")
    parser.add_argument("--out", required=True)
    parser.add_argument("--criteria", default=CRITERIA_PATH, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        criteria = parse_criteria(args.criteria)
        if not os.path.isfile(args.evidence):
            raise InputError(f"証拠 JSON ファイルが見つかりません: {args.evidence}")
        items_extra = load_json(args.items, "項目の補足ファイル") if args.items else None
        result = freeze(load_json(args.scores, "スコアファイル"), args.evidence, items_extra, criteria)
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    data = (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with open(args.out, "wb") as f:
        f.write(data)
    print(json.dumps({"out": args.out, "result_sha256": hashlib.sha256(data).hexdigest()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 成熟度アセスメントのスコア集計・検算・証拠 JSON 検査スクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 verify_assessment.py [--scores <scores.json> | --scores-json '<json>'] [--items <items.json>] [--evidence <evidence.json>]
#   （Windows では `py -3 verify_assessment.py ...` または `python verify_assessment.py ...`）
#
#   --scores / --scores-json : A〜P の 16 項目のスコア（-1〜5 の整数・"N/A"（適用不能）・null（保留））
#     オブジェクト形式 {"A":3,"B":2,...,"P":3} または 16 要素の配列形式 [3,2,3,...,3] を受け付ける。
#   --items : 項目ごとの補足（freeze_result.py の --items と同じファイル）。スコアを渡したときだけ使える。
#     運用証拠の参照・質的条件の 3 要素・外部運用の確認状態を検査し、欠けや不整合を item_checks.warnings に出す。
#     省略しても検査はする（補足が無いものとして、レベル 3 以上の項目などを警告する）。
#   --evidence : 証拠収集スクリプト（collect_evidence.py）が出力した証拠 JSON ファイル。
#     未取得キー（value == null）、取得上限到達（value >= limit）、件数の矛盾を検出する。
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ。jq・awk は不要）
#
# 集計は順序尺度（-1〜5）として扱い、中央値と最小値だけを出す。平均は順序尺度では意味を持たないため出さない。
# N/A（適用不能）と保留（未確認。null）はどちらも集計から外すが、別の一覧に分ける。保留があるときの最小値は
# 確定した項目だけの最小値で、保留の項目が確定すると下がりうる（overall.provisional が true）。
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

# 保留は None（JSON の null）
Score = Union[int, str, None]

# 質的条件の手動確認が要る項目と、その下限のレベル（criteria.md「手動確認が必要な質的条件の証拠形式」）
QUALITATIVE_THRESHOLDS = {"M": 3, "L": 4, "O": 3}
QUALITATIVE_ELEMENTS = [("source", "出どころ"), ("period", "対象期間"), ("judgement", "判定")]
# 外部運用を尋ねる項目（SKILL.md 手順 3「外部運用の確認」）と、その確認状態
EXTERNAL_ITEMS = list("GHMNOP")
EXTERNAL_STATUSES = ["申告あり", "申告なし", "未回答", "問いかけ未実施"]
# 運用証拠の種類。gh_run_list と pr_status は conclusion ごとの件数（conclusions）を持つ
OPERATIONAL_TYPES = ["gh_run_list", "pr_status", "evidence_key"]


class InputError(Exception):
    """入力の誤り。メッセージを標準エラーに出して終了コード 1 で終える。"""


def is_valid_score(v: Any) -> bool:
    """-1〜5 の整数、"N/A"（適用不能）、None（保留）なら True。"""
    if v is None or v == "N/A":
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
        raise InputError(f"不足している項目があります（保留は null で書いてください）: {', '.join(missing)}")
    invalid = [k for k in KEYS16 if not is_valid_score(items[k])]
    if invalid:
        raise InputError(f'不正なスコア値があります（-1〜5 の整数・"N/A"・null（保留））: {", ".join(invalid)}')
    return {k: normalize_number(items[k]) for k in KEYS16}


def summarize_scores(raw: Any) -> Dict[str, Any]:
    """16 項目のスコアから全体・軸別の中央値と最小値（階層準拠）を求める。

    N/A（適用不能）と保留（None）は集計から外し、na_items と pending_items に分けて返す。
    確定した項目が 1 件も無い集計（全体・軸）は、保留を含めば None（未確定）、N/A だけなら "N/A" にする。
    """
    items = normalize_scores(raw)
    na_items = [k for k in KEYS16 if items[k] == "N/A"]
    pending_items = [k for k in KEYS16 if items[k] is None]
    if len(na_items) == len(KEYS16):
        raise InputError("N/A 以外の項目が 0 件です")
    valid_keys = [k for k in KEYS16 if k not in na_items and k not in pending_items]
    vals = [items[k] for k in valid_keys]

    min_val = min(vals) if vals else None
    axes = []
    for name, axis_keys in AXES:
        av = [items[k] for k in axis_keys if k in valid_keys]
        axis_pending = [k for k in axis_keys if k in pending_items]
        empty: Any = None if axis_pending else "N/A"
        axes.append(
            {
                "name": name,
                "items": axis_keys,
                "na_items": [k for k in axis_keys if k in na_items],
                "pending_items": axis_pending,
                "min": min(av) if av else empty,
                "median": median(av) if av else empty,
                "provisional": bool(axis_pending),
            }
        )
    return {
        "valid": True,
        "items": items,
        "na_items": na_items,
        "pending_items": pending_items,
        "overall": {
            "count": len(vals),
            "pending_count": len(pending_items),
            "median": median(vals) if vals else None,
            "min": min_val,
            "min_items": [k for k in valid_keys if items[k] == min_val],
            # 保留が確定すると最小値は下がりうるので、確定値として扱わない
            "provisional": bool(pending_items),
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


def _text(v: Any) -> bool:
    """空でない文字列なら True。"""
    return isinstance(v, str) and v.strip() != ""


# 集計期間（窓）の中の運用実績を表す証拠キー。名前に `_window` を含むキー（`n.retro_prs_window_count` のように
# 末尾でないものもある）と、窓の中だけを数える `created:>=` 検索や Actions の実行結果のキー（references/evidence-keys.md「窓」）。
# ラベルの延べ数のような、窓で区切らない件数は数えない。
WINDOWED_KEYS = {"f.deploy_runs", "g.incident_labeled_issues_count", "m.user_research_issues_count"}
# PR 件数（count）だけでは実績にならず、内訳の件数が要るキー（PR があっても AI の関与やレビューが 0 なら実績ではない）
ACTIVITY_FIELDS = {
    "l.ai_pr_stats_window": ["ai_authored", "ai_reviewed", "human_approved_after_ai_review"],
    "l.pr_review_stats_window": ["with_review"],
}
# success が 1 件以上要る項目（デプロイは失敗ばかりでも「存在のみ」。evidence-keys.md の f.deploy_runs）
SUCCESS_REQUIRED_ITEMS = {"F"}


def _is_operational_key(key: str) -> bool:
    """集計期間内の運用実績を表す証拠キーなら True。存在を示すだけのキーや、窓で区切らない件数は False。"""
    return "_window" in key or key in WINDOWED_KEYS


def _run_counts(conclusions: Dict[str, Any]) -> Dict[str, float]:
    """conclusion ごとの件数から success と failure を取り出す。"""
    return {c: (_num(conclusions.get(c)) or 0) for c in ("success", "failure")}


def _ran_enough(counts: Dict[str, float], item: str) -> bool:
    """実行実績があるか。success が要る項目は success、それ以外は success と failure の合計で見る。"""
    if item in SUCCESS_REQUIRED_ITEMS:
        return counts["success"] > 0
    return counts["success"] + counts["failure"] > 0


def _key_activity(ev: Dict[str, Any], key: str, item: str) -> Optional[str]:
    """運用実績キーの値に実績があるか調べ、無ければ理由を返す（あれば None）。"""
    v = _value(ev, key)
    if v is None:
        return f"証拠キー {key} は未取得（null）です"
    if key == "f.deploy_runs":
        if not isinstance(v, dict):
            return f"証拠キー {key} の値がワークフロー別の件数ではありません"
        total = {"success": 0.0, "failure": 0.0}
        for counts in v.values():
            if isinstance(counts, dict):
                for c, n in _run_counts(counts).items():
                    total[c] += n
        if not _ran_enough(total, item):
            need = "success" if item in SUCCESS_REQUIRED_ITEMS else "success・failure"
            return f"証拠キー {key} の {need} が 0 件です（skipped・action_required・failure だけは未運用）"
        return None
    if isinstance(v, dict):
        if (_num(v.get("count")) or 0) <= 0:
            return f"証拠キー {key} の count が 0 件です"
        fields = ACTIVITY_FIELDS.get(key)
        if fields and sum((_num(v.get(f)) or 0) for f in fields) <= 0:
            return f"証拠キー {key} の {'・'.join(fields)} が 0 件です（PR の件数だけでは実績にならない）"
        return None
    if isinstance(v, list):
        return None if v else f"証拠キー {key} が空です"
    n = _num(v)
    if n is None or n <= 0:
        return f"証拠キー {key} の値が 0 です"
    return None


def _validate_operational_entry(entry: Any, where: str) -> None:
    """運用証拠 1 件の書式を検査する。誤りは InputError。"""
    if not isinstance(entry, dict) or entry.get("type") not in OPERATIONAL_TYPES:
        raise InputError(f"{where}: type は {' / '.join(OPERATIONAL_TYPES)} のいずれかにしてください")
    if not _text(entry.get("ref")):
        raise InputError(f"{where}: ref（ワークフロー名・検索条件・証拠キー）を書いてください")
    conclusions = entry.get("conclusions")
    if conclusions is not None:
        if not isinstance(conclusions, dict):
            raise InputError(f"{where}: conclusions は conclusion ごとの件数のオブジェクトにしてください")
        if any(_num(c) is None or c < 0 for c in conclusions.values()):
            raise InputError(f"{where}: conclusions の値は 0 以上の件数（数値）にしてください")


def _check_operational_entry(entry: Dict[str, Any], item: str, ev: Optional[Dict[str, Any]]) -> Optional[str]:
    """書式検査済みの運用証拠 1 件を調べ、運用実績として足りなければ理由を返す（足りれば None）。"""
    ref = entry["ref"]
    conclusions = entry.get("conclusions")
    if entry["type"] == "evidence_key":
        if not ref.startswith(f"{item.lower()}."):
            return f"証拠キー {ref} は項目 {item} の証拠キーではありません（ほかの項目の実績では上げない）"
        if not _is_operational_key(ref):
            return f"証拠キー {ref} は存在を示すだけで、集計期間内の運用実績ではありません"
        if ev is not None:
            if ref not in ev:
                return f"証拠キー {ref} が証拠 JSON にありません"
            return _key_activity(ev, ref, item)
        return None
    if not conclusions:
        return f"{ref} の conclusion ごとの件数（conclusions）がありません"
    if not _ran_enough(_run_counts(conclusions), item):
        need = "success" if item in SUCCESS_REQUIRED_ITEMS else "success・failure"
        return f"{ref} は {need} が 0 件です（{', '.join(sorted(conclusions))} のみは未運用）"
    return None


def _optional(extra: Dict[str, Any], field: str, typ: type, what: str, k: str) -> Any:
    """補足の欄を取り出す。無ければ None、型が違えば InputError（空の値を黙って空欄扱いにしない）。"""
    v = extra.get(field)
    if v is not None and not isinstance(v, typ):
        raise InputError(f"項目 {k} の {field} は{what}である必要があります")
    return v


def validate_items_format(items_raw: Any, ev: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """項目ごとの補足の書式を検査し、{項目: 補足} を返す。書式の誤りは InputError。

    freeze_result.py も同じ検査を通すので、検算で通らない補足は凍結もできない。
    """
    if items_raw is None:
        return {}
    if not isinstance(items_raw, dict):
        raise InputError('項目の補足は {"A": {...}, ...} のオブジェクトである必要があります')
    unknown = [k for k in items_raw if k not in KEYS16]
    if unknown:
        raise InputError(f"項目の補足に A〜P 以外の項目があります: {', '.join(sorted(unknown))}")
    out: Dict[str, Dict[str, Any]] = {}
    for k, extra in items_raw.items():
        if not isinstance(extra, dict):
            raise InputError(f"項目 {k} の補足はオブジェクトである必要があります")
        keys = _optional(extra, "evidence_keys", list, "証拠キーの配列", k)
        if keys is not None and not all(isinstance(x, str) for x in keys):
            raise InputError(f"項目 {k} の evidence_keys は証拠キー（文字列）の配列である必要があります")
        if keys and ev is not None:
            unknown_keys = [x for x in keys if x not in ev]
            if unknown_keys:
                raise InputError(f"項目 {k} の evidence_keys に、証拠 JSON に無いキーがあります: {', '.join(unknown_keys)}")
        external = extra.get("external")
        if external is not None and external not in EXTERNAL_STATUSES:
            raise InputError(
                f"項目 {k} の external は {' / '.join(EXTERNAL_STATUSES)} のいずれかにしてください: {external!r}"
            )
        for field in ("na_reason", "pending_reason"):
            _optional(extra, field, str, "文字列", k)
        ops = _optional(extra, "operational_evidence", list, "配列", k)
        for i, entry in enumerate(ops or []):
            _validate_operational_entry(entry, f"項目 {k} の operational_evidence[{i}]")
        q = _optional(extra, "qualitative", dict, "オブジェクト", k)
        if q is not None and q.get("retired") is not None and not isinstance(q.get("retired"), bool):
            raise InputError(f"項目 {k} の qualitative.retired は true / false にしてください")
        out[k] = extra
    return out


def check_items(scores: Dict[str, Score], items_raw: Any, ev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """項目ごとの補足（items.json）を、スコアに照らして検査する。欠けや不整合は警告として返す。

    - レベル 3 以上：運用証拠（operational_evidence）の参照があり、うち 1 件以上が集計期間内の実績を示すこと
    - M≥3・L≥4・O≥3：質的条件（qualitative）の出どころ・対象期間・判定の 3 要素がそろうこと
    - レベル 3 以上：根拠が廃止済みのゲート・指標（qualitative.retired）でないこと
    - G・H・M・N・O・P のうち N/A でなく 0 以下または保留：外部運用の確認状態（external）があること
      （「未回答」「問いかけ未実施」は確認状態として受け付け、警告にしない）
    - 保留・N/A：理由（pending_reason・na_reason）があること
    書式の誤り（未知の項目・未知の確認状態・欄の型・運用証拠の type や ref の欠け）は InputError にする。
    """
    items_file_given = items_raw is not None
    items = validate_items_format(items_raw, ev)

    warnings: List[Dict[str, Any]] = []

    def warn(code: str, item: str, message: str, **extra: Any) -> None:
        warnings.append({"code": code, "item": item, "message": message, **extra})

    for k in KEYS16:
        extra = items.get(k, {})
        s = scores[k]

        external = extra.get("external")
        if k in EXTERNAL_ITEMS and s != "N/A" and (s is None or s <= 0) and external is None:
            state = "保留" if s is None else f"スコア {s}"
            warn(
                "external-status-missing",
                k,
                f"{k} は{state}で外部運用の確認対象です。external に {' / '.join(EXTERNAL_STATUSES)} のいずれかを書いてください",
            )

        if s is None:
            if not _text(extra.get("pending_reason")):
                warn("pending-reason-missing", k, f"{k} は保留です。pending_reason に保留の理由を書いてください")
            continue
        if s == "N/A":
            if not _text(extra.get("na_reason")):
                warn("na-reason-missing", k, f"{k} は N/A です。na_reason に適用不能の理由を書いてください")
            continue

        ops = extra.get("operational_evidence")
        ops = [] if ops is None else ops
        reasons = [_check_operational_entry(e, k, ev) for e in ops]
        if s >= 3:
            sufficient = [e for e, r in zip(ops, reasons) if r is None]
            if not ops:
                warn(
                    "operational-evidence-missing",
                    k,
                    f"{k} はレベル {s} ですが、運用証拠（operational_evidence）の参照がありません。存在だけならレベル 2 止まりです",
                )
            elif not sufficient:
                warn(
                    "operational-evidence-insufficient",
                    k,
                    f"{k} はレベル {s} ですが、集計期間内の運用実績を示す運用証拠がありません",
                    reasons=[r for r in reasons if r is not None],
                )
            elif all(e["type"] == "pr_status" for e in sufficient):
                warn(
                    "operational-evidence-substitute",
                    k,
                    f"{k} の運用証拠はマージ済み PR のステータス件数（代替証拠）だけです。評価の限界に代替証拠である旨を書いてください",
                )

        q = extra.get("qualitative")
        q = {} if q is None else q
        threshold = QUALITATIVE_THRESHOLDS.get(k)
        if threshold is not None and s >= threshold:
            missing = [label for field, label in QUALITATIVE_ELEMENTS if not _text(q.get(field))]
            if missing:
                warn(
                    "qualitative-elements-missing",
                    k,
                    f"{k} はレベル {s}（{threshold} 以上）なので手動確認の 3 要素が要ります。欠けている要素: {'・'.join(missing)}",
                    missing=missing,
                )
        # 廃止済みゲート・指標の扱い（criteria.md 共通注記）は M・L・O に限らない（例：B の pbi-lint）
        if s >= 3 and q.get("retired") is True:
            warn(
                "qualitative-retired",
                k,
                f"{k} の根拠は廃止済みのゲート・指標です。廃止前の過去実績だけで現在のレベル 3 以上に上げません",
            )

    return {"items_file_given": items_file_given, "warnings": warnings}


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
    parser = argparse.ArgumentParser(description="AI-SDLC 成熟度アセスメントのスコア集計・検算と証拠 JSON の検査")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scores", help="16 項目のスコアの JSON ファイル")
    group.add_argument("--scores-json", help="16 項目のスコアの JSON 文字列")
    parser.add_argument("--items", help="項目ごとの補足（運用証拠・質的条件の 3 要素・外部運用の確認状態）の JSON ファイル")
    parser.add_argument("--evidence", help="証拠収集スクリプト（collect_evidence.py）が出力した証拠 JSON ファイル")
    args = parser.parse_args(argv)

    if not (args.scores or args.scores_json or args.evidence):
        print("エラー: --scores / --scores-json / --evidence のいずれかを指定してください", file=sys.stderr)
        return 1
    if args.items is not None and not (args.scores or args.scores_json):
        print("エラー: --items は --scores または --scores-json と一緒に指定してください", file=sys.stderr)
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
        evidence_doc = None
        evidence_result = None
        if args.evidence is not None:
            evidence_doc = load_json_file(args.evidence, "証拠 JSON ファイル")
            evidence_result = check_evidence(evidence_doc)
        item_result = None
        if scores_result is not None:
            items_raw = load_json_file(args.items, "項目の補足ファイル") if args.items is not None else None
            ev = evidence_doc["evidence"] if evidence_doc is not None else None
            item_result = check_items(scores_result["items"], items_raw, ev)
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1

    json.dump(
        {"scores": scores_result, "item_checks": item_result, "evidence_checks": evidence_result},
        sys.stdout,
        ensure_ascii=False,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

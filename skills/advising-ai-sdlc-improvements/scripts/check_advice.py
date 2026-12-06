#!/usr/bin/env python3
# =============================================================================
# AI-SDLC 改善アドバイスの制約違反を検査し、施策の優先度を計算するスクリプト
# https://github.com/kemsakurai/ai-sdlc-maturity-model-skills
#
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 kemsakurai
#
# 使い方:
#   python3 check_advice.py --result <assessment-result.json> --show-items
#       問診の前に、項目の表（記号・名前・現在の点・次のレベルの基準文・現在の証拠の値）を出す
#   python3 check_advice.py --result <assessment-result.json> --advice <advice.json> --init
#                           [--profile <context-profile.json>] [--previous-advice <前回の advice.json>]
#       ハッシュを埋めた施策が空の advice.json を書き出し（既にあれば止まる）、続けて検査して候補の項目を出す
#   python3 check_advice.py --result <assessment-result.json> --advice <advice.json>
#                           [--profile <context-profile.json>] [--previous-advice <前回の advice.json>]
#
# 検査すること（違反が 1 件でもあれば終了コード 1）:
#   - 助言が、渡された凍結結果・プロファイルに対するものか（ハッシュの一致）
#   - スコア・レベルを書き換える欄が無いか。「レベル N になる」「G が 3 に上がる」のような昇格の断言が無いか
#   - 施策の対象が候補の項目か（採点済み・「上げなくてよい」でない・目指す状態が現在より上・プロファイルなしなら最小値の項目）
#   - 施策が仮説・成功の判定（実在する証拠キーを含む式）・悪化を見張る指標と中止の条件・KVA・決める人・規模を持つか
#   - 施策の並びが、遅延コストの代理値 ÷ 規模の高い順か（依存先を前に置くのは可）。同点の並びは警告で検査する
#   - 前提がプロファイルの回答に対応しているか。申告でない回答に頼る前提が未確認の一覧に載っているか
#   - 前回の助言が渡されたら、前回の施策すべてに結果の記録（followup）があるか
# 標準出力の JSON には、違反・警告に加えて、候補の項目と施策の優先度（ranking）を出す。
# 優先度の計算方法と、その根拠・限界は references/theory.md にある。
#
# 必要なもの: Python 3.8 以上（標準ライブラリのみ）
# =============================================================================
"""改善アドバイス（advice.json）が凍結した採点結果と文脈プロファイルの制約を守っているかを検査する。"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

ADVICE_SCHEMA = "ai-sdlc-advice/1"
RESULT_SCHEMA = "ai-sdlc-assessment-result/1"
PROFILE_SCHEMA = "ai-sdlc-context-profile/1"
FORBIDDEN_FIELDS = {"score", "scores", "level", "new_score", "expected_level", "target_level"}
# 昇格の断言（「レベル 3 になる」「G が 3 に上がる」「will reach level 3」など）
ASSERTION_RE = re.compile(
    r"(レベル\s*[-−]?\d\s*(に|へ)\s*(なる|なり|上が|昇格|到達)|"
    r"(?<![A-Za-z0-9_.])[A-P]\s*(が|は|を)?\s*[-−]?\d\s*(に|へ)\s*(なる|なり|上が|昇格|到達)|"
    r"\b(will|would)\s+(reach|become|be\s+raised\s+to|move\s+to)\s+level\s*\d)",
    re.IGNORECASE,
)
EVIDENCE_KEY_RE = re.compile(r"\b[a-p]\.[a-z0-9_]+\b")
KVAS = {"CV", "UV", "T2M", "A2I"}
SIZE_POINTS = {"S": 1, "M": 2, "L": 3}
SIZE_HOURS = {"S": 4, "M": 16, "L": 40}
KVA_MAP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "kva-map.json")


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


def declared(answers: Dict[str, Any], key: str) -> Any:
    """申告（source: declared）の回答の値を返す。申告でなければ None。"""
    a = answers.get(key) or {}
    return a.get("value") if a.get("source") == "declared" else None


def parse_month_or_date(s: Any) -> Optional[datetime.date]:
    """YYYY-MM-DD か YYYY-MM を日付にする（YYYY-MM はその月の 1 日）。読めなければ None。"""
    if not isinstance(s, str):
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m"):
        try:
            return datetime.datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def text(v: Any) -> bool:
    """空でない文字列か。"""
    return isinstance(v, str) and v.strip() != ""


def priorities(result: Dict[str, Any], profile_mode: bool, answers: Dict[str, Any],
               kva_map: Dict[str, List[str]]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """候補の項目と、項目ごとの遅延コストの代理値（価値 + 観測された問題 + 評価上の制約）を計算する。"""
    items: Dict[str, Any] = result.get("items") or {}
    scored = {k: v["score"] for k, v in items.items() if v.get("status") == "scored" and isinstance(v.get("score"), int)}
    overall_min = min(scored.values()) if scored else None
    deprioritized: Set[str] = set()
    for x in declared(answers, "deprioritized_items") or []:
        deprioritized.add(x.get("item") if isinstance(x, dict) else x)
    observed: Set[str] = set()
    if profile_mode:
        for x in declared(answers, "observed_problems") or []:
            observed.add(x.get("item") if isinstance(x, dict) else x)
    targets = declared(answers, "item_targets") if profile_mode else None
    targets = targets if isinstance(targets, dict) and targets else None
    focus = set(declared(answers, "focus_kva") or []) if profile_mode else set()

    candidates: Dict[str, Dict[str, Any]] = {}
    for item, score in scored.items():
        if item in deprioritized or score >= 5:
            continue
        constraint = 1 if score == overall_min else 0
        if not profile_mode:
            if constraint:
                candidates[item] = {"value": 1, "constraint": 1, "cost_of_delay": 2, "why": "プロファイルなし：全体の最小値の項目"}
            continue
        if targets is not None:
            want = targets.get(item)
            if not isinstance(want, int) or want <= score:
                continue
            value, why = 2, f"目指す状態 {want}（現在 {score}）が申告されている"
        elif focus & set(kva_map.get(item, [])):
            value, why = 2, f"良くしたい KVA（{', '.join(sorted(focus & set(kva_map.get(item, []))))}）に当たる"
        else:
            value, why = 1, "申告の優先とは重ならない"
        if targets is not None and focus & set(kva_map.get(item, [])):
            why += f"。良くしたい KVA（{', '.join(sorted(focus & set(kva_map.get(item, []))))}）にも当たる"
        obs = 1 if item in observed else 0
        if obs:
            why += "。問題が観測されていると申告されている"
        if constraint:
            why += "。全体の最小値の項目"
        candidates[item] = {"value": value, "observed": obs, "constraint": constraint,
                            "cost_of_delay": value + obs + constraint, "why": why}
    for item, c in candidates.items():
        c["current_values"] = (items.get(item) or {}).get("evidence_values") or {}
    meta = {"overall_min": overall_min, "item_targets_used": targets is not None, "focus_kva": sorted(focus),
            "observed_problems_used": sorted(observed)}
    return candidates, meta


def item_table(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """問診で示す項目の表。記号を覚えていなくても目指す状態を答えられるようにする。"""
    items: Dict[str, Any] = result.get("items") or {}
    overall_min = ((result.get("summary") or {}).get("overall") or {}).get("min")
    rows = []
    for k in sorted(items):
        it = items[k]
        rows.append({
            "item": k,
            "name": it.get("name"),
            "score": it.get("score"),
            "status": it.get("status"),
            "overall_min": it.get("status") == "scored" and it.get("score") == overall_min,
            "next_criterion": (it.get("next_level") or {}).get("criterion"),
            "current_values": it.get("evidence_values") or {},
        })
    return rows


def check(result: Dict[str, Any], result_sha: str, advice: Dict[str, Any], profile: Optional[Dict[str, Any]],
          profile_sha: Optional[str], kva_map: Dict[str, List[str]],
          previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """違反・警告の一覧と、候補の項目・施策の優先度を作る。"""
    violations: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def bad(rule: str, detail: str, where: str = "") -> None:
        violations.append({"rule": rule, "where": where, "detail": detail})

    def warn(rule: str, detail: str, where: str = "") -> None:
        warnings.append({"rule": rule, "where": where, "detail": detail})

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
            bad("no-level-assertion", f"昇格の断言があります: {ASSERTION_RE.search(v).group(0)!r}（効く証拠キーと成功の判定までを書く）", path)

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
    profile_mode = mode == "profile" and profile is not None
    if profile_mode:
        for k in ("item_targets", "focus_kva"):
            if (answers.get(k) or {}).get("source") == "inferred":
                warn("priority-input", f"{k} が推測（inferred）のままなので、優先度の計算に使っていません。本人に確かめて declared にしてください")
        bad_kva = set(declared(answers, "focus_kva") or []) - KVAS
        if bad_kva:
            bad("profile", f"focus_kva に CV・UV・T2M・A2I 以外があります: {sorted(bad_kva)}")
    unverified = set(advice.get("unverified_assumptions") or [])
    candidates, meta = priorities(result, profile_mode, answers, kva_map)

    # 4. 施策
    items: Dict[str, Any] = result.get("items") or {}
    ev_keys = set(result.get("evidence_keys") or [])
    actions = advice.get("actions")
    if not isinstance(actions, list):
        bad("actions", "actions は配列にしてください")
        actions = []
    actions = [a for a in actions if isinstance(a, dict) or bad("actions", "施策はオブジェクトにしてください")]
    ids = [a.get("id") for a in actions]
    if len(ids) != len(set(ids)):
        bad("actions", "actions の id が重複しています")
    ranking: List[Dict[str, Any]] = []
    for i, a in enumerate(actions):
        where = f"actions[{i}]"
        targets = a.get("target_items") or []
        if not targets:
            bad("target", "target_items が空です", where)
        target_kvas: Set[str] = set()
        cod = 0
        for t in targets:
            it = items.get(t)
            if it is None:
                bad("target", f"項目 {t!r} は A〜P にありません", where)
                continue
            target_kvas |= set(kva_map.get(t, []))
            if it.get("status") != "scored":
                bad("target", f"項目 {t} は {it.get('status')}（N/A・保留）なので施策の対象にできません", where)
            elif t in candidates:
                cod = max(cod, candidates[t]["cost_of_delay"])
            elif any(t == (x.get("item") if isinstance(x, dict) else x) for x in (declared(answers, "deprioritized_items") or [])):
                bad("respect-profile", f"項目 {t} は本人が「上げなくてよい」と申告しています", where)
            else:
                bad("candidate", f"項目 {t} は候補ではありません（目指す状態が現在以下、最高レベル、またはプロファイルなしで最小値でない）", where)
        # 仮説と成功の判定（EBM の実験のループ）
        if not text(a.get("hypothesis")):
            bad("hypothesis", "hypothesis（何を変えると、どの証拠がどう動くと考えるか）がありません", where)
        if not [k for k in EVIDENCE_KEY_RE.findall(a.get("success_measure") or "") if k in ev_keys]:
            bad("success-measure", "success_measure に、成功の判定（実在する証拠キーを含む式）が要ります", where)
        elif not re.search(r"\d|[<>=!]=?|[≥≤≠]", EVIDENCE_KEY_RE.sub("", a.get("success_measure") or "")):
            warn("success-threshold", "success_measure に閾値（数値か比較の式）がありません。"
                                      "candidates の current_values（現在の値）から閾値を決めてください", where)
        guard = a.get("guardrail") or {}
        if not (isinstance(guard, dict) and text(guard.get("measure")) and text(guard.get("stop_condition"))):
            bad("guardrail", "guardrail に、悪化を見張る指標（measure）と中止の条件（stop_condition）が要ります", where)
        kva = a.get("kva") or []
        if not kva or set(kva) - KVAS:
            bad("kva", "kva は CV・UV・T2M・A2I から 1 つ以上選んでください", where)
        elif target_kvas and not set(kva) & target_kvas:
            bad("kva", f"kva {kva} が対象項目の KVA（{sorted(target_kvas)}、references/kva-map.json）と重なりません", where)
        if a.get("decider") not in ("team", "external"):
            bad("decider", 'decider は "team"（チームで決められる）か "external"（外の判断が要る）にしてください', where)
        elif a["decider"] == "external" and not text(a.get("decider_note")):
            bad("decider", "decider が external なら、decider_note に誰（役割）の判断が要るかを書いてください", where)
        size = a.get("size")
        if size not in SIZE_POINTS:
            bad("size", "size は S（4 時間以内）・M（16 時間以内）・L（40 時間以内）のどれかにしてください", where)
        keys = a.get("evidence_keys") or []
        if not keys:
            bad("evidence-keys", "evidence_keys が空です（施策がどの証拠キーに効くかを書く）", where)
        for k in keys:
            if k not in ev_keys:
                bad("evidence-keys", f"証拠キー {k} は証拠 JSON にありません", where)
        if keys and targets and not any(k in (items.get(t) or {}).get("reference_keys", []) for t in targets for k in keys):
            warn("evidence-keys", "対象項目の「参照する証拠キー」を 1 つも含んでいません", where)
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
        points = SIZE_POINTS.get(size)
        ranking.append({"id": a.get("id"), "cost_of_delay": cod, "size": size,
                        "priority": round(cod / points, 3) if points and cod else None})

    # 5. 並び（優先度の高い順。依存先を前に置くのは可）
    deps = {a.get("id"): set(a.get("depends_on") or []) for a in actions}

    def closure(aid: Any) -> Set[Any]:
        seen: Set[Any] = set()
        stack = list(deps.get(aid, ()))
        while stack:
            d = stack.pop()
            if d not in seen:
                seen.add(d)
                stack.extend(deps.get(d, ()))
        return seen

    # 同点の並べ方：後の施策が依存する数（多いほど先）、次に遅延コストの代理値（高いほど先）
    for r in ranking:
        r["dependents"] = sum(1 for a in actions if r["id"] in closure(a.get("id")))

    for i in range(len(ranking)):
        for j in range(i + 1, len(ranking)):
            pi, pj = ranking[i]["priority"], ranking[j]["priority"]
            if pi is None or pj is None or ranking[i]["id"] in closure(ranking[j]["id"]):
                continue
            if pi < pj:
                bad("order", f"施策 {ranking[i]['id']}（優先度 {pi}）が、より高い施策 {ranking[j]['id']}（{pj}）より前にあります。"
                             "依存関係が理由なら depends_on に書いてください", f"actions[{i}]")
            elif pi == pj and (ranking[i]["dependents"], ranking[i]["cost_of_delay"]) < (ranking[j]["dependents"], ranking[j]["cost_of_delay"]):
                warn("order-tie", f"施策 {ranking[i]['id']} と {ranking[j]['id']} は優先度が同じ {pi} です。同点のときは、"
                                  "後の施策が依存する数、次に遅延コストの代理値が大きい方を先に置きます。"
                                  "別の理由で並べたなら rationale に書いてください", f"actions[{i}]")

    # 6. 割ける時間との照合（警告）
    if profile_mode:
        cap = declared(answers, "capacity_hours_per_week")
        until = parse_month_or_date(declared(answers, "horizon"))
        start = parse_month_or_date((profile or {}).get("answered_at"))
        total = sum(SIZE_HOURS.get(a.get("size"), 0) for a in actions)
        if isinstance(cap, (int, float)) and until and start and until > start:
            budget = cap * (until - start).days / 7
            meta["hours_budget"] = round(budget, 1)
            meta["hours_planned_upper_bound"] = total
            if total > budget:
                warn("capacity", f"施策の規模の上限の合計 {total} 時間が、次回評価までに使える時間の目安 {budget:.0f} 時間を超えています")

    # 7. 前回の施策の結果（EBM の検査と適応）
    followup = advice.get("followup") or []
    if previous is not None:
        recorded = {f.get("action_id"): f for f in followup if isinstance(f, dict)}
        for pa in previous.get("actions") or []:
            pid = pa.get("id") if isinstance(pa, dict) else None
            f = recorded.get(pid)
            where = f"followup[{pid}]"
            if f is None:
                bad("followup", f"前回の施策 {pid!r} の結果の記録がありません", where)
                continue
            if f.get("adopted") not in ("yes", "partial", "no"):
                bad("followup", 'adopted は "yes"・"partial"・"no" のどれかにしてください', where)
            res = f.get("result")
            if res not in ("met", "not_met", "unknown"):
                bad("followup", 'result は "met"・"not_met"・"unknown" のどれかにしてください', where)
            elif res != "unknown" and not [k for k in EVIDENCE_KEY_RE.findall(f.get("evidence") or "") if k in ev_keys]:
                bad("followup", "result を判定したなら、evidence に今回の証拠キーの値を書いてください", where)
            if res == "not_met" and f.get("next") not in ("revise", "stop", "continue"):
                bad("followup", '未達なら next に "revise"（仮説を直す）・"stop"（やめる）・"continue"（続ける）のどれかを書いてください', where)
    elif followup:
        warn("followup", "followup がありますが、--previous-advice が渡されていないので照合していません")

    if not isinstance(advice.get("avoid"), list):
        bad("avoid", "「やらない方がよいこと」の欄 avoid（配列。無ければ空配列）がありません")

    return {"ok": not violations, "violations": violations, "warnings": warnings,
            "candidates": candidates, "ranking": ranking, "meta": meta}


def main(argv: Optional[List[str]] = None) -> int:
    """引数を解釈して検査し、結果の JSON を標準出力に出す。違反があれば 1、入力の誤りは 2。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="改善アドバイスの制約違反を検査し、施策の優先度を計算する")
    parser.add_argument("--result", required=True, help="凍結した assessment-result.json")
    parser.add_argument("--advice", help="検査する advice.json（--init では書き出す先）")
    parser.add_argument("--profile", help="context-profile.json（プロファイルなしのモードでは省略）")
    parser.add_argument("--previous-advice", help="前回の advice.json（前回の施策の結果を記録したか確かめる）")
    parser.add_argument("--show-items", action="store_true", help="問診で示す項目の表を出して終わる")
    parser.add_argument("--init", action="store_true", help="施策が空の advice.json を --advice に書き出してから検査する")
    args = parser.parse_args(argv)
    try:
        kva_doc, _ = load(KVA_MAP_PATH, "references/kva-map.json ")
        result, result_sha = load(args.result, "assessment-result.json ")
        if result.get("schema") != RESULT_SCHEMA:
            raise InputError(f"assessment-result.json の schema が {RESULT_SCHEMA} ではありません")
        if args.show_items:
            json.dump({"overall_min": ((result.get("summary") or {}).get("overall") or {}).get("min"),
                       "items": item_table(result)}, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
            return 0
        if not args.advice:
            raise InputError("--advice を指定してください（--show-items のときだけ省略できます）")
        profile, profile_sha = load(args.profile, "context-profile.json ") if args.profile else (None, None)
        if args.init:
            if os.path.exists(args.advice):
                raise InputError(f"{args.advice} は既にあります。上書きしないので、別のパスを指定するか消してください")
            skeleton = {
                "schema": ADVICE_SCHEMA,
                "basis": {"result_sha256": result_sha,
                          "evidence_sha256": (result.get("basis") or {}).get("evidence_sha256"),
                          "profile_sha256": profile_sha},
                "mode": "profile" if profile is not None else "no-profile",
                "actions": [], "avoid": [], "followup": [], "unverified_assumptions": [], "scoring_questions": [],
            }
            with open(args.advice, "w", encoding="utf-8", newline="\n") as f:
                json.dump(skeleton, f, ensure_ascii=False, indent=2)
                f.write("\n")
        advice, _ = load(args.advice, "advice.json ")
        previous, _ = load(args.previous_advice, "前回の advice.json ") if args.previous_advice else (None, None)
        report = check(result, result_sha, advice, profile, profile_sha, kva_doc.get("items") or {}, previous)
        if args.init:
            report["init"] = {"advice": args.advice}
    except InputError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

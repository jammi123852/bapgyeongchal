"""FINAL-2 배 아파요 종합 결과 계층.

기존 분석(C8 순위, M6.3 원인별 발생 조건 비교, 섭취 시점 역추적, M5 반복 노출)을 바꾸지 않고, 그 결과를
'실제 섭취 하나 × 원인 하나' 단위로 묶어 음식별 결과 카드로 다시 정리한다.

규칙 (점수·가중치·확률 없음)
- 섭취×원인 상태
  · COMPARE_UNAVAILABLE: 잠복기 축이 미확인(먹은 시각 모름 등) — 비교 불가
  · CONFLICT: 잠복기 또는 증상 축이 상충(배제가 아니라 '맞지 않는 근거'로만 표시)
  · SPECIFIC: 잠복기·증상이 맞고(일치/일부 일치), 구체적 발생 조건(보관·재가열·덜 익힘·조리도구·원재료 보관)이 실제 기록과 맞음 (FINAL-3)
  · GENERAL : 잠복기·증상이 맞고, 공식 원인 식품군만 맞음(일반 특징) — SPECIFIC 과 같은 역할로 쓰지 않는다 (FINAL-3)
  · TIME_SYMPTOM_ONLY: 잠복기·증상만 맞고 관련 조건 근거는 없음 → 후보로 올리지 않음
- 식사 상태: EVIDENCE(관련 근거가 확인된 원인 1개) / SIMILAR(관련 근거가 확인된 원인 2개 이상 — 함께 표시, 단독 후보로 강제 안 함) /
  NO_CLEAR(비교했지만 뚜렷한 관련 근거 없음) / INSUFFICIENT(먹은 시각 등 기록이 부족해 비교 불가)
- 식품 관리 우선 확인(보관 기록 문제)과 원인 근거를 따로 둔다. 보관 문제만으로 특정 원인을 정하지 않는다.
- 같은 조리분을 두 번 먹었으면 섭취마다 따로 본다(기존 M6.3 섭취 시점 자르기 그대로).
- 식사 우선순위 = (관련 근거가 있는 식사 → 그중 관리 기록 근거가 있는 식사 → 증상에 가까운 섭취) 순. 원인 가능성 순위가 아니다.
"""

from __future__ import annotations

from app.services import m6_mechanism as MM

HANDLING_AXES = ("H", "R", "C", "X", "P")
OK = ("MATCH", "PARTIAL")
STATUS_KO = {
    "EVIDENCE": "발생 조건이 기록과 맞는 원인 1개",
    "SIMILAR": "발생 조건이 기록과 맞는 원인 여러 개",
    "GENERAL": "식품군 등 일부 특징만 겹침",
    "NO_CLEAR": "뚜렷한 근거 없음",
    "INSUFFICIENT": "기록이 부족해 비교 못 함",
}
# FINAL-3 근거 구체성: 구체적 발생 조건(보관·재가열·덜 익힘·조리도구·원재료 보관이 실제 기록과 맞음)과
# 일반 특징(잠복기·증상·공식 원인 식품군)을 같은 역할로 쓰지 않는다. 표시 단계이며 원인 가능성 순위가 아니다.
TIER_KO = {"SPECIFIC": "발생 조건이 기록과 맞음", "GENERAL": "일부 특징만 겹침"}
# 화면용 짧은 축 이름(잠복기·증상·식품군은 문장만으로 뜻이 보여 이름을 붙이지 않는다)
AXIS_SHORT = {"T": "", "S": "", "F": "", "C": "덜 익힘", "H": "조리 후 보관", "R": "재가열", "X": "조리 후 취급", "P": "원재료 보관"}
UNKNOWN_SHORT = {"T": "먹은 시각", "S": "증상", "F": "재료", "C": "덜 익힘 여부", "H": "조리 후 보관", "R": "재가열 여부", "X": "조리 후 취급",
                 "P": "원재료 보관"}
_REWRITE = [
    (r"\(배제 아님\)", ""), (r"\(균·독소가 있었다는 증거는 아님\)", ""),
    (r"경과 (\d+)~\1시간", r"먹고 \1시간 뒤 증상"), (r"경과 (\d+)~(\d+)시간", r"먹고 \1~\2시간 뒤 증상"),
    (r"이 공식 일반 잠복기와 겹쳐요", " — 잠복기와 맞아요"), (r"이 공식 전체 잠복기 범위 안이에요\(일반 범위 밖\)", " — 잠복기 범위 안(드문 쪽)"),
    (r"기록한 증상이 공식 자료의 증상과 같아요", "증상이 공식 자료와 같아요"), (r"기록한 증상 일부가 공식 자료와 같아요", "증상 일부가 공식 자료와 같아요"),
    (r"먹기 전에 조리 후 상온에 권고보다 오래 둔 기록이 있어요", "실온에 권고보다 오래 둔 기록이 있어요"),
    (r"먹기 전 상온에 둔 시간이 2시간 미만으로 기록됐어요", "먹기 전 실온 2시간 미만"),
    (r"조리 전 원재료 보관 기록이 권고 범위 안이에요", "권고대로 보관됐어요"),
    (r"공식 자료의 원인 식품군과 같아요(\(이름 기준\))?", "공식 자료의 원인 식품군이에요"), (r"공식 자료의 대표 식품군과 달라요", "대표 원인 식품군은 아니에요"),
    (r"관련 식재료가 기록에 없어요", "날것·덜 익힌 재료 기록 없음"),
]


def _kind(key: str, meal: MM.Meal) -> str:
    if meal.leftover:
        return "남은 음식 다시 먹음"
    if meal.direct or key.startswith("fridge:"):
        return "조리 없이 바로 먹음"
    if key.startswith("cook"):
        return "직접 요리"
    return "먹은 것 기록"


def pair_status(view: dict) -> tuple[str, list[str], bool]:
    """(상태, 일치한 관련 조건 축, 식품군 일치 여부)."""
    ax = view["axes"]
    t, s = ax["T"]["state"], ax["S"]["state"]
    if t in ("UNKNOWN", "NO_SOURCE"):
        return "COMPARE_UNAVAILABLE", [], False
    if t == "CONFLICT" or s == "CONFLICT":
        return "CONFLICT", [], False
    handling = [a for a in HANDLING_AXES if ax[a]["state"] == "MATCH"]
    food = ax["F"]["state"] == "MATCH"
    if t in OK and s in OK and handling:
        return "SPECIFIC", handling, food
    if t in OK and s in OK and food:
        return "GENERAL", [], food
    return "TIME_SYMPTOM_ONLY", [], False


def _line(axis: str, view: dict, direct: bool = False) -> str:
    """근거 한 줄: 기존 분석 문장을 짧게 다듬는다(뜻은 그대로, 반복되는 단서·중복 숫자만 정리).
    FINAL-4: 조리 없이 바로 먹은 식품은 H 축(먹기 전까지 보관)을 '조리 후 보관' 대신 '먹기 전 보관'으로 표시(계산은 같음)."""
    import re
    t = view["axes"][axis]["why"]
    for a, b in _REWRITE:
        t = re.sub(a, b, t)
    t = re.sub(r"\s+", " ", t).strip()
    label = "먹기 전 보관" if (direct and axis == "H") else AXIS_SHORT[axis]
    return f"{label}: {t}" if label else t


def meal_results(case: MM.Case, result: dict, trace: dict, fmt) -> list[dict]:
    meals = {m.key: m for m in case.meals}
    out = []
    for m in case.meals:
        direct = bool(m.direct or m.key.startswith("fridge:"))  # _kind 의 '조리 없이 바로 먹음' 과 같은 조건
        per = []
        for c in result["causes"]:
            v = next(x for x in c["meals"] if x["key"] == m.key)
            st, handling, food = pair_status(v)
            per.append({"cause_id": c["id"], "name": c["name"], "status": st, "handling": handling, "food": food, "view": v,
                        "reheat_note": c.get("reheat_note")})
        spec = [p for p in per if p["status"] == "SPECIFIC"]
        gen = [p for p in per if p["status"] == "GENERAL"]
        sup = spec + gen
        if all(p["status"] == "COMPARE_UNAVAILABLE" for p in per):
            status = "INSUFFICIENT"
        elif spec:
            status = "EVIDENCE" if len(spec) == 1 else "SIMILAR"
        elif gen:
            status = "GENERAL"
        else:
            status = "NO_CLEAR"
        confirmed: list[str] = []
        conflicts: list[str] = []
        unknown: list[str] = []
        seen_axes: set[str] = set()
        conf_axes: set[str] = set()
        # 잠복기는 원인마다 '일반 범위 안/전체 범위 안'이 갈려 두 줄이 되기 쉬워, 일반 범위와 맞는 원인 문장을 먼저 쓴다
        sup_sorted = sorted(sup, key=lambda p: 0 if p["view"]["axes"]["T"]["state"] == "MATCH" else 1)
        for p in sup_sorted:  # 근거는 이 식사·이 원인의 축에서만 가져온다(다른 식사와 섞지 않음)
            v = p["view"]
            for a in ("T", "S", *p["handling"], *(["F"] if p["food"] else [])):
                if a not in seen_axes:  # 축마다 한 줄
                    seen_axes.add(a)
                    confirmed.append(_line(a, v, direct))
        for p in sup_sorted:
            v = p["view"]
            for a in MM.SIG_AXES:
                stt = v["axes"][a]["state"]
                if stt == "CONFLICT" and a not in seen_axes and a not in conf_axes:
                    conf_axes.add(a)
                    conflicts.append(_line(a, v, direct))
                elif stt == "UNKNOWN" and UNKNOWN_SHORT[a] not in unknown:
                    unknown.append(UNKNOWN_SHORT[a])
        # 구분 어려움: 관련 근거 원인 중 근거 방향(축별 일치/상충/모름)이 같은 묶음
        groups: dict[tuple, list[str]] = {}
        for p in (spec or gen):  # 구분 어려움은 같은 단계 안에서만
            groups.setdefault(MM._sig(p["view"]), []).append(p["name"])
        hard = [g for g in groups.values() if len(g) >= 2]
        # QA-03(MedMap BASE-09 combination_view 의 '공유 소견 / 구별 기준' 나눔을 개념만 가져옴 — 코드 복사 없음):
        # 관련 근거 원인이 둘 이상이면 축별로 '모든 원인이 일치'(공통) / '일부 원인만 일치'(차별)를 나눈다. 축 하나 = 한 줄(같은 보관 기록에서
        # 나온 여러 특징을 따로 세지 않음). 공통 근거는 어느 원인을 더 높이지 않는다. 점수·확률 없음.
        shared_axes: list[str] = []
        distinct: list[dict] = []
        if len(sup) >= 2:
            for a in MM.SIG_AXES:
                hit = [p["name"] for p in sup if p["view"]["axes"][a]["state"] == "MATCH"]
                if not hit:
                    continue
                if len(hit) == len(sup):
                    shared_axes.append(MM.AXIS_KO.get(a, a))
                else:
                    for nme in hit:
                        d = next((x for x in distinct if x["cause"] == nme), None)
                        if d is None:
                            d = {"cause": nme, "axes": []}
                            distinct.append(d)
                        d["axes"].append(MM.AXIS_KO.get(a, a))
        handling_issue = sorted({_line(a, p["view"], direct) for p in sup for a in p["handling"]})
        confirmed = [c for c in confirmed if c not in handling_issue]  # 보관·조리 기록 줄은 아래 칸에 한 번만
        tr = trace.get(m.key) or {}
        eat = (tr.get("intake") or [None])[0]
        out.append({
            "key": m.key, "name": m.name, "kind": _kind(m.key, m), "leftover": m.leftover, "direct": m.direct,
            "intake_at": eat, "intake_label": fmt(eat) if eat else "먹은 시각 모름",
            "elapsed_h": list(m.elapsed_h) if m.elapsed_h else None,
            "status": status, "status_label": STATUS_KO[status],
            "candidates": [{"cause_id": p["cause_id"], "name": p["name"], "tier": p["status"], "tier_label": TIER_KO[p["status"]],
                            "basis": ("보관 기록" if p["handling"] else "식품군") + (" + 식품군" if p["handling"] and p["food"] else "")}
                           for p in sup],
            "specific": [p["name"] for p in spec], "general": [p["name"] for p in gen],
            # FINAL-IMPROVEMENT: 발생 조건이 맞은 단계(P 원재료 보관 · C 생식·덜 익힘 · X 조리도구·취급 · H 조리 후 보관 · R 남은 음식·재가열)
            "handling_axes": sorted({a for p in spec for a in p["handling"]}),
            "hard_to_separate": hard, "shared_evidence": shared_axes, "distinguishing_evidence": distinct,
            "confirmed": confirmed, "conflicts": conflicts, "unknown": unknown,
            "food_management": handling_issue,
            "time_symptom_only": [p["name"] for p in per if p["status"] == "TIME_SYMPTOM_ONLY"],
            "trace": tr,
            "_order": (0 if spec else 1 if gen else 2 if status == "NO_CLEAR" else 3, 0 if handling_issue else 1,
                       min(m.elapsed_h) if m.elapsed_h else 1e9),
        })
    out.sort(key=lambda r: r["_order"])
    for r in out:
        r.pop("_order")
    # 같은 이름의 섭취가 여럿이면(같은 조리분 재섭취 등) 몇 번째 섭취인지 붙인다
    by_name: dict[str, list[dict]] = {}
    for r in sorted(out, key=lambda r: r["intake_at"] or ""):
        by_name.setdefault(r["name"], []).append(r)
    for rs in by_name.values():
        if len(rs) > 1:
            for i, r in enumerate(rs, 1):
                r["nth_label"] = f"{i}번째 섭취"
    _ = meals
    return out


# ───────────────────────── 기본 화면 질문 1개 ─────────────────────────
RAW_MEAT_GROUPS = {"MEAT", "POULTRY"}


def _same_tool_relevant(case: MM.Case, mk: str) -> bool:
    """생닭·생고기 도구 질문은 교차 접촉 경로가 있을 수 있을 때만: 대상이 집에서 요리한 '생고기가 들어가지 않은' 음식이고,
    같은 기간에 생고기·생닭을 실제 재료로 쓴 다른 요리 기록이 있을 때. (고기 요리 자체에 묻지 않음 — 그 고기는 어차피 그 음식 재료)"""
    meals = {m.key: m for m in case.meals}
    t = meals[mk]
    if not mk.startswith("cook") or (t.groups_basis == "ACTUAL" and t.groups & RAW_MEAT_GROUPS):
        return False
    return any(m.key != mk and m.key.startswith("cook") and m.groups_basis == "ACTUAL" and (m.groups & RAW_MEAT_GROUPS) for m in case.meals)


GROUND_NAME = ("다진", "패티", "완자", "햄버그", "햄버거", "떡갈비", "미트볼", "동그랑땡", "만두")
BATCH_NAME = ("국", "탕", "찌개", "카레", "스튜", "수육", "찜", "조림")


def _large_batch_relevant(m: MM.Meal) -> bool:
    """'고기나 국을 한꺼번에 많이' 질문은 고기 요리·국물 요리에만."""
    return bool(m.groups & RAW_MEAT_GROUPS) or any(k in m.name for k in BATCH_NAME)


def overview_question(case: MM.Case, result: dict, red_flag: bool, kb, focus: list[dict]) -> dict | None:
    """전체 증상 사건에 질문 최대 1개. 기존 1단계 탐욕 질문 정책(next_question)을 우선 확인할 식사의 '관련 근거 후보'끼리로 좁혀 쓴다.
    다음은 묻지 않는다: 위험 신호 · 이미 답한 질문(모르겠어요 포함) · 기록으로 알 수 있는 조건 · 그 식사와 맞지 않는 질문 ·
    외식 등 직접 요리하지 않은 식사의 조리도구 질문 · 생고기 손질 기록이 없는 조리도구 질문 · 후보 묶음을 어느 답으로도 바꾸지 못하는 질문."""
    if red_flag or not focus:
        return None
    if any(True for _ in case.answers):  # 이미 하나 답했으면 기본 화면에서는 더 묻지 않는다(상세 질문은 따로 선택)
        return None
    return _best_question(case, result, kb, focus)


def _best_question(case: MM.Case, result: dict, kb, focus: list[dict]) -> dict | None:
    meals = {m.key: m for m in case.meals}
    best = None
    for qi, q in enumerate(MM.QUESTIONS):
        has = MM._has(q)
        for fr in focus:
            mk = fr["key"]
            m = meals[mk]
            cands = {c["cause_id"] for c in fr["candidates"]} | {cid for cid, c in ((c["id"], c) for c in result["causes"])
                                                                  if c["name"] in fr["time_symptom_only"]}
            if len(cands) < 2 or not (cands & has):
                continue
            if case.answer(q["id"], mk) is not None or not MM._q_relevant(q, m):
                continue
            if q["id"] == "Q_SAME_TOOL" and not _same_tool_relevant(case, mk):
                continue
            if q["id"] == "Q_LARGE_BATCH" and not _large_batch_relevant(m):
                continue
            if q["id"] == "Q_GROUND_MEAT" and not any(k in m.name for k in GROUND_NAME):
                continue  # 다진 고기 음식 이름이 아닌 식사(예: 국거리로 끓인 국)에는 묻지 않음
            if q["cond"] in MM.COOK_ONLY and not (mk.startswith("cook") or m.leftover):
                continue  # 외식·먹은 것 기록에는 조리 후 보관·취급을 묻지 않음
            cond = [cd for c in result["causes"] if c["id"] in cands for mm in c["meals"] if mm["key"] == mk
                    for cd in mm["conditions"] if cd["code"] == q["cond"]]
            if any(cd["state"] in ("MATCH", "CONFLICT") and not cd["why"].endswith("답했어요") for cd in cond):
                continue  # 기록으로 이미 알 수 있음
            before = _groups(case, kb, mk, cands)
            changed = []
            for ans in ("YES", "NO"):
                trial = MM.Case(case.symptoms, case.absent, case.contact_with_sick, case.meals, {**case.answers, MM.answer_key(q["id"], mk): ans})
                changed.append(_groups(trial, kb, mk, cands) != before)
            if not any(changed):
                continue  # 어느 답으로도 이 식사의 후보 묶음이 바뀌지 않음
            score = (sum(changed), -focus.index(fr), -qi)
            if best is None or score > best[0]:
                best = (score, q, mk, sorted({c["name"] for c in result["causes"] if c["id"] in cands & has}))
    if best is None:
        return None
    _, q, mk, rel = best
    return {"id": q["id"], "text": q["text"], "target": mk, "target_name": meals[mk].name, "scope": "MEAL",
            "options": [["YES", "네"], ["NO", "아니요"], ["DK", "모르겠어요"]],
            "related": rel, "policy": "FOCUS_MEAL_GREEDY_1STEP",
            "why": "답하지 않아도 돼요."}


def _groups(case: MM.Case, kb, mk: str, cands: set[str]) -> tuple:
    """사용자에게 보이는 결과 = 이 식사에서 '관련 근거가 확인된 원인' 목록과 그 안에서 구분 안 되는 묶음.
    (FINAL-2 사전 고정 비교 1차에서, 내부 상태만 바뀌고 화면 묶음은 그대로인 질문이 기본 질문으로 나온 사례가 있어 기준을 화면 결과로 맞춤)"""
    res = MM.compare(case, kb)
    sup, sigs = [], {}
    for c in res["causes"]:
        if c["id"] not in cands:
            continue
        v = next(x for x in c["meals"] if x["key"] == mk)
        st, _, _ = pair_status(v)
        if st in ("SPECIFIC", "GENERAL"):
            sup.append((c["id"], st))  # 단계(구체 조건/일부 특징)가 바뀌는 것도 화면 결과의 변화
            sigs.setdefault((st, MM._sig(v)), []).append(c["id"])
    hard = sorted(tuple(sorted(g)) for g in sigs.values() if len(g) >= 2)
    return (tuple(sorted(sup)), tuple(hard))


def summary(results: list[dict], red_flags: list[str]) -> dict:
    focus = [r for r in results if r["status"] in ("EVIDENCE", "SIMILAR")][:2]
    if not focus:  # 구체적 발생 조건이 맞는 음식이 없으면 일부 특징만 겹치는 음식을 먼저 볼 음식으로(단계는 그대로 표시)
        focus = [r for r in results if r["status"] == "GENERAL"][:2]
    causes = (focus[0]["specific"] or focus[0]["general"]) if focus else []  # 요약은 먼저 볼 음식 하나 기준
    hard = [" · ".join(g) for g in (focus[0]["hard_to_separate"] if focus else [])]  # 요약은 먼저 볼 음식 하나 기준
    if not results:
        state = "NO_MEALS"
    elif focus:
        state = "HAS_FOCUS" if focus[0]["specific"] else "GENERAL_ONLY"
    elif all(r["status"] == "INSUFFICIENT" for r in results):
        state = "INSUFFICIENT"
    else:
        state = "NO_CLEAR"
    top = focus[0] if focus else None
    return {"state": state, "red_flag_first": bool(red_flags), "focus_keys": [r["key"] for r in focus], "causes": causes, "hard_to_separate": hard,
            "top_meal": ({"key": top["key"], "name": top["name"], "nth_label": top.get("nth_label"), "intake_label": top["intake_label"],
                          "status": top["status"], "status_label": top["status_label"]} if top else None),
            "other_focus": len(focus) - 1 if focus else 0,
            "general": [n for n in (focus[0]["general"] if focus else []) if n not in causes]}


def josa(text: str) -> str:
    """'을(를)'·'이(가)'·'은(는)'·'와(과)' 표기를 앞 글자 받침에 맞춰 하나로 고른다(화면 문장 다듬기)."""
    import re

    def pick(m: re.Match) -> str:
        word, a, b = m.group(1), m.group(2), m.group(3)
        ch = word[-1]
        has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
        return word + (a if has else b)
    t = re.sub(r"([가-힣A-Za-z0-9)]+)(을|이|은|과)\((를|가|는|와)\)", pick, text)
    return t

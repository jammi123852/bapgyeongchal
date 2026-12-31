"""M6 — 배 아파요 원인별 발생 조건 비교(T·S·F·C·H·R·X)와 원인 구분 질문. 진단·원인 확정 아님.

축: T 잠복기 / S 증상 / F 식재료·식품군 / C 생식·덜 익힘 / H 상온·냉장·냉동 보관 이력 / R 남은 음식·재가열 / X 조리도구 접촉·조리 후 취급
상태: MATCH(기록과 공식 조건 일치) / PARTIAL(일부 일치) / CONFLICT(상충 근거 — 배제 아님) / UNKNOWN(관련 기록 미확인) /
      NOT_APPLICABLE(이 원인에 적용하지 않는 조건) / NO_SOURCE(공식 자료 부족)
- 점수·가중치·확률을 만들지 않는다. 기존 M0~M1.2(C8) 순위를 바꾸지 않는다(이 결과는 별도 비교 축).
- 대표 식품·조건과 다르다는 이유로 원인을 배제하지 않는다(CONFLICT 로만 표시).
- 보관 권고 위반을 특정 미생물이 있었다는 증거로 쓰지 않는다(조건 일치일 뿐).
- 노로바이러스에는 보관 시간·온도 축을 적용하지 않는다(음식 안에서 증식하지 않음 — 식약처 지침).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
STATE_KO = {"MATCH": "기록과 공식 조건 일치", "PARTIAL": "일부 근거 일치", "CONFLICT": "서로 상충하는 근거(배제 아님)", "UNKNOWN": "관련 기록 미확인",
            "NOT_APPLICABLE": "이 원인에 적용하지 않는 조건", "NO_SOURCE": "공식 자료가 부족해 비교 불가"}
AXIS_KO = {"T": "잠복기", "S": "증상", "F": "식재료·식품군", "C": "생식·덜 익힘", "H": "조리 후 보관 이력(먹기 전까지)", "R": "남은 음식·재가열",
           "X": "조리도구·조리 후 취급", "P": "조리 전 원재료 보관(조리에 쓰기 전까지)"}
COND_AXIS = {"RICE_GRAIN_FOOD": "F", "MEAT_POULTRY_DISH": "F", "EGG_DAIRY": "F", "PORK": "F", "RAW_SHELLFISH": "F", "FRIDGE_RTE_LONG": "H",
             "POST_COOK_ROOM": "H", "LARGE_BATCH_SLOW_COOL": "H", "COLD_GROWTH": "H", "CANNED_PRESERVED": "F",
             "RAW_UNDERCOOKED_POULTRY": "C", "UNDERCOOKED_GROUND_MEAT": "C", "RAW_SEAFOOD": "C",
             "POST_COOK_HANDLING": "X", "CROSS_CONTACT_RAW": "X", "PERSON_CONTACT": "X", "CONTAMINATED_WATER_PRODUCE": "F"}
COND_GROUPS = {"RICE_GRAIN_FOOD": {"RICE_GRAIN", "PREPARED_MIXED"}, "MEAT_POULTRY_DISH": {"MEAT", "POULTRY"}, "EGG_DAIRY": {"EGG", "DAIRY", "POULTRY"},
               "PORK": {"MEAT"}, "RAW_SHELLFISH": {"SEAFOOD"}, "RAW_SEAFOOD": {"SEAFOOD"}, "RAW_UNDERCOOKED_POULTRY": {"POULTRY", "EGG"},
               "UNDERCOOKED_GROUND_MEAT": {"MEAT"}}
NAME_HINT = {"PORK": ("돼지", "삼겹", "목살", "제육", "족발", "보쌈"), "RAW_SHELLFISH": ("굴", "조개", "홍합", "바지락", "꼬막"),
             "FRIDGE_RTE_LONG": ("햄", "소시지", "치즈", "훈제"), "CANNED_PRESERVED": ("통조림", "병조림", "캔")}
QUESTIONS = [
    {"id": "Q_ROOM_AFTER_COOK", "text": "조리한 뒤 실온에 오래(2시간 넘게) 둔 음식이었나요?", "cond": "POST_COOK_ROOM", "skip_if_axis_known": "H"},
    {"id": "Q_HANDLED_AFTER_COOK", "text": "조리한 뒤 다시 손으로 만지거나 썰어 담은 음식이었나요?", "cond": "POST_COOK_HANDLING"},
    {"id": "Q_LARGE_BATCH", "text": "고기나 국을 한꺼번에 많이 만들어 큰 용기에서 식혔나요?", "cond": "LARGE_BATCH_SLOW_COOL"},
    {"id": "Q_POULTRY_UNDERCOOKED", "text": "닭고기나 계란이 덜 익었던 것 같나요?", "cond": "RAW_UNDERCOOKED_POULTRY"},
    {"id": "Q_SAME_TOOL", "text": "생닭·생고기를 손질한 도구로 다른 음식도 손질했나요?", "cond": "CROSS_CONTACT_RAW", "skip_if_axis_known": "X"},
    {"id": "Q_RAW_SEAFOOD", "text": "회·굴 같은 날것 해산물을 드셨나요?", "cond": "RAW_SEAFOOD"},
    {"id": "Q_GROUND_MEAT", "text": "다진 고기(패티·완자 등)를 덜 익혀 드셨나요?", "cond": "UNDERCOOKED_GROUND_MEAT"},
]
COOK_ONLY = {"POST_COOK_ROOM", "POST_COOK_HANDLING", "LARGE_BATCH_SLOW_COOL"}
ANSWER_STATE = {"YES": "MATCH", "NO": "CONFLICT", "DK": "UNKNOWN", "SKIP": "UNKNOWN"}
# M6.1 증상 단위 질문(식사와 무관) — 보툴리누스 신경계 위험 신호. '네'면 원인 비교보다 의료기관 안내가 먼저
NEURO_Q = {"id": "Q_NEURO", "text": "먹은 뒤 숨쉬기 어려움이나 신경 증상(심한 어지러움 등)이 있나요?", "scope": "SYMPTOM",
           "options": [["YES", "네"], ["NO", "아니요"], ["DK", "모르겠어요"]],
           "basis": "식약처 2026 지침 보툴리눔 주요증상 '현기증, 두통, 신경 장애, 호흡 곤란'"}
RAW_ABUSE = {"ROOM_OVER_2H", "ROOM_HOT_OVER_1H", "THAW_ON_COUNTER", "FRIDGE_EXCEEDED", "FRIDGE_TEMP_HIGH"}
RAW_UNSURE = {"ROOM_MAYBE_OVER_2H", "ROOM_HOT_MAYBE_OVER_1H", "HOT_ENV_UNCERTAIN", "ROOM_CUMULATIVE", "NO_LOCATION", "STORAGE_ORDER_UNCERTAIN", "FRIDGE_UNCERTAIN"}
RAW_OK = {"FRIDGE_OK_RANGE", "ROOM_UNDER_2H", "PANTRY_OK_RANGE", "FRIDGE_IMMINENT"}


# QA-04: 소비자 화면에는 의료진용 치료 문장(항생제·항균제·장운동 억제제·항독소·치료 방법·임상 상담)을 내보내지 않는다.
# 원문 자료(foodborne_mechanisms_v2.json 'medical')는 지우지 않고 그대로 둔다 — 연구·출처 기록과 소비자 출력의 분리.
# 남기는 것: 고위험군·합병증 같은 일반 주의, 탈수 시 의료기관 연락 같은 위험 신호(치료 지시가 아닌 문장).
TREATMENT_RE = re.compile(r"antibiot|antimicrob|antimotility|antitoxin|ampicillin|gentamicin|treat|therap|medicine|supportive care|clinical|administer",
                          re.IGNORECASE)


# FINAL-QA: 원인이 확인되지 않은 소비자에게 '대부분 저절로 낫는다' 같은 예후 안심 문장은 의료기관 확인을 늦출 수 있어 내보내지 않는다(자료는 보존).
REASSURANCE_RE = re.compile(r"self-limit|resolve[sd]? on (its|their) own|without treatment", re.IGNORECASE)


def consumer_quote(m: dict) -> bool:
    """사용자 화면에 보여도 되는 인용인가(치료·처방 문장·예후 안심 문장이 아니고, 일반 화면 제외 표시도 없음)."""
    t = m.get("text") or ""
    return m.get("user_screen", True) and not TREATMENT_RE.search(t) and not REASSURANCE_RE.search(t)


def answer_key(qid: str, target: str | None) -> str:
    """식사·식재료 단위 답 = 'Q_ID|식사 key'. 대상 없는 옛 답 = 'Q_ID'(식사가 하나일 때만 그 식사에 씀)."""
    return f"{qid}|{target}" if target else qid


@lru_cache(maxsize=1)
def mech() -> dict:
    d = json.loads((DATA / "foodborne_mechanisms_v2.json").read_text(encoding="utf-8"))  # M6.1: v1 + FDA Bad Bug Book 2판·의료 번역
    d["by_id"] = {c["id"]: c for c in d["causes"]}
    return d


@dataclass
class Meal:
    key: str
    name: str
    elapsed_h: tuple[float, float] | None  # 증상 시작까지 (최소, 최대) 시간. 모르면 None
    groups: set[str]
    groups_basis: str  # ACTUAL / NAME / NONE
    storage: set[str] = field(default_factory=set)  # 보관 상태 코드(M6 storage 의 finding code) — 남은 음식·조리분
    stored_promptly: bool = False  # 조리 후 바로 냉장·냉동했다고 기록(시각 확인)
    leftover: bool = False
    reheated: str | None = None  # YES / NO / DK / None
    contact: str | None = None  # CONFIRMED_PATH / POSSIBLE / WASHED / NOT_A_PATH / None
    storage_maybe: set[str] = field(default_factory=set)  # M6.1 섭취 시각 범위 안에서 앞뒤가 불확실한 보관 상태(가장 늦은 섭취 시각까지에만 있는 것)
    raw_storage: set[str] | None = None  # M6.1 조리 전 원재료 보관 상태(실제 사용 재료, 조리에 쓴 때까지). None = 기록 없음
    direct: bool = False  # M6.3 조리 없이 직접 먹은 식품(구매분 → 보관 → 섭취)


@dataclass
class Case:
    symptoms: set[str]
    absent: set[str]
    contact_with_sick: str | None
    meals: list[Meal]
    answers: dict[str, str] = field(default_factory=dict)  # answer_key(question_id, 식사 key) → YES/NO/DK/SKIP. 식사별로 따로(M6.1)

    def answer(self, qid: str, meal_key: str) -> str | None:
        """그 식사에 대한 답만. 대상 없는 옛 답은 식사가 하나뿐일 때만 그 식사에 쓴다(다른 식사로 번지지 않게)."""
        a = self.answers.get(answer_key(qid, meal_key))
        if a is None and qid in self.answers and len(self.meals) == 1:
            a = self.answers[qid]
        return a


def _t_state(cause_kb, m: Meal) -> tuple[str, str]:
    if m.elapsed_h is None:
        return "UNKNOWN", "먹은 때를 몰라 비교하지 못했어요"
    lo, hi = m.elapsed_h
    typ = [(r.typical_min_h, r.typical_max_h) for r in cause_kb.typical_ranges()]
    if any(lo <= b and hi >= a for a, b in typ):
        return "MATCH", f"경과 {lo:.0f}~{hi:.0f}시간이 공식 일반 잠복기와 겹쳐요"
    if lo <= cause_kb.analysis_max_h and hi >= cause_kb.analysis_min_h:
        return "PARTIAL", f"경과 {lo:.0f}~{hi:.0f}시간이 공식 전체 잠복기 범위 안이에요(일반 범위 밖)"
    return "CONFLICT", f"경과 {lo:.0f}~{hi:.0f}시간이 공식 잠복기 범위와 겹치지 않아요(배제 아님)"


def _s_state(cause_kb, case: Case) -> tuple[str, str]:
    allc = cause_kb.all_symptoms
    main = cause_kb.main_symptoms
    if not case.symptoms:
        return "UNKNOWN", "증상 기록 없음"
    hit = case.symptoms & allc
    note = ""
    if case.absent & main:
        note = " · 없다고 답한 주요 증상이 있어요(배제 근거로 쓰지 않음)"
    if hit and hit & main and not (case.symptoms - allc):
        return "MATCH", "기록한 증상이 공식 자료의 증상과 같아요" + note
    if hit:
        return "PARTIAL", "기록한 증상 일부가 공식 자료와 같아요" + note
    return "CONFLICT", "기록한 증상이 공식 자료 증상 목록에 없어요(배제 아님)" + note


def _cond_state(code: str, cid: str, m: Meal, case: Case) -> tuple[str, str]:
    groups = COND_GROUPS.get(code)
    ans = None
    for q in QUESTIONS:
        if q["cond"] == code and case.answer(q["id"], m.key) is not None:
            ans = case.answer(q["id"], m.key)
    if m.direct and code in COOK_ONLY and not m.storage:
        return "NOT_APPLICABLE", "조리하지 않고 직접 먹은 식품이라 조리 후 조건에 해당하지 않아요"
    if code == "POST_COOK_ROOM":
        if m.storage & {"ROOM_OVER_2H", "ROOM_HOT_OVER_1H"}:
            return "MATCH", "먹기 전에 조리 후 상온에 권고보다 오래 둔 기록이 있어요(균·독소가 있었다는 증거는 아님)"
        if m.storage & {"ROOM_MAYBE_OVER_2H", "ROOM_HOT_MAYBE_OVER_1H", "HOT_ENV_UNCERTAIN"}:
            return "PARTIAL", "조리 후 상온 시간이 권고 기준을 넘었는지 불확실해요"
        if m.storage_maybe & {"ROOM_OVER_2H", "ROOM_HOT_OVER_1H", "ROOM_MAYBE_OVER_2H"}:
            return "PARTIAL", "상온 보관 기록이 먹은 때보다 앞인지 확실하지 않아요(먹은 시각 범위 안)"
        if m.stored_promptly:
            return "CONFLICT", "조리 후 바로 냉장·냉동했다는 기록이 있어요(배제 아님)"
        if "ROOM_UNDER_2H" in m.storage and not m.storage_maybe & {"ROOM_OVER_2H", "ROOM_MAYBE_OVER_2H", "ROOM_HOT_OVER_1H"}:
            return "CONFLICT", "먹기 전 상온에 둔 시간이 2시간 미만으로 기록됐어요(배제 아님)"
    if code == "LARGE_BATCH_SLOW_COOL" and "ROOM_OVER_2H" in m.storage and ans is None:
        return "PARTIAL", "조리 후 상온에 오래 둔 기록은 있지만 대량 조리 여부는 몰라요"
    if code == "CROSS_CONTACT_RAW" and m.contact:
        return {"CONFIRMED_PATH": ("MATCH", "같은 도구를 씻지 않고 썼다고 답한 기록"), "POSSIBLE": ("PARTIAL", "같은 도구 사용 가능성(확인 안 된 부분 있음)"),
                "WASHED": ("PARTIAL", "같은 도구를 썼고 씻었다고 답함(살균 확인 아님)"), "NOT_A_PATH": ("CONFLICT", "도구를 따로 썼다고 답함(배제 아님)")}[m.contact]
    if code == "PERSON_CONTACT":
        return {"YES": ("MATCH", "아픈 사람과 접촉했다고 기록"), "NO": ("CONFLICT", "아픈 사람과 접촉하지 않았다고 기록(배제 아님)")}.get(
            case.contact_with_sick or "", ("UNKNOWN", "접촉 여부 기록 없음"))
    if code == "CONTAMINATED_WATER_PRODUCE":
        return "NO_SOURCE", "물·세척수 오염은 식사 기록으로 확인할 수 없어요"
    if code == "COLD_GROWTH":
        return "NOT_APPLICABLE", "냉장 증식 특성(원인 성질) — 개별 식사 조건이 아니에요"
    if ans is not None:
        if groups and m.groups and not (m.groups & groups) and m.groups_basis == "ACTUAL":
            return "UNKNOWN", "답은 있지만 이 식사 재료와 맞는지 몰라요"
        return ANSWER_STATE[ans], {"YES": "그렇다고 답했어요", "NO": "아니라고 답했어요(배제 아님)", "DK": "모른다고 답했어요", "SKIP": "건너뛰었어요"}[ans]
    if groups is not None or code in NAME_HINT:
        g_ok = bool(groups and (m.groups & groups))
        n_ok = any(h in m.name for h in NAME_HINT.get(code, ()))
        if code in ("RAW_UNDERCOOKED_POULTRY", "UNDERCOOKED_GROUND_MEAT", "RAW_SEAFOOD"):
            return ("UNKNOWN", "관련 식재료는 있지만 익힘 정도는 기록되지 않았어요") if (g_ok or n_ok) else (
                ("CONFLICT", "관련 식재료가 기록에 없어요(배제 아님)") if m.groups_basis == "ACTUAL" else ("UNKNOWN", "재료 기록이 부족해요"))
        if g_ok or n_ok:
            return ("MATCH" if m.groups_basis == "ACTUAL" else "PARTIAL"), ("실제 사용 재료가 관련 식품군이에요" if m.groups_basis == "ACTUAL" else "음식 이름으로만 관련 식품군이에요")
        if m.groups_basis == "NONE":
            return "UNKNOWN", "재료 기록이 없어요"
        return "CONFLICT", "대표 식품군과 달라요(배제 아님)"
    return "UNKNOWN", "관련 기록이 없어요"


def _p_state(mc: dict, m: Meal) -> tuple[str, str]:
    """조리 전 원재료 보관(조리에 쓰기 전까지). 조리가 앞선 문제를 모두 없앤다고 가정하지 않되, 원인과의 관계는 공식 문장이 있을 때만 '일부 일치'."""
    if m.direct:
        return "NOT_APPLICABLE", "조리하지 않고 직접 먹은 식품이에요(먹기 전 보관은 보관 이력 축에서 봐요)"
    if mc.get("storage_relevance") == "NOT_APPLICABLE":
        return "NOT_APPLICABLE", mc.get("storage_note", "음식 안에서 증식하지 않아 보관 조건을 적용하지 않아요")
    if m.raw_storage is None:
        return "UNKNOWN", "조리 전 원재료 보관 기록이 없어요"
    abuse = m.raw_storage & RAW_ABUSE
    unsure = m.raw_storage & RAW_UNSURE
    if mc.get("heat_stable_toxin_in_food"):
        if abuse:
            return "PARTIAL", "조리 전 원재료를 권고와 다르게 보관한 기록 — 이 원인의 독소는 열에 강하다는 공식 문장이 있어요(조리로 없어진다고 가정하지 않음)"
        if unsure or not m.raw_storage & RAW_OK:  # 불확실하거나 범위 안이라는 기록이 없으면 확정하지 않음(M6.1 결함 주입 점검 중 발견)
            return "UNKNOWN", "조리 전 원재료 보관 기록이 불확실해 권고와 비교를 확정하지 못했어요"
        return "CONFLICT", "조리 전 원재료 보관 기록이 권고 범위 안이에요(배제 아님)"
    if abuse:
        return "NO_SOURCE", "조리 전 원재료 보관 기록은 있지만 이 원인과의 관계를 다룬 공식 문장을 찾지 못했어요"
    return "NO_SOURCE", "조리 전 원재료 보관과 이 원인의 관계를 다룬 공식 문장이 없어요"


def compare(case: Case, kb, causes: list[str] | None = None) -> dict:
    """원인 × 식사 × 축 상태표. 순위·점수 없음."""
    M = mech()["by_id"]
    kbc = {c.id: c for c in kb.causes}
    out = []
    for cid in causes or [c for c in M if M[c]["analysis_scope"] == "IN_KB"]:
        mc, ck = M[cid], kbc.get(cid)
        if ck is None:
            continue
        s_state = _s_state(ck, case)
        meals = []
        for m in case.meals:
            axes = {"T": _t_state(ck, m), "S": s_state}
            fc = [x for x in mc["conditions"] if COND_AXIS.get(x["code"]) == "F"]
            f_states = [(x["code"], *_cond_state(x["code"], cid, m, case)) for x in fc]
            groups_kb = ck.group_codes
            if m.groups and m.groups & groups_kb:
                axes["F"] = ("MATCH" if m.groups_basis == "ACTUAL" else "PARTIAL", "공식 자료의 원인 식품군과 같아요" + ("" if m.groups_basis == "ACTUAL" else "(이름 기준)"))
            elif m.groups_basis == "NONE":
                axes["F"] = ("UNKNOWN", "재료 기록이 없어요")
            else:
                axes["F"] = ("CONFLICT", "공식 자료의 대표 식품군과 달라요(배제 아님)")
            conds = []
            for x in mc["conditions"]:
                ax = COND_AXIS.get(x["code"], "X")
                st, why = _cond_state(x["code"], cid, m, case)
                if mc.get("storage_relevance") == "NOT_APPLICABLE" and ax == "H":
                    st, why = "NOT_APPLICABLE", mc.get("storage_note", "")
                conds.append({"code": x["code"], "label": x["label"], "axis": ax, "state": st, "state_label": STATE_KO[st], "why": why, "quote": x["quote"]})
            for ax in ("C", "H", "X"):
                cs = [c for c in conds if c["axis"] == ax]
                if mc.get("storage_relevance") == "NOT_APPLICABLE" and ax == "H":
                    axes["H"] = ("NOT_APPLICABLE", mc.get("storage_note", ""))
                elif not cs:
                    axes[ax] = ("NOT_APPLICABLE", "이 원인의 공식 관련 조건에 없어요")
                else:
                    order = ["MATCH", "PARTIAL", "CONFLICT", "UNKNOWN", "NO_SOURCE", "NOT_APPLICABLE"]
                    best = min(cs, key=lambda c: order.index(c["state"]))
                    axes[ax] = (best["state"], best["why"])
            axes["P"] = _p_state(mc, m)
            if m.leftover:
                rn = mc.get("reheat_note")
                axes["R"] = ("PARTIAL" if rn else "UNKNOWN", ("남은 음식을 다시 먹은 기록 — " + rn) if rn else "남은 음식을 다시 먹은 기록(이 원인의 재가열 관련 공식 문장 없음)")
            else:
                axes["R"] = ("NOT_APPLICABLE", "남은 음식 재섭취 기록 아님")
            meals.append({"key": m.key, "name": m.name, "axes": {a: {"state": s, "state_label": STATE_KO[s], "why": w} for a, (s, w) in axes.items()},
                          "conditions": conds, "counts": {s: sum(1 for (x, _) in axes.values() if x == s) for s in STATE_KO}})
        out.append({"id": cid, "name": f"{mc['cause_ko']}" + ("(구토형)" if cid == "B_CEREUS_EMETIC" else "(설사형)" if cid == "B_CEREUS_DIARRHEAL" else ""),
                    "category": mc["category"], "mechanism": mc["mechanism"], "mechanism_ko": mc["mechanism_ko"], "fsk_class": mc["fsk_class"],
                    "reheat_note": mc.get("reheat_note"), "storage_note": mc.get("storage_note"), "meals": meals})
    return {"causes": out}


def in_play(result: dict) -> list[str]:
    """잠복기가 일치·일부 일치하는 식사가 하나라도 있는 원인(질문 고르기용). 순위가 아니다."""
    return [c["id"] for c in result["causes"] if any(m["axes"]["T"]["state"] in ("MATCH", "PARTIAL") for m in c["meals"])]


def next_question_split(case: Case, result: dict, red_flag: bool) -> dict | None:
    """(M6 원래 정책 — 비교용으로 보존) 원인 구분 질문 하나. 위험 신호가 있으면 묻지 않는다. 이미 답했거나 기록으로 알 수 있는 축은 묻지 않는다.
    확률적 정보이득을 계산하지 않고, '답에 따라 상태가 바뀌는 원인 수 × 안 바뀌는 원인 수'(나누는 힘)가 가장 큰 질문을 고른다."""
    if red_flag:
        return None
    play = in_play(result)
    if len(play) < 2:
        return None
    M = mech()["by_id"]
    best = None
    for q in QUESTIONS:
        if q["id"] in case.answers or any(case.answers.get(answer_key(q["id"], m.key)) for m in case.meals):
            continue
        affected = [cid for cid in play if any(x["code"] == q["cond"] for x in M[cid]["conditions"])]
        if not affected:
            continue
        # 기록으로 이미 알 수 있으면(해당 조건이 UNKNOWN 이 아닌 식사가 있으면) 묻지 않는다
        known = False
        for c in result["causes"]:
            if c["id"] in affected:
                for m in c["meals"]:
                    for cd in m["conditions"]:
                        if cd["code"] == q["cond"] and cd["state"] in ("MATCH", "CONFLICT") and not cd["why"].endswith("답했어요"):
                            known = True
        if known:
            continue
        split = len(affected) * (len(play) - len(affected))
        if split <= 0:
            continue
        if best is None or split > best[0]:
            best = (split, q, affected)
    if best is None:
        return None
    _, q, affected = best
    names = {c["id"]: c["name"] for c in result["causes"]}
    return {"id": q["id"], "text": q["text"], "options": [["YES", "네"], ["NO", "아니요"], ["DK", "모르겠어요"], ["SKIP", "건너뛰기"]],
            "separates": [names[a] for a in affected], "from": [names[a] for a in play if a not in affected],
            "why": "답에 따라 일부 원인의 발생 조건 상태가 달라져요. 원인을 정하는 질문이 아니에요."}


# ───────────────────────── M6.1 원인 쌍 중심 질문 ─────────────────────────
SIG_AXES = ("T", "S", "F", "C", "H", "R", "X", "P")
INFORMATIVE = ("MATCH", "PARTIAL", "CONFLICT")  # 기록에서 나온 근거. UNKNOWN·NOT_APPLICABLE·NO_SOURCE 는 근거 없음(같게 본다)


DIRECTION = {"MATCH": "+", "PARTIAL": "+", "CONFLICT": "x"}  # 일치·일부 일치는 같은 방향(지지), 상충은 반대 방향, 나머지는 근거 없음


def _sig(meal_view: dict) -> tuple:
    """근거 방향만 본다: '일치'와 '일부 일치'의 차이(예: 일반 잠복기 안 vs 전체 잠복기 안)는 원인을 명확히 가르는 근거로 세지 않는다."""
    return tuple(DIRECTION.get(meal_view["axes"][x]["state"], "-") for x in SIG_AXES)


def confusable_pairs(case: Case, result: dict) -> list[dict]:
    """같은 식사에서 잠복기가 맞고(일치·일부 일치) 모든 축 상태가 같은 원인 쌍 = 기존 기록만으로 구분되지 않는 쌍."""
    play = set(in_play(result))
    by = {c["id"]: c for c in result["causes"] if c["id"] in play}
    out = []
    ids = sorted(by)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            for ma, mb in zip(by[a]["meals"], by[b]["meals"]):
                if ma["axes"]["T"]["state"] not in ("MATCH", "PARTIAL") or mb["axes"]["T"]["state"] not in ("MATCH", "PARTIAL"):
                    continue
                if _sig(ma) == _sig(mb):
                    out.append({"pair": (a, b), "meal": ma["key"], "names": (by[a]["name"], by[b]["name"])})
    return out


def _has(q: dict) -> set[str]:
    return {cid for cid, c in mech()["by_id"].items() if any(x["code"] == q["cond"] for x in c["conditions"])}


def _q_relevant(q: dict, m: Meal) -> bool:
    if m.direct and q["cond"] in COOK_ONLY and not m.storage:
        return False  # 조리하지 않은 식품에 조리 후 질문을 하지 않음
    groups = COND_GROUPS.get(q["cond"])
    return not (groups and m.groups_basis == "ACTUAL" and m.groups and not (m.groups & groups))


def _pairs_on(case: Case, kb, meal_key: str) -> set[tuple[str, str]]:
    return {tuple(p["pair"]) for p in confusable_pairs(case, compare(case, kb)) if p["meal"] == meal_key}


def next_question(case: Case, result: dict, red_flag: bool, kb=None) -> dict | None:
    """원인 쌍 중심 질문(M6.1, M6.3 보완). 알고리즘 이름: 1단계 탐욕(greedy) 선택 — 각 후보 질문에 '네'와 '아니요'를 각각 넣어
    원인 비교를 실제로 다시 계산한다. 어느 한 답에서라도 '지금 구분 안 되는 원인 쌍'이 실제로 갈리는 질문만 후보로 두고,
    (나쁜 쪽 답에서 갈리는 쌍 수, 좋은 쪽 답에서 갈리는 쌍 수, 질문 목록 순서) 순으로 가장 앞선 질문 하나를 고른다.
    여러 단계를 내다보는 최소최대 탐색이 아니며, 답 확률을 쓰지 않는다('모르겠어요'는 정보가 없다고 보고 계산에서 뺀다).
    다음은 묻지 않는다: 위험 신호가 있을 때 · 구분 안 되는 쌍이 없을 때 · 이미 답한(모르겠어요 포함) 질문 · 기록으로 알 수 있는 조건 ·
    그 식사 재료와 맞지 않는 질문 · 조리하지 않은 식품의 조리 후 질문 · 어느 답이든 쌍을 가르지 못하는 질문."""
    if red_flag:
        return None
    pairs = confusable_pairs(case, result)
    if not pairs:
        return None
    if kb is None:
        from app.services.foodborne_kb import load_kb
        kb = load_kb()
    meals = {m.key: m for m in case.meals}
    cond_state = {(c["id"], mm["key"], cd["code"]): cd for c in result["causes"] for mm in c["meals"] for cd in mm["conditions"]}
    best = None
    for qi, q in enumerate(QUESTIONS):
        has = _has(q)
        for mk in dict.fromkeys(p["meal"] for p in pairs):
            m = meals[mk]
            if case.answer(q["id"], mk) is not None or not _q_relevant(q, m):
                continue
            here = {tuple(p["pair"]) for p in pairs if p["meal"] == mk}
            # 기록으로 이미 알 수 있는 조건이면 묻지 않음
            if any(cond_state.get((cid, mk, q["cond"])) and cond_state[(cid, mk, q["cond"])]["state"] in ("MATCH", "CONFLICT")
                   and not cond_state[(cid, mk, q["cond"])]["why"].endswith("답했어요") for pr in here for cid in pr if cid in has):
                continue
            outcomes = []
            for ans in ("YES", "NO"):
                trial = Case(case.symptoms, case.absent, case.contact_with_sick, case.meals, {**case.answers, answer_key(q["id"], mk): ans})
                outcomes.append(here - _pairs_on(trial, kb, mk))
            union = outcomes[0] | outcomes[1]
            if not union:
                continue  # 어느 답으로도 구분이 바뀌지 않는 질문은 하지 않음
            score = (min(len(o) for o in outcomes), max(len(o) for o in outcomes), -qi)
            if best is None or score > best[4]:
                best = (q, mk, union, qi, score)
    if best is None:
        return None
    q, mk, sep, _, _ = best
    names = {c["id"]: c["name"] for c in result["causes"]}
    has = _has(q)
    split = [p for p in pairs if p["meal"] == mk and tuple(p["pair"]) in sep]
    return {"id": q["id"], "text": q["text"], "target": mk, "target_name": meals[mk].name, "scope": "MEAL",
            "options": [["YES", "네"], ["NO", "아니요"], ["DK", "모르겠어요"], ["SKIP", "건너뛰기"]],
            "separates": sorted({names[x] for p in split for x in p["pair"] if x in has}),
            "from": sorted({names[x] for p in split for x in p["pair"] if x not in has}),
            "pairs": [list(p["names"]) for p in split], "policy": "PAIR_GREEDY_WORST_ANSWER",
            "why": f"'{meals[mk].name}'에 대한 질문이에요. 답에 따라 지금 기록으로 구분되지 않는 원인 {len(split)}쌍의 발생 조건 상태가 달라질 수 있어요. 원인을 정하는 질문이 아니에요."}


def next_question_fixed(case: Case, result: dict, red_flag: bool) -> dict | None:
    """비교용 고정 순서 정책: 위험 신호가 없으면 QUESTIONS 순서대로 아직 답하지 않은 질문(첫 식사 대상)."""
    if red_flag or not case.meals:
        return None
    mk = case.meals[0].key
    for q in QUESTIONS:
        if case.answer(q["id"], mk) is None:
            return {"id": q["id"], "text": q["text"], "target": mk, "policy": "FIXED"}
    return None


def unresolved_pairs(case: Case, result: dict) -> list[list[str]]:
    """남은 질문으로도 가를 수 없는(두 원인에 같은 조건만 있거나 조건 질문이 없는) 쌍."""
    M = mech()["by_id"]
    out = []
    for p in confusable_pairs(case, result):
        a, b = p["pair"]
        ca = {x["code"] for x in M[a]["conditions"]}
        cb = {x["code"] for x in M[b]["conditions"]}
        qs = [q for q in QUESTIONS if (q["cond"] in ca) != (q["cond"] in cb) and case.answer(q["id"], p["meal"]) is None]
        if not qs:
            out.append(list(p["names"]))
    return out


@lru_cache(maxsize=1)
def _cautions_kb() -> dict:
    return json.loads((Path(__file__).resolve().parent.parent / "data" / "consumer_cause_cautions_qa04.json").read_text(encoding="utf-8"))


# FINAL-IMPROVEMENT: 원인별 주의는 분석 근거가 있을 때만(이전: 비교 원인 11종 + 참고 원인 전체를 넣어 항상 3종 표시).
# 노로 = 그 원인 후보 등급이 '조건 맞음'·'일부 특징'. 장출혈성대장균 = 같은 조건 또는 혈변 기록(합병증 주의가 필요한 증상).
# 리스테리아(침습형)는 분석 범위(10일) 밖 참고 원인이라 이 결과로 정해지지 않음 — 고위험군 안내는 공통 안내가 맡는다.
CAUSE_CAUTION_TIERS = ("SPECIFIC", "GENERAL")
COMMON_CAUTIONS = [
    {"cause": "COMMON", "name": "공통 안내", "kind": "SPREAD",
     "text_ko": "설사·구토가 있는 동안에는 화장실을 쓴 뒤와 음식을 만들기 전에 손을 꼼꼼히 씻으세요. 대변·구토물의 균이 손을 통해 음식으로 옮을 수 있어요.",
     "text": "Microbes present in the stool or vomit of people who are infected can also spread to food ... especially if they don't wash their hands thoroughly after using the bathroom ... and before preparing foods and drinks.",
     "page": None, "org": "NIDDK", "title": "Symptoms & Causes of Food Poisoning", "date": "2019-06", "url": "https://www.niddk.nih.gov/health-information/digestive-diseases/food-poisoning/symptoms-causes",
     "reason": "원인과 관계없이 늘 필요한 안내예요."},
    {"cause": "COMMON", "name": "공통 안내", "kind": "SEE_DOCTOR",
     "text_ko": "배나 항문이 심하게 아프거나 검은 변·피 섞인 변이 나오면 식중독이 아닌 다른 문제일 수도 있어요. 65세 이상·임신 중·면역이 약하거나 다른 질환이 있으면 증상이 있을 때 바로 진료를 받으세요.",
     "text": "The symptoms listed below may suggest ... a serious health problem other than food poisoning ... severe pain in the abdomen or rectum ... Older adults, pregnant women, and adults with a weakened immune system or another health condition should also see a doctor right away.",
     "page": None, "org": "NIDDK", "title": "Symptoms & Causes of Food Poisoning", "date": "2019-06", "url": "https://www.niddk.nih.gov/health-information/digestive-diseases/food-poisoning/symptoms-causes",
     "reason": "원인과 관계없이 늘 필요한 안내예요."},
]


def cautions_for(meals: list[dict], symptoms: list[str] | tuple[str, ...]) -> list[dict]:
    """분석 결과(symptom_overview.meal_results 의 candidates)와 증상으로 원인별 주의를 고른다 + 공통 안내. 원인 확정 아님."""
    tiers: dict[str, set] = {}
    for m in meals:
        for c in m.get("candidates") or []:
            tiers.setdefault(c["cause_id"], set()).add(c.get("tier"))
    why: dict[str, str] = {}
    for cid in ("NOROVIRUS", "EHEC"):
        hit = tiers.get(cid, set()) & set(CAUSE_CAUTION_TIERS)
        if hit:
            why[cid] = "기록한 음식·증상이 이 원인의 공식 발생 특징과 " + ("조건까지 맞아요" if "SPECIFIC" in hit else "일부 겹쳐요") + " — 원인이 정해진 것은 아니에요."
    if "BLOODY_STOOL" in (symptoms or ()) and "EHEC" not in why:
        why["EHEC"] = "피 섞인 변을 기록해서 보여 드려요 — 원인이 정해진 것은 아니에요."
    out = []
    for c in cause_cautions(list(why)):
        c["reason"] = why[c["cause"]]
        out.append(c)
    return out + [dict(x) for x in COMMON_CAUTIONS]


def cause_cautions(cause_ids: list[str]) -> list[dict]:
    """QA-04: 비교·참고 원인 후보에 대한 소비자용 공식 일반 주의(전파 예방·합병증 위험 신호·고위험군). 치료 지시 없음, 원인 확정 아님.
    공식 근거가 있는 원인만 — 근거 없는 원인에 서로 다른 안내를 만들지 않는다(공통 안내는 care_plan·위험 신호가 맡음)."""
    kb = _cautions_kb()
    names = {c["id"]: c["cause_ko"] for c in mech()["causes"]}
    out = []
    for cid in dict.fromkeys(cause_ids):
        for q in kb["cautions"].get(cid, []):
            src = kb["sources"][q["src"]]
            out.append({"cause": cid, "name": names.get(cid, cid), "kind": q["kind"], "text_ko": q["text_ko"], "text": q["text"],
                        "page": q.get("page"), "org": src["org"], "title": src["title"], "date": src["date"], "url": src["url"]})
    return out

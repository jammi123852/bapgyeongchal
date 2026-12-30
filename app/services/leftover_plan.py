"""QA-01: 남은 음식 '언제 다시 먹을 예정인가요?'(선택) → 보관 방법 안내. 읽기 전용 계산이며 아무것도 저장하지 않는다.

- 예정 기간은 실제 섭취·실제 보관 기록이 아니다. DB 에 남기지 않으므로 배 아파요(섭취 시점 역추적) 입력에 섞일 수 없다.
- 냉장 권장 기간: 매핑된 FoodKeeper 품목의 냉장 범위가 있으면 그것, 없고 남은 음식 지침(LEFTOVER_DAYS)이 붙은 조리 음식이면
  CDC·FSIS '남은 음식 3~4일'(미국 일반 권고). 둘 다 없으면 기간을 만들지 않는다.
- 냉동: 냉동 기간은 품질 기준(FREEZER_QUALITY). 조리·복합 음식(냉채 제외)만 '냉동 검토'를 안내하고(기존 storage_m6 의 FREEZE 행동과 같은 조건),
  그 밖은 '냉동 가능 여부를 공식 자료로 확인하지 못했어요'.
- 이미 기록된 보관 이력이 먹지 않기 권고(공통 정책 BLOCKED)면 보관 방법을 안내하지 않는다(냉장·냉동·재가열로 안전해지지 않음).
  안전 관련 정보가 부족하면(E) 보관 방법을 확정하지 않는다.
- 온도 입력을 요구하지 않고, 균 수·확률을 계산하지 않는다.
"""
from __future__ import annotations

from datetime import datetime

from app.services import storage_m6 as S

PLAN_DAYS = {"TODAY": 0, "TOMORROW": 1, "IN_2": 2, "IN_3_4": 4, "IN_5_PLUS": 5, "UNKNOWN": None}
PLAN_LABEL = {"TODAY": "오늘", "TOMORROW": "내일", "IN_2": "모레", "IN_3_4": "3~4일 뒤", "IN_5_PLUS": "5일 이상 뒤", "UNKNOWN": "모름"}
BLOCK_CATS = {"C", "D", "F"}  # 공식 권장 기간 지남·보관 권고 위반·회수 (food_policy.BLOCKED 와 같은 등급)


def fridge_window(entry: dict | None) -> dict | None:
    """(최소일, 최대일, 근거). 없으면 None."""
    if not entry:
        return None
    if entry.get("foodkeeper_ids"):
        r = S.fk_range(entry, ["FRIDGE", "DOP_FRIDGE"])
        if r["min_h"] is not None and r["max_h"] is not None:
            general = entry.get("id") == "GENERIC_LEFTOVER"
            basis = "FoodKeeper(미국) 남은 음식 일반 기준 — 이 음식만의 기준은 아니에요" if general else "FoodKeeper(미국) 냉장 권장 기간"
            return {"min_d": r["min_h"] / 24, "max_d": r["max_h"] / 24, "basis": basis, "rules": ["FRIDGE_LIMIT_MEANING"], "general": general}
    if "LEFTOVER_DAYS" in entry.get("guidance", []) and entry.get("state") in ("COOKED", "COMPOSITE"):
        return {"min_d": 3.0, "max_d": 4.0, "basis": "미국 CDC·FSIS 남은 음식 3~4일(국내 원문에서 일수는 확인하지 못했어요)",
                "rules": ["LEFTOVER_DAYS"]}
    return None


def freezer_info(entry: dict | None) -> dict:
    if not entry or entry.get("cold_dish") or entry.get("state") not in ("COOKED", "COMPOSITE"):
        return {"known": False, "text": "냉동 가능 여부를 공식 자료로 확인하지 못했어요."}
    q = S.fk_range(entry, ["DOP_FREEZER", "FREEZER"]) if entry.get("foodkeeper_ids") else {"max_h": None}
    months = f" (품질 유지 약 {round(q['max_h'] / 24 / 30)}개월)" if q.get("max_h") else ""
    return {"known": True, "text": f"냉동 기간은 맛·식감 기준이에요{months}. 이미 상한 음식이 냉동으로 안전해지지는 않아요.", "rules": ["FREEZER_QUALITY"]}


def _fmt_days(x: float) -> str:
    return f"{x:g}"


def advise(name: str, plan: str, *, elapsed_days: float = 0.0, start_known: bool = True,
           history_overall: str | None = None, history_blocked: bool = False) -> dict:
    """plan: PLAN_DAYS 키. elapsed_days: 조리를 마친 뒤 이미 지난 날 수(모르면 0 + start_known=False).
    history_overall: 이미 있는 보관 기록의 공통 판정 등급(storage_m6 overall). 저장하지 않는다."""
    if plan not in PLAN_DAYS:
        raise ValueError("plan")
    entry = S.match_food(name, cooked=True)
    # QA-01: 조리한 남은 음식인데 이름 속 재료로 발효식품·원재료 항목이 잡히면(예: '김치라면' → 김치 180~360일) 그 기간을 쓰지 않고
    # 남은 음식 일반 기준으로 안내한다. 조리 음식 항목이지만 냉장 일수가 없는 경우(예: 토스트)도 같은 일반 기준(표시함).
    # 주의: 기존 storage_m6.match_food 자체는 바꾸지 않았다(EXP-FINAL-01 동결 대상) — 남은 음식 보관 판정에는 같은 문제가 남아 있음.
    general_note = ""
    # QA-02: match_food 가 조리 기록이면 재료·제품 항목 대신 남은 음식 일반 지침을 돌려준다 → 그 사실을 화면에 표시(아래 QA-01 분기는 그대로 둠)
    if entry is S.GENERIC_LEFTOVER:
        general_note = f"‘{name}’만의 공식 냉장 기준이 없어 남은 음식 일반 기준으로 안내해요."
    if entry is not None and entry.get("state") not in ("COOKED", "COMPOSITE"):
        general_note = f"‘{name}’은(는) 조리한 음식이라 재료({entry['id']}) 기준 대신 남은 음식 일반 기준으로 안내해요."
        entry = S.GENERIC_LEFTOVER
    win = fridge_window(entry)
    if win is None and entry is not None and entry.get("state") in ("COOKED", "COMPOSITE") and entry is not S.GENERIC_LEFTOVER:
        win = fridge_window(S.GENERIC_LEFTOVER)
        general_note = "이 음식만의 냉장 일수가 없어 남은 음식 일반 기준으로 안내해요."
    fz = freezer_info(entry)
    days = PLAN_DAYS[plan]
    base = {"plan": plan, "plan_label": PLAN_LABEL[plan], "food_id": entry["id"] if entry else None,
            "fridge_window": None if win is None else {"min_days": win["min_d"], "max_days": win["max_d"], "basis": win["basis"]},
            "freezer": fz["text"], "stored": False, "general_note": general_note or None,
            "notice": "예정일은 기록하지 않아요. 실제로 넣은 곳은 아래에서 직접 골라 주세요."}
    if history_blocked or (history_overall in BLOCK_CATS):
        return {**base, "state": "BLOCKED", "recommend": None,
                "text": "지금까지 기록으로는 먹지 않는 것을 권하는 음식이에요. 냉장·냉동하거나 다시 데워도 안전해지지 않을 수 있어 보관 방법을 안내하지 않아요."}
    if history_overall == "E":
        return {**base, "state": "NEED_INFO", "recommend": None,
                "text": "보관 기록이 부족해 보관 방법을 정하지 못했어요. 어디에 언제부터 두었는지 기록하면 다시 안내해요."}
    lead = "실온에 두지 말고 2시간 안에 냉장해 주세요." if days is None or days >= 0 else ""
    if win is None:
        return {**base, "state": "NO_WINDOW", "recommend": "FRIDGE",
                "text": f"추천 보관: 냉장. 이 음식의 냉장 권장 일수는 공식 자료에서 찾지 못했어요. {lead}",
                "limits": "조리 음식은 실온에 오래 두지 말고 5℃ 이하 냉장(식약처) — 일수 기준은 없음"}
    lo, hi = win["min_d"], win["max_d"]
    rng = f"{_fmt_days(lo)}~{_fmt_days(hi)}일" if lo != hi else f"{_fmt_days(hi)}일"
    unsure = "" if start_known else " 요리를 마친 때를 몰라 실제로는 더 오래 지났을 수 있어요."
    left_lo, left_hi = lo - elapsed_days, hi - elapsed_days
    if days is None:
        return {**base, "state": "FRIDGE_PLAN_UNKNOWN", "recommend": "FRIDGE",
                "text": f"추천 보관: 냉장. 냉장 권장 기간은 조리 후 {rng}({win['basis']}).{unsure} 그 안에 못 먹을 것 같으면 냉동을 검토해 주세요." if fz["known"]
                else f"추천 보관: 냉장. 냉장 권장 기간은 조리 후 {rng}({win['basis']}).{unsure}"}
    if days <= left_lo:
        return {**base, "state": "FRIDGE", "recommend": "FRIDGE",
                "text": f"추천 보관: 냉장. 예정일({PLAN_LABEL[plan]})이 냉장 권장 기간(조리 후 {rng}) 안이에요.{unsure} {lead}".strip()}
    if days <= left_hi:
        return {**base, "state": "FRIDGE_EDGE", "recommend": "FRIDGE",
                "text": f"추천 보관: 냉장. 예정일({PLAN_LABEL[plan]})이 냉장 권장 기간(조리 후 {rng}) 끝 무렵이에요. 그 전에 드시거나 냉동을 검토해 주세요.{unsure}"
                if fz["known"] else f"추천 보관: 냉장. 예정일({PLAN_LABEL[plan]})이 냉장 권장 기간(조리 후 {rng}) 끝 무렵이에요. 그 전에 드세요.{unsure}"}
    if fz["known"]:
        return {**base, "state": "FREEZE_CONSIDER", "recommend": "FREEZER",
                "text": f"추천 보관: 냉동 검토. 예정일({PLAN_LABEL[plan]})이 냉장 권장 기간(조리 후 {rng})을 넘을 수 있어요. 지금 음식 상태를 확인하고 냉동해 주세요. {fz['text']}{unsure}"}
    return {**base, "state": "FREEZE_UNKNOWN", "recommend": None,
            "text": f"예정일({PLAN_LABEL[plan]})이 냉장 권장 기간(조리 후 {rng})을 넘을 수 있어요. {fz['text']} 권장 기간 안에 드실 수 있게 계획해 주세요.{unsure}"}


def elapsed_since(cooked_lo: datetime | None, cooked_hi: datetime | None, now: datetime) -> tuple[float, bool]:
    """조리를 마친 뒤 지난 날 수(보수적으로 가장 이른 시각 기준). 시작을 모르면 (가장 늦은 시각 기준, False)."""
    if cooked_lo is not None:
        return max(0.0, (now - cooked_lo).total_seconds() / 86400), True
    if cooked_hi is not None:
        return max(0.0, (now - cooked_hi).total_seconds() / 86400), False
    return 0.0, False

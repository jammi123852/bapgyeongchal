"""QA-03: 식품 처음 등록할 때 보관 방법 안내(읽기 전용 — 아무것도 저장하지 않는다).

- 식품 매칭은 QA-02·QA-03 상태 기반 `storage_m6.match_explain` 그대로(조리 기록 없음 → cooked=False, 개봉 여부 반영).
- 기간은 매핑된 FoodKeeper(미국 USDA FSIS, v128) 품목의 조건별 범위(`storage_m6.fk_range`)만. 없으면 기간을 만들지 않는다.
- 냉동 기간은 품질(맛·식감) 기준으로 따로 표시. '포장 소비기한까지' 같은 특수 표기는 그대로.
- 추천 위치는 기록이 아니다. 실제 보관 위치는 사용자가 고른 값만 저장(기존 등록 흐름 그대로).
- 조리 음식은 등록 단계가 아니라 남은 음식 예정 보관 안내(leftover_plan)가 맡는다 — 같은 match_food·FoodKeeper 를 쓴다.
"""
from __future__ import annotations

from app.services import storage_m6 as S

LOC_KO = {"FRIDGE": "냉장", "FREEZER": "냉동", "PANTRY": "실온(서늘하고 건조한 곳)"}
COND = [("PANTRY", "실온(개봉 전)"), ("FRIDGE", "냉장(개봉 전·구매 후)"), ("FREEZER", "냉동(품질 기준)"),
        ("PANTRY_AFTER_OPENING", "실온(개봉 후)"), ("FRIDGE_AFTER_OPENING", "냉장(개봉 후)"),
        ("DOP_PANTRY", "실온(포장 날짜 이후)"), ("DOP_FRIDGE", "냉장(포장 날짜 이후)"), ("DOP_FREEZER", "냉동(포장 날짜 이후·품질 기준)")]
SPECIAL_KO = {"Package use-by date": "포장에 적힌 기한까지", "Not Recommended": "권장하지 않음", "When Ripe": "익을 때까지", "Indefinitely": "기한 없음(품질 확인)"}
COLD = {"RAW_MEAT", "RAW_SEAFOOD", "DAIRY", "TOFU", "EGG", "COOKED", "COMPOSITE", "RTE", "FERMENTED"}


def _days(h: float | None) -> str:
    if h is None:
        return ""
    d = h / 24
    if d >= 60:
        return f"{round(d / 30)}개월"
    return f"{d:g}일"


def guide(name: str, food_kind: str | None = None, opened: bool = False) -> dict:
    e, basis = S.match_explain(name, food_kind, cooked=False, opened=opened)
    base = {"name": name, "stored": False, "notice": "추천 위치는 기록되지 않아요. 실제로 둔 곳은 아래 '보관'에서 직접 골라 주세요. 제품 포장에 적힌 보관 방법이 우선이에요."}
    if e is None:
        return {**base, "known": False, "basis": basis, "recommend": None, "periods": [], "rules": [],
                "text": "이 이름으로는 공식 보관 기준을 찾지 못했어요. 포장에 적힌 보관 방법을 따라 주세요."}
    periods = []
    have = set()
    for k, label in COND:
        if not e.get("foodkeeper_ids"):
            break
        r = S.fk_range(e, [k])
        if not r["rows"] or r["rows"][0]["cond"] != k:
            continue
        have.add(k)
        if r["min_h"] is not None:
            rng = _days(r["min_h"]) if r["min_h"] == r["max_h"] else f"{_days(r['min_h'])}~{_days(r['max_h'])}"
            periods.append({"cond": k, "label": label, "range": rng, "quality_only": "FREEZER" in k, "multi": r["multi"]})
        elif r["special"]:
            periods.append({"cond": k, "label": label, "range": " · ".join(SPECIAL_KO.get(x, x) for x in r["special"]), "quality_only": "FREEZER" in k, "multi": r["multi"]})
    st = e.get("state")
    if st == "FROZEN_PRODUCT":
        rec = "FREEZER"
    elif e.get("id") == "PACKAGED_RICE_SEALED" or st in ("CANNED", "DRY"):
        rec = "PANTRY"
    elif e.get("perishable_2h") or st in COLD:
        rec = "FRIDGE"
    elif "FRIDGE" in have and "PANTRY" not in have:
        rec = "FRIDGE"
    elif "PANTRY" in have and "FRIDGE" not in have:
        rec = "PANTRY"
    else:
        rec = None  # 채소·과일처럼 종류마다 다른 경우 — 정하지 않음
    tips = []
    if e.get("id") == "STERILIZED_SEALED":
        tips.append("멸균 포장 제품이에요. 개봉 전에는 포장에 적힌 보관 방법을 따르고, 개봉 뒤에는 냉장해 포장 표시 기간 안에 드세요.")
    elif st == "CANNED" or e.get("id") == "PACKAGED_RICE_SEALED":
        tips.append("개봉 전 기준이에요. 개봉 뒤 남은 것은 다른 용기에 옮겨 냉장해 주세요(개봉 후 냉장 기간 참고).")
    elif st == "DRY":
        tips.append("습기를 피해 밀폐해서 서늘한 곳에 두세요.")
    if opened and not any(p["cond"].endswith("AFTER_OPENING") for p in periods) and st not in ("CANNED", "DRY"):
        tips.append("개봉 후 보관 기간은 이 공식 자료에서 찾지 못했어요. 포장 표시를 따라 주세요.")
    if any(p["quality_only"] for p in periods):
        tips.append("냉동 기간은 맛·식감 기준이에요. 이미 상한 식품이 냉동으로 안전해지지는 않아요.")
    if rec == "FREEZER":
        tips.append("사 온 뒤 녹지 않게 바로 냉동해 주세요. 녹은 뒤에는 냉장 해동 기준을 따라요.")
    elif e.get("perishable_2h"):
        tips.append("실온에 2시간 넘게 두지 말고 바로 냉장해 주세요.")
    rq = S.rule_quotes(list(e.get("guidance", [])))
    return {**base, "known": True, "basis": basis, "food_id": e["id"], "level_label": e.get("level_label"),
            "recommend": rec, "recommend_label": LOC_KO.get(rec) if rec else None,
            "text": (f"추천 보관: {LOC_KO[rec]}" if rec else "보관 위치는 제품마다 달라요. 포장 표시를 확인해 주세요."),
            "periods": periods, "tips": tips,
            "rules": [{"topic": q["topic"], "source": q["quotes"][0]["org"] + " · " + q["quotes"][0]["title"] if q.get("quotes") else ""} for q in rq][:4],
            "period_source": "FoodKeeper(미국 USDA FSIS) — 국내 기준이 아니며, 포장 표시가 우선이에요." if periods else None}

"""M1.4 — 남은 음식 보관 이력 비교, 개별 섭취 단위, 반복 섭취·식후 상태 기록 현황. (진단 아님)

원칙
- 보관 이력은 공식 일반 권고(app/data/food_storage_rules_v1.json)와 '비교'만 한다. 안전·원인·확률을 말하지 않는다.
  결과: COMPARABLE(권고 조건과 비교 가능, 벗어난 기록 없음) / OUTSIDE(권고 조건에서 벗어난 기록이 있음) /
        INSUFFICIENT(비교에 필요한 정보 부족) / UNKNOWN_STORAGE(보관 상태 확인 안 됨) / NOT_APPLICABLE(적용 대상 아님)
  COMPARABLE 이어도 안전하다는 뜻이 아니고, OUTSIDE 여도 증상의 원인이라는 뜻이 아니다. 원인 순위에 넣지 않는다.
- 기록하지 않은 보관 시각·장소·온도는 만들지 않는다. '누른 시각 이전'으로만 아는 시각은 상한으로만 쓴다.
- 반복 섭취는 개별 섭취 단위로 센다(한 섭취 = 1회). 상태 기록 수와 식사 수를 따로 센다. 같은 이름 ≠ 같은 재료·구매분.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.models import InventoryItem, Leftover, LeftoverEvent, MealCheck, MealFact, MealLog, Recipe, SymptomLog, User, UserAction
from app.services.ingredients import normalize
from app.services.symptom_m11 import EATEN as EATEN_ACTIONS

RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "food_storage_rules_v1.json"
CAT_LABEL = {"COMPARABLE": "공식 권고 조건과 비교 가능한 기록", "OUTSIDE": "공식 권고 조건과 차이가 있는 기록",
             "INSUFFICIENT": "비교에 필요한 정보가 부족한 기록", "UNKNOWN_STORAGE": "보관 상태가 확인되지 않은 기록",
             "NOT_APPLICABLE": "보관 권고를 적용할 대상이 아닌 기록"}
STORAGE_KO = {"FRIDGE": "냉장", "FREEZER": "냉동", "ROOM": "실온", "UNKNOWN": "보관 방법 모름", None: "보관 방법 모름"}
STATE_KO = {"OK": "괜찮았어요", "UNCOMFORTABLE": "불편했어요", "DK": "잘 모르겠어요"}


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def _src(rule_id: str) -> list[dict]:
    r = next(x for x in rules()["rules"] if x["id"] == rule_id)
    out = []
    for q in r["quotes"]:
        s = rules()["sources"][q["src"]]
        out.append({"org": s["org"], "title": s["title"], "date": s["date"], "url": s["url"], "quote": q["text"]})
    return out


# ───────────────────────── 보관 이력 ─────────────────────────

@dataclass
class Check:
    rule: str
    category: str
    text: str


@dataclass
class StorageReview:
    category: str
    label: str
    timeline: list[str]
    checks: list[Check]
    missing: list[str]
    sources: list[dict]
    notice: str = ("공식 자료의 일반 권고와 기록을 비교한 것일 뿐, 이 음식이 안전하다거나 증상의 원인이라는 뜻이 아니에요. "
                   "기록하지 않은 보관 시각·냉장고 온도·가열 온도는 알 수 없어요.")


def _bounds(e: LeftoverEvent) -> tuple[datetime | None, datetime | None]:
    if e.time_basis == "UNKNOWN":
        return None, None
    return e.at_earliest, e.at_latest


def _fmt(t: datetime | None, tz: ZoneInfo) -> str:
    return t.astimezone(tz).strftime("%m/%d %H:%M") if t else "때 모름"


def _dur(h: float) -> str:
    """사람이 읽는 길이: 1시간 미만은 분, 하루 이상은 일."""
    if h < 1:
        return f"{max(int(round(h * 60)), 1)}분"
    if h >= 48:
        return f"{h / 24:.1f}일"
    return f"{h:.1f}시간"


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


LEGACY = "cooked_at"  # 호출한 쪽이 leftovers.cooked_at 을 조리 완료 시각으로 확인한 경우(직접 호출·M1.4 테스트)


def cook_done(db: Session, user_id, cook_ref: str) -> tuple[datetime | None, datetime | None] | None:
    """M1.5: 사용자가 남긴 실제 조리 완료 때(구간). 기록이 없거나 '모름'이면 None."""
    from app.models import CookTime
    ct = db.scalar(sa.select(CookTime).where(CookTime.user_id == user_id, CookTime.cook_ref == cook_ref,
                                             CookTime.superseded_at.is_(None)).order_by(CookTime.created_at.desc()))
    if ct is None or ct.precision == "UNKNOWN" or (ct.done_earliest is None and ct.done_latest is None):
        return None
    return ct.done_earliest, ct.done_latest


def review_storage(lo: Leftover, events: list[LeftoverEvent], eat: LeftoverEvent | None, tz: ZoneInfo,
                   done: tuple[datetime | None, datetime | None] | None | str = LEGACY) -> StorageReview:
    """남은 음식 한 건의 보관 이력(eat 가 있으면 그 섭취 전까지)을 공식 권고와 비교한다.
    done: 실제 조리 완료 때(구간). None = 모름 → 실온 시간·냉장 일수를 계산하지 않고(버튼 시각은 '완료 이후가 아님'의 상한으로만 씀)
    LEGACY = leftovers.cooked_at 을 완료 시각으로 확인했다고 보고 계산."""
    # QA-04: 기록 순서는 시계와 무관한 seq(시계가 몇 초 뒤로 가도 순서 유지). seq 가 없는(메모리 속 임시) 사건은 created_at
    def _ord(e):
        return (e.seq if getattr(e, "seq", None) is not None else 0, e.created_at)
    evs = sorted(events, key=_ord)
    if eat is not None:
        evs = [e for e in evs if _ord(e) <= _ord(eat)]
    pressed = lo.cooked_at
    if done == LEGACY:
        done_lo = done_hi = pressed
    elif done is None:
        done_lo, done_hi = None, None
    else:
        done_lo, done_hi = done[0] or done[1], done[1] or done[0]
    cook_at = done_lo or pressed
    eat_lo, eat_hi = _bounds(eat) if eat is not None else (None, None)
    if done == LEGACY:
        timeline = [f"{_fmt(pressed, tz)} 조리 기록('이 요리 했어요'를 누른 시각 — 실제 조리를 마친 시각과 다를 수 있어요)"]
    elif done_lo is None:
        timeline = [f"{_fmt(pressed, tz)} '이 요리 했어요'를 누름 — 실제로 요리를 마친 때는 기록되지 않았어요"]
    else:
        timeline = [f"{_fmt(done_lo, tz)}{'~' + done_hi.astimezone(tz).strftime('%H:%M') if done_hi and done_hi != done_lo else ''} 요리를 마침(직접 기록)",
                    f"{_fmt(pressed, tz)} '이 요리 했어요'를 누름"]
    stores = [e for e in evs if e.event == "STORE"]
    for e in evs:
        a, b = _bounds(e)
        if e.event == "STORE":
            when = (f"{_fmt(b, tz)} 이전(정확한 때 모름)" if (a is None and b is not None and e.time_basis == "PRESSED")
                    else _fmt(a, tz) + (f"~{b.astimezone(tz).strftime('%H:%M')}" if a and b and a != b else ""))
            timeline.append(f"{when} {STORAGE_KO.get(e.storage)} 보관")
        elif e.event in ("EAT", "EAT_PARTIAL"):
            rh = {"YES": " · 데워 먹음", "NO": " · 데우지 않음", "DK": " · 데웠는지 기억 안 남"}.get(e.reheated or "", "")
            timeline.append(f"{_fmt(a, tz)} {'다시 먹음' if e.event == 'EAT' else '일부 먹음'}{rh}")
        elif e.event in ("DISCARD", "OTHERS_ATE"):
            timeline.append(f"{_fmt(a, tz)} {'버림' if e.event == 'DISCARD' else '다른 사람이 먹음'}")
    checks: list[Check] = []
    missing: list[str] = []
    if not stores or all((s.storage in (None, "UNKNOWN")) for s in stores):
        missing.append("보관 장소(냉장·냉동·실온)가 기록되지 않았어요")
        return StorageReview("UNKNOWN_STORAGE", CAT_LABEL["UNKNOWN_STORAGE"], timeline,
                             [Check("ROOM_2H", "UNKNOWN_STORAGE", "보관 장소가 기록되지 않아 보관 조건을 비교하지 않았어요.")],
                             missing + ["냉장고 실제 온도는 기록되지 않았어요"], _src("ROOM_2H"))

    # ① 조리 후 처음 냉장·냉동까지(실온에 둔 시간)
    first_cold = next((s for s in stores if s.storage in ("FRIDGE", "FREEZER")), None)
    room_first = next((s for s in stores if s.storage == "ROOM"), None)
    if first_cold is not None and (room_first is None or room_first.created_at > first_cold.created_at):
        a, b = _bounds(first_cold)
        if b is None and a is None:
            checks.append(Check("ROOM_2H", "INSUFFICIENT", "보관 시작 시각이 확인되지 않아 조리 후 실온에 둔 시간을 비교하기 어려워요."))
            missing.append("처음 냉장·냉동한 시각")
        elif done_lo is None:
            # 요리를 마친 때를 모름: 마친 때 ≤ 버튼 누른 때이므로 '최소' 실온 시간만 알 수 있다
            least = _hours(pressed, a) if a else None
            if least is not None and least > 2:
                checks.append(Check("ROOM_2H", "OUTSIDE", f"버튼을 누른 뒤에만 {_dur(least)}이 지나서 {STORAGE_KO[first_cold.storage]} 보관했어요. "
                                                          "공식 권고(2시간 안에 냉장)와 차이가 있어 보관 이력을 추가로 확인할 수 있어요."))
            else:
                checks.append(Check("ROOM_2H", "INSUFFICIENT", "요리를 마친 시각이 기록되지 않아 조리 후 실온에 둔 시간을 계산하지 않았어요."))
                missing.append("요리를 마친 시각")
        else:
            upper = _hours(done_lo, b) if b else None
            lower = _hours(done_hi, a) if a else 0.0
            if upper is not None and upper <= 2:
                checks.append(Check("ROOM_2H", "COMPARABLE",
                                    f"조리 기록 뒤 {_dur(upper)} 안에 {STORAGE_KO[first_cold.storage]} 보관한 기록이 있어요(공식 권고 2시간과 비교 가능)."))
            elif lower > 2:
                checks.append(Check("ROOM_2H", "OUTSIDE",
                                    f"기록상 조리 뒤 {_dur(lower)}이 지나서 {STORAGE_KO[first_cold.storage]} 보관했어요. 공식 권고(2시간 안에 냉장)와 "
                                    "차이가 있어 보관 이력을 추가로 확인할 수 있어요."))
            else:
                checks.append(Check("ROOM_2H", "INSUFFICIENT",
                                    f"{STORAGE_KO[first_cold.storage]} 보관한 때가 '조리 뒤 {_dur(upper)} 이전'으로만 기록돼 2시간 안이었는지 알 수 없어요."))
                missing.append("처음 냉장·냉동한 정확한 시각")
    # ② 실온 보관 구간
    for i, s in enumerate(stores):
        if s.storage != "ROOM":
            continue
        a, b = _bounds(s)
        nxt = next((x for x in evs if x.created_at > s.created_at and x.event in ("STORE", "EAT", "EAT_PARTIAL", "DISCARD")), None)
        na, nb = _bounds(nxt) if nxt else (None, None)
        start = a or (done_hi if s is stores[0] else None)
        if start is None or (nxt is None and eat is None):
            checks.append(Check("ROOM_2H", "INSUFFICIENT", "실온에 둔 시작·끝 시각이 확인되지 않아 실온 보관 시간을 비교하기 어려워요."))
            missing.append("실온에 둔 시간")
            continue
        end_lo = na or (eat_lo if nxt is None else None)
        end_hi = nb or (eat_hi if nxt is None else None)
        if end_lo is not None and _hours(start if b is None else b, end_lo) > 2:
            checks.append(Check("ROOM_2H", "OUTSIDE", f"기록된 실온 보관 시간이 {_dur(_hours(start if b is None else b, end_lo))} 이상이에요. "
                                                      "공식 식품 안전 권고(2시간)와 차이가 있어 보관 이력을 추가로 확인할 수 있어요."))
        elif end_hi is not None and _hours(start, end_hi) <= 2:
            checks.append(Check("ROOM_2H", "COMPARABLE", f"실온에 둔 시간이 기록상 {_dur(_hours(start, end_hi))} 이하예요(공식 권고 2시간과 비교 가능)."))
        else:
            checks.append(Check("ROOM_2H", "INSUFFICIENT", "실온에 둔 정확한 시간이 확인되지 않았어요."))
            missing.append("실온에 둔 정확한 시간")
    # ③ 해동
    for prev, cur in zip(stores, stores[1:]):
        if prev.storage == "FREEZER" and cur.storage == "FRIDGE":
            checks.append(Check("THAW", "COMPARABLE", "냉동했던 음식을 냉장실로 옮긴 기록이 있어요(공식 권고의 해동 방법과 비교 가능)."))
        elif prev.storage == "FREEZER" and cur.storage == "ROOM":
            checks.append(Check("THAW", "OUTSIDE", "냉동했던 음식을 실온에 둔 기록이 있어요. 공식 권고는 냉장실·찬물·전자레인지 해동이라 "
                                                   "보관 이력을 추가로 확인할 수 있어요."))
    # ④ 냉장 기간(미국 CDC 3~4일)
    if eat is not None and eat_lo is not None:
        has_freezer = any(s.storage == "FREEZER" for s in stores)
        if not has_freezer and all(s.storage == "FRIDGE" for s in stores) and done_lo is None:
            least = _hours(pressed, eat_lo) / 24
            if least > 4:
                checks.append(Check("FRIDGE_DAYS", "OUTSIDE", f"버튼을 누른 뒤에만 {least:.1f}일 지나 다시 먹은 기록이에요. 미국 CDC 권고(남은 음식 3~4일 안)와 "
                                                             "차이가 있어 보관 이력을 추가로 확인할 수 있어요. 국내 공식 기준 일수는 확인하지 못했어요."))
            else:
                checks.append(Check("FRIDGE_DAYS", "INSUFFICIENT", "요리를 마친 시각이 기록되지 않아 냉장 보관 일수를 계산하지 않았어요."))
        elif not has_freezer and all(s.storage == "FRIDGE" for s in stores):
            days = _hours(done_lo, eat_lo) / 24
            if days > 4:
                checks.append(Check("FRIDGE_DAYS", "OUTSIDE", f"조리 기록 뒤 {days:.1f}일 지나 다시 먹은 기록이에요. 미국 CDC 권고(남은 음식 3~4일 안)와 "
                                                             "차이가 있어 보관 이력을 추가로 확인할 수 있어요. 국내 공식 기준 일수는 확인하지 못했어요."))
            else:
                checks.append(Check("FRIDGE_DAYS", "COMPARABLE", f"조리 기록 뒤 {days:.1f}일 안에 다시 먹은 기록이에요(미국 CDC 3~4일 권고와 비교 가능, "
                                                                "국내 공식 기준 일수는 확인 못 함)."))
        elif has_freezer:
            checks.append(Check("FRIDGE_DAYS", "INSUFFICIENT", "냉동·냉장 기간이 섞여 있어 냉장 보관 일수는 계산하지 않았어요."))
    elif eat is not None:
        missing.append("다시 먹은 시각")
    # ⑤ 재가열
    if eat is not None:
        if eat.reheated == "YES":
            checks.append(Check("REHEAT", "INSUFFICIENT", "재가열 여부는 기록되어 있지만 실제 가열 온도와 시간은 확인되지 않았어요 "
                                                         "(식약처 75℃ 이상·예전 자료 70℃ 3분 이상, 미국 CDC 165°F 이상 권고)."))
        elif eat.reheated == "NO":
            checks.append(Check("REHEAT", "INSUFFICIENT", "데우지 않았다고 기록했어요. 다시 데워 먹는 음식이었는지는 기록으로 알 수 없어요."))
        else:
            missing.append("데워 먹었는지")
    missing.append("냉장고 실제 온도(식약처 5℃ 이하, 미국 40°F 이하 권고)는 기록되지 않았어요")
    cats = {c.category for c in checks}
    cat = ("OUTSIDE" if "OUTSIDE" in cats else "INSUFFICIENT" if "INSUFFICIENT" in cats
           else "COMPARABLE" if "COMPARABLE" in cats else "INSUFFICIENT")
    used = sorted({c.rule for c in checks} | {"FRIDGE_TEMP"})
    return StorageReview(cat, CAT_LABEL[cat], timeline, checks, list(dict.fromkeys(missing)), [s for r in used for s in _src(r)])


# ───────────────────────── 개별 섭취 단위 ─────────────────────────

@dataclass
class Ingr:
    name: str
    basis: str  # ACTUAL(냉장고에서 고른 실제 재료) / RECORDED(사용자가 적은 재료) / PLANNED(레시피에만 있음 — 실제 사용 확인 안 됨)
    unit_id: str | None = None  # 구매 단위(냉장고 재고) id


@dataclass
class Unit:
    key: str  # cookfact:<섭취 기록 id> / cook:<조리 ref>(섭취 확인 안 됨) / fridge:<action id> / meal:<meal id>
    kind: str
    name: str
    lo: datetime | None
    hi: datetime | None
    confirmed: bool  # 실제 섭취가 확인됨(먹었다고 기록)
    cook_ref: str | None = None
    ingredients: list[Ingr] = field(default_factory=list)
    leftover_id: str | None = None
    leftover_event_id: str | None = None
    origin: str | None = None
    purpose: str | None = None


def intake_units(db: Session, user: User, since: datetime | None = None) -> list[Unit]:
    """기존 기록을 읽기만 해서 개별 섭취 단위 목록을 만든다(같은 이름이라도 섭취마다 다른 단위)."""
    since = since or datetime.now(UTC) - timedelta(days=60)
    out: list[Unit] = []
    rows = db.execute(sa.select(UserAction, InventoryItem).join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
                      .where(UserAction.user_id == user.id, UserAction.undone_at.is_(None), UserAction.created_at >= since,
                             UserAction.action_type.in_(EATEN_ACTIONS))
                      .order_by(UserAction.seq)).all()
    sessions: dict[tuple, list] = {}
    for a, item in rows:
        if a.recipe_id is None:
            if True:
                out.append(Unit(f"fridge:{a.id}", "fridge", item.custom_name, a.created_at, a.created_at, True,
                                ingredients=[Ingr(item.custom_name, "ACTUAL", str(item.id))]))
        else:
            sessions.setdefault((a.recipe_id, a.created_at), []).append((a, item))
    recipes = {r.id: r for r in db.scalars(sa.select(Recipe).where(Recipe.id.in_({k[0] for k in sessions})))} if sessions else {}
    facts = list(db.scalars(sa.select(MealFact).where(MealFact.user_id == user.id, MealFact.record_kind == "cook",
                                                      MealFact.fact_type == "INTAKE", MealFact.superseded_at.is_(None))))
    by_ref: dict[str, list[MealFact]] = defaultdict(list)
    for f in facts:
        by_ref[f.record_ref].append(f)
    lev = {str(e.intake_fact_id): e for e in db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.user_id == user.id,
                                                                                         LeftoverEvent.intake_fact_id.is_not(None)))}
    for (rid, at), members in sessions.items():
        first = members[0][0]
        ref = str(first.id)
        recipe = recipes.get(rid)
        used = [Ingr(item.custom_name, "ACTUAL", str(item.id)) for _, item in members]
        un = {normalize(i.name) for i in used}
        planned = []
        for ing in (recipe.ingredients if recipe else []) or []:
            nm = ing.get("name") if isinstance(ing, dict) else str(ing)
            if nm and not any(normalize(nm) in u or u in normalize(nm) for u in un):
                planned.append(Ingr(nm, "PLANNED"))
        name = recipe.name if recipe else "요리"
        eaten = [f for f in by_ref.get(ref, []) if f.status in ("EATEN", "PARTIAL")]
        if not eaten:
            out.append(Unit(f"cook:{ref}", "cook", name, at, None, False, cook_ref=ref, ingredients=used + planned))
        for f in eaten:
            e = lev.get(str(f.id))
            out.append(Unit(f"cookfact:{f.id}", "cook", name, f.eaten_earliest, f.eaten_latest, True, cook_ref=ref,
                            ingredients=used + planned, leftover_id=str(e.leftover_id) if e else None,
                            leftover_event_id=str(e.id) if e else None, origin="LEFTOVER" if e else "HOME", purpose=f.purpose))
    for m in db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id, MealLog.eaten_at >= since)):
        lo, hi = (None, None) if m.eaten_precision == "UNKNOWN" else (m.eaten_at, m.eaten_latest or m.eaten_at)
        out.append(Unit(f"meal:{m.id}", "meal", m.name, lo, hi, True,
                        ingredients=[Ingr(x, "RECORDED") for x in (m.main_ingredients or [])], origin=m.origin, purpose=m.purpose))
    return sorted(out, key=lambda u: (u.lo or u.hi or datetime.min.replace(tzinfo=UTC)))


# ───────────────────────── 반복 섭취·식후 상태 현황 ─────────────────────────

def checks_by_unit(db: Session, user: User) -> dict[str, list[MealCheck]]:
    out: dict[str, list[MealCheck]] = defaultdict(list)
    for c in db.scalars(sa.select(MealCheck).where(MealCheck.user_id == user.id).order_by(MealCheck.observed_at)):
        out[c.intake_key].append(c)
    return out


def _tally(units: list[Unit], checks: dict[str, list[MealCheck]] | None, tz: ZoneInfo) -> dict:
    n = len(units)
    d = {"intakes": n, "confirmed": sum(u.confirmed for u in units)}
    ts = [u.lo or u.hi for u in units if (u.lo or u.hi)]
    d["period"] = (f"{min(ts).astimezone(tz).strftime('%m/%d')}~{max(ts).astimezone(tz).strftime('%m/%d')}" if ts else "기간 모름")
    if checks is None:
        d["checks"] = None
        return d
    with_check = ok = unc = dk = mixed = events = 0
    rows = []
    for u in units:
        cs = checks.get(u.key, [])
        events += len(cs)
        states = {c.state for c in cs}
        if cs:
            with_check += 1
        if "OK" in states and "UNCOMFORTABLE" in states:
            mixed += 1
        elif "UNCOMFORTABLE" in states:
            unc += 1
        elif "OK" in states:
            ok += 1
        elif "DK" in states:
            dk += 1
        rows.append({"key": u.key, "name": u.name, "eaten": _fmt(u.lo, tz) if u.lo else "때 모름",
                     "checks": [{"state": STATE_KO[c.state], "observed": _fmt(c.observed_at, tz),
                                 "after_hours": round(_hours(u.hi or u.lo, c.observed_at), 1) if (u.hi or u.lo) else None,
                                 "symptom_linked": c.symptom_id is not None} for c in cs]})
    d["checks"] = {"meals_with_check": with_check, "ok_only": ok, "uncomfortable_only": unc, "both_ok_and_uncomfortable": mixed,
                   "dk_only": dk, "no_check": n - with_check, "check_events": events, "rows": rows}
    return d


def repeat_summary(units: list[Unit], target: Unit, checks: dict[str, list[MealCheck]] | None, tz: ZoneInfo) -> dict:
    """target 과 같은 음식 이름 / 같은 종류 재료(실제 사용) / 같은 구매 단위 / 같은 조리분으로 기록된 섭취 현황.
    단순 기록 횟수일 뿐 발병률·위험률이 아니다."""
    others = [u for u in units if u.confirmed]
    nm = normalize(target.name)
    levels = []
    same_name = [u for u in others if normalize(u.name) == nm]
    levels.append({"level": "NAME", "label": f"'{target.name}' 이름이 같은 식사", "basis": "이름만 같아요 — 재료·구매분이 같은지는 확인되지 않았어요",
                   **_tally(same_name, checks, tz)})
    for ing in [i for i in target.ingredients if i.basis in ("ACTUAL", "RECORDED")][:4]:
        k = normalize(ing.name)
        if not k:
            continue
        actual = [u for u in others if any(normalize(i.name) == k and i.basis in ("ACTUAL", "RECORDED") for i in u.ingredients)]
        planned = [u for u in others if u not in actual and any(normalize(i.name) == k and i.basis == "PLANNED" for i in u.ingredients)]
        levels.append({"level": "INGREDIENT", "label": f"'{ing.name}'이(가) 실제로 들어간 것으로 기록된 식사",
                       "basis": "냉장고에서 고른 재료·직접 적은 재료만 셌어요", "planned_only_intakes": len(planned),
                       "planned_note": f"레시피에만 '{ing.name}'이(가) 있고 실제 사용이 확인되지 않은 식사 {len(planned)}회는 따로 둬요",
                       **_tally(actual, checks, tz)})
        if ing.unit_id:
            same_unit = [u for u in others if any(i.unit_id == ing.unit_id for i in u.ingredients)]
            levels.append({"level": "PURCHASE", "label": f"같은 구매분 '{ing.name}'을(를) 쓴 식사", "unit_id": ing.unit_id,
                           "basis": "'이 요리 했어요'·'먹음'에서 고른 같은 냉장고 재고만 셌어요", **_tally(same_unit, checks, tz)})
    if target.cook_ref:
        batch = [u for u in others if u.cook_ref == target.cook_ref]
        levels.append({"level": "BATCH", "label": f"같은 조리분 '{target.name}'을(를) 먹은 기록", "basis": "같은 '이 요리 했어요' 기록에서 나온 섭취",
                       **_tally(batch, checks, tz)})
    return {"target": target.key, "name": target.name, "levels": levels,
            "notice": "기록한 횟수를 모아 보여 줄 뿐이에요. 원인·발병률·알레르기·먹어도 되는지 판단이 아니에요. "
                      "상태를 기록하지 않은 식사와 재료가 확인되지 않은 식사가 있어요. '괜찮았어요'는 그 시점의 기록이고, 이후 증상이 생길 수 있어요."}

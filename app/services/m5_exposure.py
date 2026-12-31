"""M5 — 개인 시계열 식품 노출 역추적 (한 사람의 여러 식사·증상 기록에서 공통 음식·재료·구매분·조리분 확인). 진단 아님.

기존 M1.4 섭취 단위(`m14_history.intake_units`)와 식후 상태(`meal_checks`)를 그대로 읽고, 기록을 바꾸지 않는다.
네 가지 수준을 섞지 않는다.
  DISH     같은 음식 이름(재료·구매분이 같다는 뜻 아님)
  KIND     같은 종류 식재료(구매분은 다를 수 있음 — 계란 E001·E002 는 같은 KIND, 다른 PURCHASE)
  PURCHASE 같은 구매 단위(냉장고 재고 id) — '이 요리 했어요'·'먹음'에서 고른 재고만
  BATCH    같은 조리분('이 요리 했어요' 한 번) — 같은 음식 이름이라도 다른 조리면 다른 BATCH
재료 근거: ACTUAL(냉장고에서 고른 실제 재료) / CONFIRMED(사용자가 확인한 재료) / RECORDED(직접 적은 재료) — 강한 근거.
           PLANNED(레시피에만 있음) / NAME(음식 이름으로만 짐작) — 약한 근거: 노출 횟수에 넣지 않고 '연결 불확실'로만 센다.
증상 사건: 사용자가 답한 관계(episode_relation)만으로 묶는다. 답이 없고 앞 10일 안에 다른 증상 기록이 있으면 '관계 미확인'으로 두고
           독립 사건 수를 확정하지 않는다. 같은 사건에 식사가 여러 개 연결돼도 사건은 한 번만 센다.
모든 숫자는 기록 횟수다. 발병률·원인 확률·알레르기 판단이 아니다. 기존 M0~M4 순위에 가중치로 넣지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.ingredients import is_pantry, normalize

STRONG = ("ACTUAL", "CONFIRMED", "RECORDED")
WEAK = ("PLANNED", "NAME")
BASIS_KO = {"ACTUAL": "실제 사용(냉장고 재료)", "CONFIRMED": "사용자 확인", "RECORDED": "직접 적은 재료",
            "PLANNED": "레시피 예상 재료(사용 확인 안 됨)", "NAME": "음식 이름으로만 짐작(확인 안 됨)"}
LEVEL_KO = {"DISH": "같은 음식 이름", "KIND": "같은 종류 식재료", "PURCHASE": "같은 구매분", "BATCH": "같은 조리분"}
RELATION_KO = {"NEW": "새로운 증상", "CONTINUING": "이전 증상이 계속됨", "WORSENED": "이전 증상이 심해짐", "IMPROVED": "이전 증상이 나아지는 중",
               "RECURRED": "괜찮아졌다가 다시 불편해짐", "UNKNOWN": "이전 증상과 같은지 모름"}
SAME_EPISODE = ("CONTINUING", "WORSENED", "IMPROVED")
LOOKBACK = timedelta(days=10)  # 앞 증상 기록과의 관계를 따져 볼 범위(공식 잠복기 분석 범위 최댓값과 같은 10일)
FREQUENT_SHARE = 0.6
FREQUENT_MIN = 5


# ───────────────────────── 입력(순수 데이터) ─────────────────────────

@dataclass
class Ing:
    name: str
    basis: str
    unit_id: str | None = None


@dataclass
class Intake:
    key: str
    name: str
    lo: datetime | None
    hi: datetime | None
    cook_ref: str | None = None
    ingredients: list[Ing] = field(default_factory=list)
    leftover: bool = False  # 남은 음식을 다시 먹은 섭취
    # M6: 사용자가 '재료를 모두 적었어요'라고 확인한 경우만 True. 일부 재료만 기록된 식사에서 다른 재료를 '안 들어감'으로 보지 않는다.
    ingredients_complete: bool = False


@dataclass
class Log:
    id: str
    onset: datetime  # 시작 시각(구간이면 끝 — M1.4 와 같은 기준)
    relation: str | None = None
    prev_id: str | None = None
    ongoing: bool | None = None
    onset_lo: datetime | None = None  # M6: 대략적인 시작이면 가장 이른 때(없으면 onset 과 같음) — 시간 비교에 범위 전체를 쓴다


@dataclass
class Check:
    intake_key: str
    state: str  # OK / UNCOMFORTABLE / DK
    observed_at: datetime


# ───────────────────────── 증상 사건 ─────────────────────────

@dataclass
class Episode:
    id: str  # 첫 기록 id
    log_ids: list[str]
    onset: datetime  # 첫 기록 시작(범위면 끝)
    status: str  # CONFIRMED(독립 사건으로 확인) / UNCERTAIN(앞 기록과의 관계 모름)
    basis: str
    relations: list[str]
    recurrence_of: str | None = None  # RECURRED 면 앞 사건 id(다른 사건으로 세되 표시)
    onset_lo: datetime | None = None


def build_episodes(logs: list[Log]) -> list[Episode]:
    eps: list[Episode] = []
    of_log: dict[str, Episode] = {}
    for lg in sorted(logs, key=lambda x: x.onset):
        prior = [x for x in eps if x.onset <= lg.onset]
        recent = [l for l in logs if l.id != lg.id and lg.onset - LOOKBACK <= l.onset <= lg.onset]
        if lg.relation in SAME_EPISODE:
            host = of_log.get(lg.prev_id or "") or (max(prior, key=lambda e: e.onset) if prior else None)
            if host is not None:
                host.log_ids.append(lg.id)
                host.relations.append(lg.relation)
                of_log[lg.id] = host
                continue
            e = Episode(lg.id, [lg.id], lg.onset, "UNCERTAIN", "'계속'이라고 답했지만 앞 증상 기록이 없어요", [lg.relation])
        elif lg.relation == "NEW":
            e = Episode(lg.id, [lg.id], lg.onset, "CONFIRMED", "새로운 증상이라고 답했어요", ["NEW"])
        elif lg.relation == "RECURRED":
            prev = of_log.get(lg.prev_id or "") or (max(prior, key=lambda x: x.onset) if prior else None)
            e = Episode(lg.id, [lg.id], lg.onset, "CONFIRMED", "괜찮아졌다가 다시 불편해졌다고 답했어요", ["RECURRED"],
                        recurrence_of=prev.id if prev else None)
        elif not recent:
            # M6: 앞 기록이 없다는 것만으로 독립 사건을 확정하지 않는다(기록하지 않은 앞 증상이 있을 수 있음)
            e = Episode(lg.id, [lg.id], lg.onset, "UNCERTAIN", "앞 10일 안에 다른 증상 기록은 없지만, 새로운 증상인지 답하지 않았어요",
                        [lg.relation or "NONE"])
        else:
            e = Episode(lg.id, [lg.id], lg.onset, "UNCERTAIN",
                        "앞 10일 안에 다른 증상 기록이 있고, 같은 증상인지 답하지 않았어요" if lg.relation is None
                        else "이전 증상과 같은지 모른다고 답했어요", [lg.relation or "NONE"])
        e.onset_lo = lg.onset_lo or lg.onset
        eps.append(e)
        of_log[lg.id] = e
    return eps


def needs_episode_question(log: Log, logs: list[Log]) -> bool:
    """앞 10일 안에 다른 증상 기록이 있고 아직 답하지 않았을 때만 묻는다(모든 기록마다 묻지 않음)."""
    if log.relation is not None:
        return False
    return any(l.id != log.id and log.onset - LOOKBACK <= l.onset <= log.onset for l in logs)


# ───────────────────────── 시간 비교 ─────────────────────────

def comparable(intake: Intake, ep: Episode, min_h: float, max_h: float) -> str:
    """IN(공식 잠복기 분석 범위와 겹침) / AFTER(증상 시작 뒤에 먹음 — 연결 안 함) / TOO_CLOSE(가장 짧은 잠복 시간보다 가까움) /
    OUT(범위보다 이전) / UNKNOWN(먹은 때 모름)."""
    if intake.lo is None and intake.hi is None:
        return "UNKNOWN"
    lo = intake.lo or intake.hi
    hi = intake.hi or intake.lo
    o_lo, o_hi = (ep.onset_lo or ep.onset), ep.onset  # M6: 증상 시작 가능 범위 전체
    w_lo, w_hi = o_lo - timedelta(hours=max_h), o_hi - timedelta(hours=min_h)
    if lo > o_hi:
        return "AFTER"
    if hi < w_lo:
        return "OUT"
    if lo > w_hi:
        return "TOO_CLOSE"  # 증상 직전(공식 자료의 가장 짧은 잠복 시간 안)에만 먹은 기록 — 공식 범위로 비교되지 않음
    # 범위의 어느 끝을 쓰느냐에 따라 판단이 달라지면 '순서 불확실'(후보로 유지하되 따로 표시)
    if hi > o_lo - timedelta(hours=min_h) or lo < o_hi - timedelta(hours=max_h):
        return "IN_UNCERTAIN"
    return "IN"


# ───────────────────────── 노출 항목 ─────────────────────────

def entities(it: Intake) -> dict[tuple[str, str], dict]:
    """섭취 하나의 노출 항목 → {(level, key): {"name", "strong": bool, "basis": set, "unit_ids": set}}."""
    out: dict[tuple[str, str], dict] = {}
    out[("DISH", normalize(it.name) or it.name)] = {"name": it.name, "strong": True, "basis": {"RECORD"}, "unit_ids": set()}
    if it.cook_ref:
        out[("BATCH", it.cook_ref)] = {"name": it.name, "strong": True, "basis": {"RECORD"}, "unit_ids": set()}
    for g in it.ingredients:
        k = normalize(g.name)
        if not k:
            continue
        d = out.setdefault(("KIND", k), {"name": g.name, "strong": False, "basis": set(), "unit_ids": set()})
        d["basis"].add(g.basis)
        if g.basis in STRONG:
            d["strong"] = True
        if g.unit_id and g.basis == "ACTUAL":
            d["unit_ids"].add(g.unit_id)
            out[("PURCHASE", g.unit_id)] = {"name": g.name, "strong": True, "basis": {"ACTUAL"}, "unit_ids": {g.unit_id}}
    return out


def has_ingredient_record(it: Intake) -> bool:
    return any(g.basis in STRONG for g in it.ingredients)


def _check_tally(keys: list[str], checks: dict[str, list[Check]]) -> dict:
    ok = unc = mixed = dk = none = 0
    for k in keys:
        st = {c.state for c in checks.get(k, [])}
        if not st:
            none += 1
        elif "OK" in st and "UNCOMFORTABLE" in st:
            mixed += 1
        elif "UNCOMFORTABLE" in st:
            unc += 1
        elif "OK" in st:
            ok += 1
        else:
            dk += 1
    return {"uncomfortable": unc, "ok": ok, "mixed": mixed, "dk": dk, "no_record": none,
            "uncomfortable_events": sum(1 for k in keys for c in checks.get(k, []) if c.state == "UNCOMFORTABLE"),
            "ok_events": sum(1 for k in keys for c in checks.get(k, []) if c.state == "OK")}


def analyze(intakes: list[Intake], logs: list[Log], checks: list[Check], min_h: float, max_h: float,
            pantry_name=is_pantry, period_start: datetime | None = None) -> dict:
    """순수 함수. 같은 입력이면 같은 결과. 순위는 '기록상 반복 등장 순서'일 뿐 원인 가능성 순서가 아니다.
    M6: period_start 가 있으면 그 이전 섭취·증상 기록은 사건 관계 판단(앞 기록 확인)에만 쓰고 집계에서 뺀다."""
    all_eps = build_episodes(logs)
    if period_start is not None:
        intakes = [it for it in intakes if (it.hi or it.lo) is None or (it.hi or it.lo) >= period_start]
        eps = [e for e in all_eps if e.onset >= period_start]
        logs = [l for l in logs if l.onset >= period_start]
        keys = {it.key for it in intakes}
        checks = [c for c in checks if c.intake_key in keys]
    else:
        eps = all_eps
    cks: dict[str, list[Check]] = defaultdict(list)
    for c in sorted(checks, key=lambda x: x.observed_at):
        cks[c.intake_key].append(c)
    ents = {it.key: entities(it) for it in intakes}
    # 사건별 시간상 비교 가능한 식사(여러 개 유지 — 직전 식사 하나로 정하지 않음)
    ep_rows = []
    cand: dict[str, set[str]] = {}
    for e in eps:
        rel = {it.key: comparable(it, e, min_h, max_h) for it in intakes}
        cand[e.id] = {k for k, v in rel.items() if v in ("IN", "IN_UNCERTAIN")}
        ep_rows.append({"id": e.id, "log_ids": e.log_ids, "onset": e.onset, "status": e.status, "basis": e.basis,
                        "relations": e.relations, "recurrence_of": e.recurrence_of,
                        "candidates": sorted(cand[e.id]), "time_unknown": sorted(k for k, v in rel.items() if v == "UNKNOWN"),
                        "after_onset": sorted(k for k, v in rel.items() if v == "AFTER"),
                        "too_close": sorted(k for k, v in rel.items() if v == "TOO_CLOSE"),
                        "order_uncertain": sorted(k for k, v in rel.items() if v == "IN_UNCERTAIN"),
                        "onset_lo": e.onset_lo,
                        "window_before_period": bool(period_start and (e.onset_lo or e.onset) - timedelta(hours=max_h) < period_start)})
    confirmed = [e for e in eps if e.status == "CONFIRMED"]
    related = set().union(*cand.values()) if cand else set()  # 어느 사건이든 비교 가능한 식사
    related |= {k for k, cs in cks.items() if any(c.state == "UNCOMFORTABLE" for c in cs) and k in ents}
    with_ing = [it for it in intakes if has_ingredient_record(it)]
    kind_freq: dict[str, int] = defaultdict(int)
    for it in with_ing:
        for (lv, k), d in ents[it.key].items():
            if lv == "KIND" and d["strong"]:
                kind_freq[k] += 1
    by_key = {it.key: it for it in intakes}
    agg: dict[tuple[str, str], dict] = {}
    for it in intakes:
        for ek, d in ents[it.key].items():
            a = agg.setdefault(ek, {"level": ek[0], "key": ek[1], "name": d["name"], "strong": [], "weak": [], "unit_ids": set()})
            (a["strong"] if d["strong"] else a["weak"]).append(it.key)
            a["unit_ids"] |= d["unit_ids"]
    items = []
    for (lv, k), a in agg.items():
        strong = a["strong"]
        if not strong and not a["weak"]:
            continue
        s_eps = [e for e in eps if cand[e.id] & set(strong)]
        w_eps = [e for e in eps if e not in s_eps and cand[e.id] & set(a["weak"])]
        rel_present = [x for x in strong if x in related]
        if lv in ("KIND", "PURCHASE"):
            # M6: '안 들어감'은 재료를 모두 적었다고 확인한 식사만. 일부 재료만 기록된 식사는 '모름'
            rel_absent = [x for x in related if x not in strong and x not in a["weak"] and by_key[x].ingredients_complete]
            rel_unknown = [x for x in related if x not in strong and x not in rel_absent]
        else:
            rel_absent = [x for x in related if x not in strong]
            rel_unknown = []
        row = {"level": lv, "level_label": LEVEL_KO[lv], "key": k, "name": a["name"],
               "exposures": len(strong), "intakes": strong, "weak_intakes": a["weak"],
               "batches": len({by_key[x].cook_ref for x in strong if by_key[x].cook_ref}),
               "dishes": len({normalize(by_key[x].name) for x in strong}),
               "dish_names": sorted({by_key[x].name for x in strong}),
               "purchases": len(a["unit_ids"]) if lv == "KIND" else (1 if lv == "PURCHASE" else None),
               "kind_without_purchase": (sum(1 for x in strong if not any(g.unit_id and normalize(g.name) == k for g in by_key[x].ingredients))
                                         if lv == "KIND" else None),
               "episodes_confirmed": sum(1 for e in s_eps if e.status == "CONFIRMED"),
               "episodes_uncertain": sum(1 for e in s_eps if e.status == "UNCERTAIN"),
               "episodes_weak_only": len(w_eps),
               "episode_ids": [e.id for e in s_eps],
               "in_all_confirmed_episodes": len(confirmed) >= 2 and all(cand[e.id] & set(strong) for e in confirmed),
               "in_all_episodes": len(eps) >= 2 and all(cand[e.id] & set(strong) for e in eps),
               "uncertain_links": len(a["weak"]),
               "related": {"total": len(related), "present": len(rel_present), "absent": len(rel_absent), "unknown": len(rel_unknown)},
               "checks": _check_tally(strong, cks),
               "frequent": (lv == "KIND" and len(with_ing) >= FREQUENT_MIN and kind_freq.get(k, 0) / len(with_ing) >= FREQUENT_SHARE)
                           or (lv == "KIND" and pantry_name(k)),
               "frequent_note": None}
        if row["frequent"]:
            row["frequent_note"] = (f"재료가 기록된 식사 {len(with_ing)}건 중 {kind_freq.get(k, 0)}건에 들어간 재료예요. "
                                    "평소에도 자주 먹어서 불편했던 식사에도 자주 나타날 수 있어요.")
        if lv == "PURCHASE":
            row["per_purchase_note"] = "이 구매분 하나에서 반복된 기록이에요."
        if lv == "KIND":
            row["per_purchase_note"] = ("모두 같은 구매분이에요." if row["purchases"] == 1 and not row["kind_without_purchase"]
                                        else f"구매분 {row['purchases']}개" + (f" + 구매분 모르는 기록 {row['kind_without_purchase']}건" if row["kind_without_purchase"] else "")
                                        + "에 걸친 기록이에요(같은 구매분이라는 뜻 아님).")
        items.append(row)
    # 반복 등장(둘 이상)만 공통 항목으로. 정렬 = 연결된 증상 사건 수 → 실제 노출 수(원인 가능성 순서 아님)
    # 한 번 먹은 식사가 여러 사건의 시간 범위에 걸쳐도 '반복'이 아니다 — 실제 노출 2회 이상만
    common = [r for r in items if r["exposures"] >= 2]
    common.sort(key=lambda r: (-(r["episodes_confirmed"] + r["episodes_uncertain"]), -r["exposures"], r["level"], r["name"]))
    full = [r for r in common if r["in_all_confirmed_episodes"]]
    full_all = [r for r in common if r["in_all_episodes"]]
    return {"episodes": ep_rows,
            "episode_counts": {"records": len(logs), "confirmed": len(confirmed), "uncertain": sum(e.status == "UNCERTAIN" for e in eps),
                               "continuation_records": sum(len(e.log_ids) - 1 for e in eps)},
            "check_counts": {"records": len(checks), "uncomfortable": sum(c.state == "UNCOMFORTABLE" for c in checks),
                             "ok": sum(c.state == "OK" for c in checks), "dk": sum(c.state == "DK" for c in checks)},
            "intakes": len(intakes), "intakes_with_ingredients": len(with_ing), "related_intakes": sorted(related),
            "common": common, "full_intersection": [(r["level"], r["key"]) for r in full],
            "full_intersection_all": [(r["level"], r["key"]) for r in full_all], "all_items": items}


def headline(r: dict) -> str:
    """결과 문장. 원인·확률 표현 없음."""
    if r["level"] == "PURCHASE" and r["dishes"] >= 2:
        return f"같은 구매분의 {r['name']}이(가) 여러 음식에 사용되었어요."
    if r["level"] == "PURCHASE":
        return f"같은 구매분의 {r['name']}을(를) 여러 번 먹은 기록이 있어요."
    if r["level"] == "BATCH":
        return f"한 번 조리한 {r['name']}을(를) 여러 번 나눠 먹은 기록이 있어요."
    if r["level"] == "KIND":
        return f"{r['name']}이(가) 들어간 식사가 여러 번 기록되었어요({r['per_purchase_note']})"
    return f"'{r['name']}' 이름의 음식을 여러 번 먹은 기록이 있어요(재료·구매분이 같은지는 별도)."


def fmt(t: datetime | None, tz: ZoneInfo) -> str | None:
    return t.astimezone(tz).strftime("%m/%d %H:%M") if t else None


def now() -> datetime:
    return datetime.now(UTC)

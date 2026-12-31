"""M1.2 — 실제 섭취 단위 후보 + 구매·조리·섭취 연결(경량) + 기록 범위 확인 상태 (진단 아님, 확률 없음).

M1.1(symptom_m11.py)의 순위 규칙(C8 = C6 + 섭취 기록)을 그대로 쓰고, 후보 단위만 '실제 섭취 한 번'으로 바꾼다.

후보 단위
- 먹은 것 기록(meal_logs) 1건 = 섭취 1회 (`meal:<id>`)
- 냉장고 원탭(다 먹음·일부 먹음) 1건 = 섭취 1회 (`fridge:<action id>`) — 시각은 누른 시각
- '이 요리 했어요'(조리 1회, `cook:<첫 action id>`)
  · 실제로 먹은 시각이 확인된 섭취가 있으면 확인된 섭취마다 한 후보(`cook:<ref>@<fact id>`), 조리 기록 자체는 후보로 다시 세지 않음
  · 섭취 여부·시각이 확인되지 않았으면 '미확인 섭취 후보' 하나(`cook:<ref>`)
  · 먹지 않음 확인 = 직접 섭취 후보 아님(M1.1 과 같음)
- 같은 이름이라도 섭취가 다르면 합치지 않는다. 같은 조리분을 나눠 먹으면 섭취마다 따로.

연결(관계형 DB + 파이썬 자료구조, 그래프 DB 없음)
 구매 단위(inventory_items) —사용→ 조리(cook) —섭취→ 섭취(intake) ; 외식·배달·간식 = 구매·조리 연결 없는 섭취
 관계 상태: CONFIRMED(실제 기록) / UNCONFIRMED(확인 안 됨) / DENIED(사용자가 부정) / POSSIBLE(이름이 같은 구매분이 있을 뿐) / CONFLICT
 이름·레시피에서 추정한 재료는 실제 사용 재료로 저장하지 않는다(PLANNED·NAME 근거로만 표시).

기록 범위(COVERAGE)
- 기록이 없는 시간 = 먹지 않은 시간이 아니다. 하루 몇 끼를 가정하지 않고 누락 가능성·확률을 만들지 않는다.
- 사용자가 '그 범위에 다른 식사 없음'이라고 답한 범위·종류만 '확인됨'으로 표시한다. 모름·건너뛰기 = 미확인 그대로.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.models import InventoryItem, SymptomLog, User
from app.services.ingredients import normalize
from app.services.symptom_m11 import Candidate, Exposure, Fact, M11Result, analyze, apply_facts

M12_VERSION = "m1.2-1.0.0"
NEAR_HOURS = 72  # 탐색 질문의 '최근' 범위 (질문을 나누는 편의상 구간, 의학적 의미 없음)

# 탐색 범위·종류 (question_id = f"X:{scope}:{range}")
SCOPES = {"ALL": "기록한 음식 말고 다른 음식", "OUT": "외식·배달·포장 음식", "SNACK": "간식이나 음료",
          "LEFTOVER": "전에 만든 음식을 다시 데워 먹은 것"}
RANGES = ("NEAR", "FAR")


def units(records: Sequence[Candidate]) -> list[Candidate]:
    """apply_facts 를 거친 기록 → 실제 섭취 단위 후보. 원래 기록 key 는 parent 에 남긴다."""
    out = []
    for c in records:
        confirmed = [e for e in c.exposures if e.basis == "confirmed"]
        if c.kind == "cook" and c.intake in ("EATEN", "PARTIAL") and len(confirmed) >= 1:
            for i, e in enumerate(confirmed):
                out.append(replace(c, key=f"{c.key}@{i}", parent=c.key, exposures=[e]))
        elif c.kind != "cook" and len(confirmed) > 1:  # 같은 기록을 여러 번 먹었다고 확인한 경우
            for i, e in enumerate(confirmed):
                out.append(replace(c, key=f"{c.key}@{i}", parent=c.key, exposures=[e]))
        else:
            out.append(c)
    return out


def analyze12(records: Sequence[Candidate], log: SymptomLog, **kw) -> M11Result:
    """섭취 단위로 나눈 뒤 M1.1 규칙(C8=C6+섭취 기록, 증상 비교 켬)으로 순위를 매긴다."""
    kw = {"mode": "C8", "base_for_c8": "C6", "use_symptoms": True, **kw}
    return analyze(units(records), log, **kw)


# ── 연결 ─────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Link:
    src: str  # purchase:<item id> / cook:<ref> / meal:<id> ...
    dst: str
    kind: str  # USED_IN / EATEN_AS / POSSIBLE_PURCHASE
    status: str  # CONFIRMED / UNCONFIRMED / DENIED / POSSIBLE / CONFLICT
    basis: str  # 근거 문구


@dataclass
class History:
    purchases: dict[str, str] = field(default_factory=dict)  # purchase key → 이름(구매일)
    links: list[Link] = field(default_factory=list)

    def for_unit(self, key: str) -> list[Link]:
        base = key.split("@")[0]
        return [link for link in self.links if link.dst in (key, base) or link.src in (key, base)]


def build_history(db: Session, user: User, records: Sequence[Candidate], facts: Sequence[Fact]) -> History:
    items = {str(i.id): i for i in db.scalars(sa.select(InventoryItem).where(InventoryItem.user_id == user.id))}
    h = History()
    for k, it in items.items():
        bought = it.purchase_date.isoformat() if it.purchase_date else it.created_at.date().isoformat()
        h.purchases[f"purchase:{k}"] = f"{it.custom_name} ({bought} 등록)"
    names: dict[str, list[str]] = {}
    for k, it in items.items():
        names.setdefault(normalize(it.custom_name), []).append(k)
    intake_by_key: dict[str, list[Fact]] = {}
    for f in facts:
        if f.fact_type == "INTAKE":
            intake_by_key.setdefault(f.key, []).append(f)
    for c in records:
        if c.kind == "cook":
            for i in c.item_ids:
                h.links.append(Link(f"purchase:{i}", c.key, "USED_IN", "CONFIRMED", "'이 요리 했어요'에서 고른 냉장고 재료"))
            for p in c.planned_only:
                st = "DENIED" if p in c.confirmed_not_used else "UNCONFIRMED"
                h.links.append(Link(f"recipe:{p}", c.key, "USED_IN", st,
                                    "넣지 않았다고 답함" if st == "DENIED" else "레시피에만 있음(실제 사용 확인 안 됨)"))
            fs = intake_by_key.get(c.key, [])
            stats = {f.status for f in fs}
            if "NOT_EATEN" in stats and stats & {"EATEN", "PARTIAL"}:
                h.links.append(Link(c.key, c.key, "EATEN_AS", "CONFLICT", "먹음·먹지 않음 기록이 함께 있음"))
            elif c.intake == "NOT_EATEN":
                h.links.append(Link(c.key, c.key, "EATEN_AS", "DENIED", "먹지 않았다고 확인"))
            elif c.intake in ("EATEN", "PARTIAL"):
                n = sum(1 for e in c.exposures if e.basis == "confirmed")
                for i in range(max(n, 1)):
                    h.links.append(Link(c.key, f"{c.key}@{i}" if n else c.key, "EATEN_AS", "CONFIRMED",
                                        "먹은 시각을 확인함" if n else "먹었다고 확인(시각 모름)"))
            else:
                h.links.append(Link(c.key, c.key, "EATEN_AS", "UNCONFIRMED", "조리 기록만 있음(먹었는지 확인 안 됨)"))
        elif c.kind == "fridge":
            for i in c.item_ids:
                h.links.append(Link(f"purchase:{i}", c.key, "EATEN_AS", "CONFIRMED", "냉장고에서 '먹음'으로 기록"))
        else:  # 먹은 것 기록: 구매분 연결 정보 없음. 이름이 같은 구매분은 '가능한 연결'로만
            for ing in [c.name, *(i.name for i in c.ingredients)]:
                for k in names.get(normalize(ing), []):
                    h.links.append(Link(f"purchase:{k}", c.key, "USED_IN", "POSSIBLE",
                                        "이름이 같은 구매분이 있을 뿐 실제로 썼는지 확인 안 됨"))
    return h


# ── 기록 범위 ─────────────────────────────────────────────────────────────────────
def ranges(onset: datetime, window_hours: float) -> dict[str, tuple[datetime, datetime]]:
    return {"NEAR": (onset - timedelta(hours=NEAR_HOURS), onset),
            "FAR": (onset - timedelta(hours=window_hours), onset - timedelta(hours=NEAR_HOURS))}


@dataclass
class Coverage:
    """범위·종류별 확인 상태. COMPLETE 만 '확인됨'. 비율·백분율을 만들지 않는다."""

    state: dict[tuple[str, str], str] = field(default_factory=dict)  # (scope, range) → COMPLETE/HAS_MORE/PARTIAL_MEMORY/DK/SKIP/LATER

    def complete(self, scope: str, rng: str) -> bool:
        return self.state.get(("ALL", rng)) == "COMPLETE" or self.state.get((scope, rng)) == "COMPLETE"

    def answered(self, scope: str, rng: str) -> bool:
        return (scope, rng) in self.state

    def summary(self) -> dict[str, str]:
        out = {}
        for rng in RANGES:
            if self.complete("ALL", rng):
                out[rng] = "확인됨(다른 식사 없음)"
            elif any(v == "HAS_MORE" for (s, r), v in self.state.items() if r == rng):
                out[rng] = "추가로 기록한 식사가 있음(나머지는 확인 안 됨)"
            elif any(r == rng for (_, r) in self.state):
                out[rng] = "일부만 확인"
            else:
                out[rng] = "확인 안 됨"
        return out


def coverage_from_facts(facts: Sequence[Fact]) -> Coverage:
    cov = Coverage()
    for f in facts:
        if f.fact_type == "COVERAGE" and f.question_id and f.question_id.startswith("X:"):
            _, scope, rng = f.question_id.split(":")[:3]
            scope = "ALL" if scope == "MORE" else scope  # '그 밖에 더 있나요' 답은 같은 범위 전체에 대한 답
            prev = cov.state.get((scope, rng))
            if prev == "COMPLETE" and f.status in ("DK", "SKIP", "LATER"):
                continue  # 확인한 범위를 모름으로 되돌리지 않음
            cov.state[(scope, rng)] = f.status or "DK"
    return cov


def records_in(records: Sequence[Candidate], start: datetime, end: datetime) -> list[Candidate]:
    return [c for c in records if c.exposures and any(e.lo is not None and start <= e.lo <= end for e in c.exposures)]


def day_counts(records: Sequence[Candidate], onset: datetime, window_hours: float, tz) -> dict[str, dict[str, int]]:
    """날짜별 기록 현황(확인된 섭취 / 조리만 / 시각 모름). 기록 없는 날 = 먹지 않은 날이 아님."""
    start = onset - timedelta(hours=window_hours)
    out: dict[str, dict[str, int]] = {}
    d = start.astimezone(tz).date()
    while d <= onset.astimezone(tz).date():
        out[d.isoformat()] = {"eaten": 0, "cook_only": 0, "time_unknown": 0}
        d += timedelta(days=1)
    for c in records:
        e = c.exposures[0] if c.exposures else Exposure(None, None, "unknown")
        if e.lo is None:
            continue
        day = e.lo.astimezone(tz).date().isoformat()
        if day not in out:
            continue
        if c.kind == "cook" and c.intake == "UNKNOWN":
            out[day]["cook_only"] += 1
        elif e.basis in ("recorded", "unknown") or e.hi is None:
            out[day]["time_unknown"] += 1
        else:
            out[day]["eaten"] += 1
    return out

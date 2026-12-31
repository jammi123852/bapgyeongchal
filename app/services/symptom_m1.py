"""M1 — 식후 불편감 때 '확인해 볼 식사 기록'을 공식 잠복기·증상·식품군과 따로따로 비교한다 (진단 아님).

M0(app/services/symptom_check.py, 72시간 규칙)는 그대로 두고, M1 결과는 별도 구조로 돌려준다. 둘을 가중합하지 않는다.

원칙
- 근거 데이터는 app/data/foodborne_causes.json(공식 자료) — 여기에는 숫자를 두지 않는다.
- 시간 비교 기준은 사용자가 기록한 '증상 시작 시각'. 시각이 대략이면 구간 [earliest, latest] 로 비교한다.
- 확률·점수·백분율을 만들지 않는다. 근거 상태(state)는 '확인 순서'를 정하는 조사 편의용 분류일 뿐이다.
- 입력하지 않은 증상 ≠ 없는 증상. 증상이 없다는 이유로 원인을 배제하지 않는다.
- 범위 밖이라는 이유로 원인이 아니라고 확정하지 않는다 (상태 이름도 '겹치지 않음').
- 냉장고 원탭 기록의 시각은 '먹었다고 누른 시각'이다. 실제로 먹은 시각과 다를 수 있음을 함께 표시한다.
  '이 요리 했어요'는 요리에 재료를 썼다는 기록이라, 먹은 것으로 확정하지 않고 '조리 기록'으로 표시한다.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import UserActionType
from app.models import InventoryItem, MealLog, SymptomLog, User, UserAction
from app.services.foodborne_kb import Cause, Kb, Lexicon, load_kb, load_lexicon
from app.services.ingredients import normalize

M1_VERSION = "m1-1.0.0"
COMPARABLE = ("STOMACH_PAIN", "DIARRHEA", "VOMITING", "NAUSEA", "FEVER", "BLOODY_STOOL")
EATEN = (UserActionType.CONSUMED, UserActionType.PARTIALLY_CONSUMED)
DUP_SECONDS = 60  # 같은 음식·같은 출처가 1분 안에 두 번 기록되면 중복으로 본다
REPEAT_HOURS = 72  # 반복 기록 확인의 '그 뒤 불편감' 기준 — M0 와 같은 3일(사실 집계, 통계 주장 아님)

# 시간 상태
T_WITHIN, T_PARTIAL, T_OUTSIDE, T_UNKNOWN = "WITHIN", "PARTIAL", "OUTSIDE", "TIME_UNKNOWN"
# 증상 상태
S_MATCH, S_PARTIAL, S_DIFFERENT, S_INSUFFICIENT = "MATCH", "PARTIAL", "DIFFERENT", "INSUFFICIENT"
# 식품군 상태
F_MATCH, F_NO_MATCH, F_UNKNOWN, F_NOT_SPECIFIED = "MATCH", "NO_MATCH", "UNKNOWN", "NOT_SPECIFIED"

# 식사 기록별 근거 상태 (정렬용 순서). 임상적 위험도·확률이 아니다.
STATES = {
    "TSF": "시간·증상·관련 식품군이 함께 확인되는 식사 기록",
    "TS": "시간과 증상 정보가 겹치는 식사 기록",
    "T": "시간은 겹치지만 추가 정보가 필요한 식사 기록",
    "UNKNOWN": "현재 정보만으로 비교하기 어려운 식사 기록",
    "NONE": "지원하는 원인의 알려진 잠복기와 겹치지 않는 식사 기록",
}
STATE_ORDER = {"TSF": ("TSF", "TS", "T", "UNKNOWN", "NONE"),
               "TS": ("TS", "T", "UNKNOWN", "NONE"),
               "T": ("T", "UNKNOWN", "NONE")}

LIMITS = [
    "시간과 증상이 겹친다는 사실만으로 원인을 확정할 수 없어요.",
    "음식 말고도 사람 간 전파, 다른 질환, 약 등 다른 원인이 있을 수 있어요.",
    "분석에 넣지 않은 원인(잠복기가 긴 감염, 자연독·화학물질 등)도 있어요.",
    "앱에 기록한 식사만 볼 수 있어요. 기록이 빠져 있으면 결과도 달라져요.",
    "관련 식품군에 해당한다는 것은 실제로 오염됐다는 뜻이 아니에요.",
]


@dataclass(frozen=True)
class MealRecord:
    """M1 이 비교하는 식사 기록 하나."""

    id: str
    kind: str  # fridge_eaten 원탭 '다 먹음·일부 먹음' / fridge_recipe '이 요리 했어요' / meal '먹은 것 기록'
    name: str
    at: datetime
    time_basis: str  # recorded 누른 시각 / eaten 사용자가 고른 먹은 시각
    food_key: str
    text: str  # 이름 + 주재료 (식품군 판단용)
    eaten_confirmed: bool  # fridge_recipe 는 False (조리 기록)


@dataclass
class CauseCheck:
    cause_id: str
    name: str
    time: str
    elapsed_lo_h: float | None
    elapsed_hi_h: float | None
    range_min_h: float
    range_max_h: float
    typical: bool | None  # 일반(대부분) 범위와 겹치는가 (설명용)
    symptom: str
    symptom_matched: list[str]
    symptom_absent_main: list[str]
    food: str
    food_matched: list[str]


@dataclass
class MealResult:
    record: MealRecord
    elapsed_lo_h: float | None
    elapsed_hi_h: float | None
    state: str
    groups: list[str]
    causes: list[CauseCheck]
    unknowns: list[str]
    duplicates: int = 0
    repeat_eaten: int = 0
    repeat_followed: int = 0
    rank: int = 0  # 같은 상태 = 같은 순위 (동점)


@dataclass
class M1Result:
    variant: str
    symptom_id: uuid.UUID
    onset_precision: str
    onset_earliest: datetime | None
    onset_latest: datetime | None
    window_hours: float
    present: list[str]
    absent: list[str]
    meals: list[MealResult]
    after_onset: list[MealRecord]
    out_of_window: int
    red_flags: list[str]
    non_food_notes: list[str]
    kb_version: str
    kb_sha: str
    elapsed_ms: float
    limits: list[str] = field(default_factory=lambda: list(LIMITS))


def onset_interval(log: SymptomLog) -> tuple[str, datetime | None, datetime | None]:
    precision = log.onset_precision or "LEGACY"
    if precision == "UNKNOWN":
        return precision, None, None
    if precision == "APPROX" and log.onset_earliest and log.onset_latest:
        return precision, log.onset_earliest, log.onset_latest
    return precision, log.occurred_at, log.occurred_at


def load_records(db: Session, user: User) -> list[MealRecord]:
    """냉장고 원탭(되돌린 기록 제외)·'이 요리 했어요'·먹은 것 기록. 기존 테이블을 그대로 읽는다."""
    rows = db.execute(
        sa.select(UserAction.id, UserAction.created_at, UserAction.recipe_id, InventoryItem)
        .join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
        .where(UserAction.user_id == user.id, UserAction.action_type.in_(EATEN), UserAction.undone_at.is_(None))
    ).all()
    out = []
    for aid, at, recipe_id, item in rows:
        kind = "fridge_recipe" if recipe_id else "fridge_eaten"
        out.append(MealRecord(id=str(aid), kind=kind, name=item.custom_name, at=at, time_basis="recorded",
                              food_key=str(item.id), text=" ".join([item.custom_name, *(item.main_ingredients or [])]),
                              eaten_confirmed=kind == "fridge_eaten"))
    for m in db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id)):
        out.append(MealRecord(id=str(m.id), kind="meal", name=m.name, at=m.eaten_at, time_basis="eaten",
                              food_key=f"meal:{normalize(m.name)}", text=" ".join([m.name, *(m.main_ingredients or [])]),
                              eaten_confirmed=True))
    return sorted(out, key=lambda r: r.at)


def _time_state(lo: float, hi: float, c: Cause) -> str:
    if hi < c.analysis_min_h or lo > c.analysis_max_h:
        return T_OUTSIDE
    if lo >= c.analysis_min_h and hi <= c.analysis_max_h:
        return T_WITHIN
    return T_PARTIAL


def _typical(lo: float, hi: float, c: Cause) -> bool | None:
    ranges = c.typical_ranges()
    if not ranges:
        return None
    return any(not (hi < r.typical_min_h or lo > r.typical_max_h) for r in ranges)


def _symptom_state(present: set[str], absent: set[str], c: Cause) -> tuple[str, list[str], list[str]]:
    comparable = present & set(COMPARABLE)
    absent_main = sorted(absent & c.main_symptoms)
    if not comparable:
        return S_INSUFFICIENT, [], absent_main
    matched = sorted(comparable & c.all_symptoms)
    if not matched:
        return S_DIFFERENT, [], absent_main
    if len(matched) == len(comparable):
        return S_MATCH, matched, absent_main
    return S_PARTIAL, matched, absent_main


def _food_state(groups: list[str], c: Cause) -> tuple[str, list[str]]:
    specific = c.group_codes - {"WATER"}
    if not specific:
        return F_NOT_SPECIFIED, []
    if not groups:
        return F_UNKNOWN, []
    matched = sorted(set(groups) & specific)
    return (F_MATCH, matched) if matched else (F_NO_MATCH, [])


def _state(variant: str, checks: Sequence[CauseCheck], time_known: bool) -> str:
    if not time_known:
        return "UNKNOWN"
    timed = [c for c in checks if c.time in (T_WITHIN, T_PARTIAL)]
    if not timed:
        return "NONE"
    if variant in ("TS", "TSF"):
        ts = [c for c in timed if c.symptom in (S_MATCH, S_PARTIAL)]
        if ts:
            if variant == "TSF" and any(c.food == F_MATCH for c in ts):
                return "TSF"
            return "TS"
    return "T"


def _red_flags(log: SymptomLog, kb: Kb) -> list[str]:
    """기록에 위험 신호가 있으면 문구를 돌려준다 (식사 분석과 무관하게, 먼저 보여 준다)."""
    items = {i["code"]: i["text_ko"] for i in kb.red_flags.get("items", [])}
    out = []
    if "BLOODY_STOOL" in (log.symptoms or []):
        out.append(items.get("BLOODY_STOOL", "피가 섞인 설사"))
    if "DIARRHEA" in (log.symptoms or []) and (log.gi_duration_hours or 0) > 72:
        out.append(items.get("DIARRHEA_OVER_3_DAYS", "3일 넘게 계속되는 설사"))
    return out


def analyze(db: Session, user: User, log: SymptomLog, variant: str = "TSF", now: datetime | None = None,
            records: list[MealRecord] | None = None, other_onsets: list[datetime] | None = None,
            kb: Kb | None = None, lexicon: Lexicon | None = None) -> M1Result:
    """variant: T(시간만) / TS(시간+증상) / TSF(시간+증상+식품군)."""
    t0 = time.perf_counter()
    kb = kb or load_kb()
    lexicon = lexicon or load_lexicon()
    now = now or datetime.now(UTC)
    precision, earliest, latest = onset_interval(log)
    window = kb.window_hours
    present = set(log.symptoms or [])
    absent = set(log.absent_symptoms or []) - present
    if records is None:
        records = load_records(db, user)
    if other_onsets is None:
        other_onsets = list(db.scalars(sa.select(SymptomLog.occurred_at).where(
            SymptomLog.user_id == user.id, SymptomLog.id != log.id)))

    upper = latest or log.occurred_at or now
    after = [r for r in records if r.at > upper]
    considered, out_of_window = [], 0
    for r in records:
        if r.at > upper:
            continue
        if (upper - r.at).total_seconds() / 3600 > window:
            out_of_window += 1
            continue
        considered.append(r)

    # 중복 기록 묶기 (같은 음식·같은 종류·1분 안)
    merged: list[tuple[MealRecord, int]] = []
    for r in considered:
        if merged:
            prev, n = merged[-1]
            if prev.food_key == r.food_key and prev.kind == r.kind and abs((r.at - prev.at).total_seconds()) <= DUP_SECONDS:
                merged[-1] = (prev, n + 1)
                continue
        merged.append((r, 0))

    results = []
    for r, dups in merged:
        unknowns = []
        if r.time_basis == "recorded":
            unknowns.append("냉장고 기록 시각은 '먹었다고 누른 시각'이라 실제로 먹은 시각과 다를 수 있어요")
        if not r.eaten_confirmed:
            unknowns.append("'이 요리 했어요'로 남긴 조리 기록이에요. 실제로 먹었는지는 확인되지 않았어요")
        groups = lexicon.groups_of(r.text)
        if not groups:
            unknowns.append("이름만으로 어떤 식품군인지 알 수 없어요")
        if earliest is None or latest is None:
            lo = hi = None
            unknowns.append("증상 시작 시각을 몰라 시간 비교를 하지 않았어요")
        else:
            lo = (earliest - r.at).total_seconds() / 3600
            hi = (latest - r.at).total_seconds() / 3600
            if lo < 0:
                lo = 0.0
                unknowns.append("증상이 시작됐을 수 있는 시간대 안에 먹은 기록이라 증상 이후 식사일 수도 있어요")
        checks = []
        for c in kb.causes:
            if lo is None or hi is None:
                tstate, typ = T_UNKNOWN, None
            else:
                tstate, typ = _time_state(lo, hi, c), _typical(lo, hi, c)
            sstate, smatched, sabsent = _symptom_state(present, absent, c)
            fstate, fmatched = _food_state(groups, c)
            checks.append(CauseCheck(c.id, c.name_ko, tstate, lo, hi, c.analysis_min_h, c.analysis_max_h, typ,
                                     sstate, smatched, sabsent, fstate, fmatched))
        state = _state(variant, checks, lo is not None)
        # 반복 기록 (사실 그대로): 이번 기록 이전에 같은 음식을 먹은 횟수와 그 뒤 3일 안 불편감 기록 수
        past = [x for x in records if x.food_key == r.food_key and x.at < r.at]
        followed = sum(any(x.at < t <= x.at + timedelta(hours=REPEAT_HOURS) for t in other_onsets) for x in past)
        results.append(MealResult(r, lo, hi, state, groups, checks, unknowns, dups, len(past), followed))

    order = STATE_ORDER[variant]
    # 같은 근거 상태끼리는 같은 순위(동점). 화면에서는 동점 안에서 최근 기록부터 보여 준다(표시 순서일 뿐).
    results.sort(key=lambda m: (order.index(m.state), -m.record.at.timestamp()))
    rank, prev = 0, None
    for i, m in enumerate(results, start=1):
        if m.state != prev:
            rank, prev = i, m.state
        m.rank = rank

    notes = []
    if log.contact_with_sick == "YES":
        spread = [c.name_ko for c in kb.causes if c.secondary_infection]
        notes.append("가까운 사람도 비슷한 증상이 있다고 기록했어요. 공식 자료상 사람 사이에서도 옮을 수 있는 원인"
                     f"({', '.join(spread)})이 있어 음식만의 문제가 아닐 수 있어요.")
    return M1Result(
        variant=variant, symptom_id=log.id, onset_precision=precision, onset_earliest=earliest, onset_latest=latest,
        window_hours=window, present=sorted(present), absent=sorted(absent), meals=results, after_onset=after,
        out_of_window=out_of_window, red_flags=_red_flags(log, kb), non_food_notes=notes,
        kb_version=kb.version, kb_sha=kb.sha256, elapsed_ms=(time.perf_counter() - t0) * 1000,
    )

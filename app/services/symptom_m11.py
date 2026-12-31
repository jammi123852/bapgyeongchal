"""M1.1 — 식후 불편감 때 '확인할 식사 이력'을 좁히기 위한 검토 순서 (진단 아님, 확률·점수 없음).

M0(symptom_check.py)·M1(symptom_m1.py)은 그대로 둔다. M1.1 은 둘의 사실을 따로 계산해 나란히 쓴다.

바뀐 점 (M1 대비)
1) 후보 단위: '이 요리 했어요'는 재료마다 따로가 아니라 요리 한 번(같은 레시피·같은 시각)을 한 후보로 묶는다.
2) 시간 근거 T1~T6 (원인별):
   T1 공식 자료가 '대부분/통상'이라고 명시한 일반 범위와 겹침
   T2 모든 자료의 전체 범위 안 (일반 범위 밖이거나, 일반 범위를 명시한 자료가 없음 → T2N 으로 따로 표시)
   T4 분석 범위(자료 외곽) 안이지만 일부 자료의 전체 범위 밖 — 자료 사이 차이
   T3 기록된 시간 구간이 분석 범위와 일부만 겹침
   T5 분석 범위와 겹치지 않음 (배제가 아님)
   T6 시간 정보 부족
   '평균'·괄호만 있는 값은 일반 범위로 쓰지 않는다. 일반 범위가 같은 자료의 전체 범위 밖이면(검증 경고) 쓰지 않는다.
   일반 범위가 없는 원인(T2N)은 T1·T2 와 비교하지 않는다(유리·불리 순위를 주지 않음).
3) 순위: 가중합 없음. 후보마다 원인별 근거 묶음(시간, 증상, 식품군)을 만들고
   'X 의 어떤 원인 근거도 Y 의 그 원인 근거보다 약하지 않으면 X ≥ Y' 로 비교해 비지배 층(layer)으로 나눈다.
   같은 층 = 공동 검토 대상(순서 없음).
4) 식품군: 실제 사용 재료(구매 단위) / 사용자가 적은 주재료 / 레시피 예정 재료 / 이름 추정을 구분해 보여 준다.
5) 실제 섭취 기록(meal_facts): '먹지 않음'은 직접 섭취 후보에서 빼서 따로 보여 준다(교차오염 등은 부정하지 않음).
   실제 먹은 시각이 있으면 조리 시각 대신 그 시각으로 비교한다. 섭취 여부 모름 = 조리 시각 그대로 + '확인 안 됨'.
6) M0 보조(C5·C6·C7): M0 의 단계(높음/보통/낮음)만 쓴다. M0 의 근거 수·시간·이름 정렬은 쓰지 않는다.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.enums import UserActionType
from app.models import InventoryItem, MealFact, MealLog, Recipe, SymptomLog, User, UserAction
from app.services.foodborne_kb import Cause, Kb, Lexicon, load_kb, load_lexicon
from app.services.ingredients import normalize
from app.services.symptom_m1 import COMPARABLE, LIMITS, onset_interval

M11_VERSION = "m1.1-1.0.0"
EATEN = (UserActionType.CONSUMED, UserActionType.PARTIALLY_CONSUMED)

T_ORDER = {"T1": 5, "T2": 4, "T2N": 4, "T4": 3, "T3": 2, "T5": 1}
T_TEXT = {
    "T1": "공식 자료가 '대부분/통상'이라고 적은 시간대와 겹쳐요",
    "T2": "모든 자료의 전체 보고 범위 안이에요 (일반적인 시간대는 아니에요)",
    "T2N": "모든 자료의 전체 보고 범위 안이에요 (일반적인 시간대를 적은 자료가 없어요)",
    "T4": "일부 자료의 범위 안이에요 (자료마다 범위가 달라요)",
    "T3": "기록된 시간대의 일부만 범위와 겹쳐요",
    "T5": "잠복기 자료와 겹치지 않아요",
    "T6": "시간 정보가 부족해 비교하지 않았어요",
}
S_ORDER = {"MATCH": 3, "PARTIAL": 2, "DIFFERENT": 1}
FOOD_BASIS_TEXT = {
    "ACTUAL": "실제로 쓴 냉장고 재료",
    "RECORDED": "기록한 주재료",
    "CONFIRMED": "질문에서 확인한 재료",
    "PLANNED": "레시피에 적힌 재료(실제 사용은 확인 안 됨)",
    "NAME": "음식 이름으로만 추정",
}
MODES = ("C3", "C4", "C5", "C6", "C7", "C8")
M0_LEVEL = {"높음": 3, "보통": 2, "낮음": 1}


# ── 후보 ────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Exposure:
    lo: datetime | None  # 먹었을 수 있는 가장 이른 시각 (None = 모름)
    hi: datetime | None
    basis: str  # eaten(먹은 시각 기록) / recorded(누른 시각) / cooked(조리 시각) / confirmed(질문·확인) / unknown


@dataclass(frozen=True)
class Ingredient:
    name: str
    basis: str  # ACTUAL / RECORDED / CONFIRMED / PLANNED / NAME
    unit_id: str | None = None  # 냉장고 구매 단위(재고) id


@dataclass
class Candidate:
    key: str  # cook:<첫 action id> / fridge:<action id> / meal:<meal id> / added:<meal id>
    kind: str  # cook / fridge / meal
    ref: str
    name: str
    record_at: datetime
    exposures: list[Exposure]
    ingredients: list[Ingredient]
    intake: str  # RECORD(원탭·식사 기록 = 먹었다고 남김) / UNKNOWN / EATEN / PARTIAL / NOT_EATEN
    item_ids: list[str] = field(default_factory=list)  # M0 연결용 (냉장고 재고 id / 식사 기록 id)
    planned_only: list[str] = field(default_factory=list)
    confirmed_not_used: list[str] = field(default_factory=list)
    m0_level: str | None = None
    m0_reasons: list[str] = field(default_factory=list)
    parent: str = ""  # M1.2: 섭취 단위로 나눈 후보의 원래 기록 key (M1.1 에서는 빈 값)
    origin: str | None = None  # M1.2: 외식·배달·간식 등 (meal_logs.origin)


def _session_key(a: UserAction) -> tuple:
    return (a.recipe_id, a.created_at)


def load_candidates(db: Session, user: User, until: datetime | None = None) -> list[Candidate]:
    """앱 기록 → 후보. 기존 테이블을 읽기만 한다. meal_facts 는 apply_facts 에서 따로 반영한다."""
    rows = db.execute(
        sa.select(UserAction, InventoryItem)
        .join(InventoryItem, InventoryItem.id == UserAction.inventory_item_id)
        .where(UserAction.user_id == user.id, UserAction.action_type.in_(EATEN), UserAction.undone_at.is_(None))
        .order_by(UserAction.seq)
    ).all()
    out: list[Candidate] = []
    sessions: dict[tuple, list[tuple[UserAction, InventoryItem]]] = {}
    for a, item in rows:
        if a.recipe_id is None:
            ings = [Ingredient(item.custom_name, "ACTUAL", str(item.id))]
            ings += [Ingredient(x, "RECORDED") for x in (item.main_ingredients or [])]
            out.append(Candidate(key=f"fridge:{a.id}", kind="fridge", ref=str(a.id), name=item.custom_name,
                                 record_at=a.created_at, exposures=[Exposure(a.created_at, a.created_at, "recorded")],
                                 ingredients=ings, intake="RECORD", item_ids=[str(item.id)]))
        else:
            sessions.setdefault(_session_key(a), []).append((a, item))
    recipes = {r.id: r for r in db.scalars(sa.select(Recipe).where(Recipe.id.in_({k[0] for k in sessions})))} if sessions else {}
    for (recipe_id, at), members in sessions.items():
        first = members[0][0]
        recipe = recipes.get(recipe_id)
        used = [Ingredient(item.custom_name, "ACTUAL", str(item.id)) for _, item in members]
        used_norm = {normalize(i.name) for i in used}
        planned = []
        for ing in (recipe.ingredients if recipe else []) or []:
            nm = ing.get("name") if isinstance(ing, dict) else str(ing)
            if nm and not any(normalize(nm) in u or u in normalize(nm) for u in used_norm):
                planned.append(nm)
        out.append(Candidate(key=f"cook:{first.id}", kind="cook", ref=str(first.id),
                             name=recipe.name if recipe else "요리", record_at=at,
                             exposures=[Exposure(at, at, "cooked")],
                             ingredients=used + [Ingredient(p, "PLANNED") for p in planned],
                             intake="UNKNOWN", item_ids=[str(item.id) for _, item in members], planned_only=planned))
    for m in db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id)):
        ings = [Ingredient(x, "RECORDED") for x in (m.main_ingredients or [])]
        precision = getattr(m, "eaten_precision", None)
        if precision == "UNKNOWN":  # M1.2: 먹은 시각 모름 → 시간 비교 안 함(eaten_at 은 기록한 시각일 뿐)
            exp = Exposure(None, None, "unknown")
        elif precision in ("DATE", "RANGE") and m.eaten_latest:
            exp = Exposure(m.eaten_at, m.eaten_latest, "eaten_range")
        else:
            exp = Exposure(m.eaten_at, m.eaten_at, "eaten")
        out.append(Candidate(key=f"meal:{m.id}", kind="meal", ref=str(m.id), name=m.name, record_at=m.eaten_at,
                             exposures=[exp], ingredients=ings, intake="RECORD", item_ids=[str(m.id)],
                             origin=getattr(m, "origin", None)))
    if until is not None:
        out = [c for c in out if c.record_at <= until + timedelta(days=2)]
    return sorted(out, key=lambda c: c.record_at)


# ── 사실(섭취·재료) 반영 ───────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Fact:
    """meal_facts 한 행(현재 유효한 것)을 엔진용으로 옮긴 것. 평가에서는 DB 없이 같은 형태로 만든다."""

    key: str
    fact_type: str  # INTAKE / INGREDIENTS / ASKED
    status: str | None = None
    lo: datetime | None = None
    hi: datetime | None = None
    ingredients: tuple[str, ...] = ()
    question_id: str | None = None
    fact_id: str | None = None  # M1.2: 섭취 단위 id (meal_facts.id)
    precision: str | None = None  # M1.2: EXACT / RANGE / DATE / UNKNOWN


def facts_from_db(db: Session, user: User) -> list[Fact]:
    rows = db.scalars(sa.select(MealFact).where(MealFact.user_id == user.id, MealFact.superseded_at.is_(None))
                      .order_by(MealFact.seq))
    return [Fact(key=f"{r.record_kind}:{r.record_ref}", fact_type=r.fact_type, status=r.status, lo=r.eaten_earliest,
                 hi=r.eaten_latest, ingredients=tuple(r.ingredients or ()), question_id=r.question_id,
                 fact_id=str(r.id), precision=r.time_precision) for r in rows]


def apply_facts(cands: list[Candidate], facts: Iterable[Fact], use_intake: bool = True,
                use_ingredients: bool = True) -> list[Candidate]:
    """사실을 후보에 반영한 새 목록. 원래 후보는 바꾸지 않는다(같은 사실을 두 번 세지 않음)."""
    by_key: dict[str, list[Fact]] = {}
    for f in facts:
        by_key.setdefault(f.key, []).append(f)
    out = []
    for c in cands:
        fs = by_key.get(c.key, [])
        c2 = replace(c, exposures=list(c.exposures), ingredients=list(c.ingredients),
                     confirmed_not_used=list(c.confirmed_not_used))
        intake = [f for f in fs if f.fact_type == "INTAKE"]
        if use_intake and intake:
            statuses = {f.status for f in intake}
            if "NOT_EATEN" in statuses:
                c2.intake = "NOT_EATEN"
            elif statuses & {"EATEN", "PARTIAL"}:
                c2.intake = "PARTIAL" if statuses == {"PARTIAL"} else "EATEN"
                times = [Exposure(f.lo, f.hi, "confirmed") for f in intake if f.status in ("EATEN", "PARTIAL")]
                known = [t for t in times if t.lo is not None]
                if known:
                    c2.exposures = known
                elif c.kind == "cook":
                    # 먹었지만 시각은 모름 → 조리 시각 이후 어느 때 (구간 상한은 분석 시 증상 시각으로 자름)
                    c2.exposures = [Exposure(c.record_at, None, "eaten_after_cook")]
            elif statuses == {"UNKNOWN"}:
                c2.intake = "UNKNOWN" if c.kind == "cook" else c.intake
        ingr = [f for f in fs if f.fact_type == "INGREDIENTS"]
        if use_ingredients and ingr:
            confirmed = {normalize(x) for f in ingr for x in f.ingredients}
            names = [x for f in ingr for x in f.ingredients]
            for p in c.planned_only:
                if normalize(p) not in confirmed:
                    c2.confirmed_not_used.append(p)
            c2.ingredients = [i for i in c2.ingredients if not (i.basis == "PLANNED" and normalize(i.name) not in confirmed)]
            c2.ingredients += [Ingredient(n, "CONFIRMED") for n in names
                               if normalize(n) not in {normalize(i.name) for i in c2.ingredients if i.basis != "PLANNED"}]
            c2.ingredients = [i if not (i.basis == "PLANNED" and normalize(i.name) in confirmed) else Ingredient(i.name, "CONFIRMED")
                              for i in c2.ingredients]
        out.append(c2)
    return out


# ── 원인별 근거 ─────────────────────────────────────────────────────────────────────
def explicit_typical(c: Cause) -> list[tuple[float, float, str]]:
    """'대부분'·'통상'이라고 명시한 일반 범위만 (같은 자료 전체 범위 안인 것)."""
    out = []
    for r in c.ranges:
        if r.typical_min_h is None or r.typical_max_h is None or not r.typical_valid:
            continue
        if "대부분" in r.raw or "통상" in r.raw:
            out.append((r.typical_min_h, r.typical_max_h, r.source))
    return out


def time_tier(lo: float | None, hi: float | None, c: Cause) -> str:
    if lo is None or hi is None:
        return "T6"
    if hi < c.analysis_min_h or lo > c.analysis_max_h:
        return "T5"
    if lo < c.analysis_min_h or hi > c.analysis_max_h:
        return "T3"
    typical = explicit_typical(c)
    if any(not (hi < a or lo > b) for a, b, _ in typical):
        return "T1"
    full = [r for r in c.ranges if r.min_h is not None]
    if all(r.min_h <= lo and hi <= r.max_h for r in full):
        return "T2" if typical else "T2N"
    return "T4"


def time_geq(a: str, b: str) -> bool:
    if a == b:
        return True
    if "T6" in (a, b):
        return False
    if {a, b} in ({"T2N", "T1"}, {"T2N", "T2"}):
        return False  # 일반 범위 자료가 없는 원인과는 비교하지 않음
    return T_ORDER[a] >= T_ORDER[b]


def symptom_state(present: set[str], c: Cause) -> str:
    comparable = present & set(COMPARABLE)
    if not comparable:
        return "INSUFFICIENT"
    matched = comparable & c.all_symptoms
    if not matched:
        return "DIFFERENT"
    return "MATCH" if matched == comparable else "PARTIAL"


def sym_geq(a: str, b: str) -> bool:
    if a == b:
        return True
    if "INSUFFICIENT" in (a, b):
        return False
    return S_ORDER[a] >= S_ORDER[b]


def food_geq(a: str, b: str) -> bool:
    return a == "MATCH" or b != "MATCH"


@dataclass
class CauseEvidence:
    cause_id: str
    name: str
    time: str
    symptom: str
    food: str
    food_matched: list[str]
    food_basis: list[str]
    typical_sources: list[str]

    def geq(self, o: "CauseEvidence", use_symptoms: bool) -> bool:
        return (time_geq(self.time, o.time) and food_geq(self.food, o.food)
                and (not use_symptoms or sym_geq(self.symptom, o.symptom)))


@dataclass
class CandidateResult:
    cand: Candidate
    elapsed: list[tuple[float | None, float | None]]
    groups: dict[str, list[str]]  # 식품군 → 근거 종류 목록
    evidence: list[CauseEvidence]
    layer: int = 0
    excluded: str | None = None  # NOT_EATEN / AFTER_ONSET
    unknowns: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def best_time(self) -> str:
        ts = [e.time for e in self.evidence]
        return max(ts, key=lambda t: T_ORDER.get(t, 0)) if ts else "T6"

    def geq(self, o: "CandidateResult", use_symptoms: bool) -> bool:
        return all(any(e.geq(w, use_symptoms) for e in self.evidence) for w in o.evidence)


@dataclass
class M11Result:
    mode: str
    use_symptoms: bool
    lexicon_version: str
    onset_precision: str
    onset_earliest: datetime | None
    onset_latest: datetime | None
    window_hours: float
    present: list[str]
    absent: list[str]
    layers: list[list[CandidateResult]]
    time_unknown: list[CandidateResult]
    excluded: list[CandidateResult]
    out_of_window: int
    abstain: bool
    abstain_reason: str | None
    red_flags: list[str]
    non_food_notes: list[str]
    kb_version: str
    limits: list[str] = field(default_factory=lambda: list(LIMITS))

    def groups_for_eval(self) -> list[list[CandidateResult]]:
        g = [list(x) for x in self.layers]
        if self.time_unknown:
            g.append(list(self.time_unknown))
        return g


def _groups_of(c: Candidate, lex: Lexicon, provenance: bool) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not provenance:  # C3: M1 과 같은 방식(이름 + 재료 이름을 이어 붙여 단어 목록 대조)
        text = " ".join([c.name, *(i.name for i in c.ingredients if i.basis != "PLANNED")])
        for g in lex.groups_of(text):
            out.setdefault(g, []).append("NAME")
        return out
    blocked = {normalize(x) for x in c.confirmed_not_used}
    for i in c.ingredients:
        if normalize(i.name) in blocked:
            continue
        for g in lex.groups_of(i.name):
            out.setdefault(g, [])
            if i.basis not in out[g]:
                out[g].append(i.basis)
    for g in lex.groups_of(c.name):
        if g not in out and not any(g in lex.groups_of(b) for b in c.confirmed_not_used):
            out[g] = ["NAME"]
    return out


def _food(groups: dict[str, list[str]], c: Cause) -> tuple[str, list[str], list[str]]:
    specific = c.group_codes - {"WATER"}
    if not specific:
        return "NOT_SPECIFIED", [], []
    if not groups:
        return "UNKNOWN", [], []
    matched = sorted(set(groups) & specific)
    if not matched:
        return "NO_MATCH", [], []
    basis = sorted({b for g in matched for b in groups[g]})
    return "MATCH", matched, basis


def _layers(results: list[CandidateResult], use_symptoms: bool, extra_geq=None) -> list[list[CandidateResult]]:
    """비지배 층 나누기. extra_geq(x, y) 가 있으면 그 조건도 함께(C7)."""
    def geq(x, y):
        return x.geq(y, use_symptoms) and (extra_geq is None or extra_geq(x, y))

    remaining = list(results)
    layers = []
    while remaining:
        top = [x for x in remaining if not any(geq(y, x) and not geq(x, y) for y in remaining if y is not x)]
        if not top:  # 안전장치 (순환 없음이 보장되지만 무한 반복 방지)
            top = list(remaining)
        layers.append(top)
        remaining = [x for x in remaining if x not in top]
    return layers


def _m0_rank(r: CandidateResult) -> int:
    return M0_LEVEL.get(r.cand.m0_level or "", 0)


def abstains(groups: Sequence[Sequence]) -> tuple[bool, str | None]:
    """판단 보류(평가 규칙과 같음): 후보 0개 / 1순위 묶음 3개 이상 / 후보 2개 이상인데 1순위 묶음 = 후보 전체."""
    n = sum(len(g) for g in groups)
    if n == 0:
        return True, "비교할 식사 기록이 없어요"
    top = len(groups[0])
    if top >= 3:
        return True, f"근거가 비슷한 식사 기록이 {top}개라 지금 정보로는 구별하기 어려워요"
    if n >= 2 and top == n:
        return True, "모든 식사 기록의 근거가 비슷해서 구별하기 어려워요"
    return False, None


def analyze(cands: list[Candidate], log: SymptomLog, mode: str = "C8", *, kb: Kb | None = None,
            lexicon: Lexicon | None = None, use_symptoms: bool = False, base_for_c8: str = "C4",
            now: datetime | None = None) -> M11Result:
    """mode: C3(시간 근거 개선) / C4(+식품군 근거 종류) / C5(의학 우선 + M0 단계 보조) / C6(M0 단계 우선 + 의학 보조)
    / C7(두 근거 비지배) / C8(base_for_c8 + 실제 섭취 기록). 후보는 apply_facts 를 거친 것(C8)이나 거치지 않은 것(C3~C7).
    use_symptoms: 증상 일치를 순위 비교에 넣을지 (val 에서 정한 값을 쓴다). False 면 증상은 설명에만 쓴다."""
    if mode not in MODES:
        raise ValueError(mode)
    kb = kb or load_kb()
    from app.services.foodborne_kb import load_lexicon_v11
    lex = lexicon or (load_lexicon() if mode == "C3" else load_lexicon_v11())
    provenance = mode != "C3"
    now = now or datetime.now(UTC)
    precision, earliest, latest = onset_interval(log)
    window = kb.window_hours
    present = set(log.symptoms or [])
    absent = set(log.absent_symptoms or []) - present
    upper = latest or log.occurred_at or now
    rule = base_for_c8 if mode == "C8" else mode

    results, excluded, out_of_window = [], [], 0
    for c in cands:
        if c.intake == "NOT_EATEN" and mode == "C8":
            excluded.append(CandidateResult(c, [], {}, [], excluded="NOT_EATEN"))
            continue
        exps = []
        for e in c.exposures:
            hi = e.hi if e.hi is not None else (upper if e.lo is not None else None)
            exps.append((e.lo, min(hi, upper) if hi else hi, e.basis))
        if exps and all(lo is not None and lo > upper for lo, _, _ in exps):
            excluded.append(CandidateResult(c, [], {}, [], excluded="AFTER_ONSET"))
            continue
        if exps and all(lo is not None and (upper - lo).total_seconds() / 3600 > window for lo, _, _ in exps):
            out_of_window += 1
            continue
        unknowns = []
        elapsed = []
        for lo_at, hi_at, basis in exps:
            if earliest is None or latest is None or lo_at is None:
                elapsed.append((None, None))
                continue
            lo = max(0.0, (earliest - (hi_at or lo_at)).total_seconds() / 3600)
            hi = (latest - lo_at).total_seconds() / 3600
            elapsed.append((lo, hi))
        if earliest is None:
            unknowns.append("증상 시작 시각을 몰라 시간 비교를 하지 않았어요")
        bases = {b for _, _, b in exps}
        if "recorded" in bases:
            unknowns.append("냉장고 기록 시각은 '먹었다고 누른 시각'이라 실제로 먹은 시각과 다를 수 있어요")
        if c.kind == "cook" and (mode != "C8" or c.intake == "UNKNOWN"):
            unknowns.append("'이 요리 했어요'는 조리 기록이에요. 실제로 먹었는지·언제 먹었는지는 확인되지 않았어요")
        if "eaten_after_cook" in bases:
            unknowns.append("먹은 시각을 몰라 조리한 뒤부터 증상 시작까지 전체를 비교했어요")
        groups = _groups_of(c, lex, provenance)
        if not groups:
            unknowns.append("어떤 식품군인지 알 수 없어요")
        if c.planned_only and provenance:
            unknowns.append(f"레시피에 있지만 실제로 넣었는지 모르는 재료: {', '.join(c.planned_only[:4])}")
        evidence = []
        for cause in kb.causes:
            tiers = [time_tier(lo, hi, cause) for lo, hi in elapsed] or ["T6"]
            known = [t for t in tiers if t != "T6"]
            best = max(known, key=lambda t: T_ORDER[t]) if known else "T6"  # 한 원인 안에서는 순서가 정해져 있음
            sstate = symptom_state(present, cause)
            fstate, fm, fb = _food(groups, cause)
            evidence.append(CauseEvidence(cause.id, cause.name_ko, best, sstate, fstate, fm, fb,
                                          sorted({s for _, _, s in explicit_typical(cause)})))
        results.append(CandidateResult(c, elapsed, groups, evidence, unknowns=unknowns))

    timed = [r for r in results if any(e.time != "T6" for e in r.evidence)]
    unknown_t = [r for r in results if r not in timed]

    if rule in ("C3", "C4"):
        layers = _layers(timed, use_symptoms)
    elif rule == "C5":
        layers = []
        for layer in _layers(timed, use_symptoms):
            for lv in sorted({_m0_rank(r) for r in layer}, reverse=True):
                layers.append([r for r in layer if _m0_rank(r) == lv])
    elif rule == "C6":
        layers = []
        for lv in sorted({_m0_rank(r) for r in timed}, reverse=True):
            layers += _layers([r for r in timed if _m0_rank(r) == lv], use_symptoms)
    elif rule == "C7":
        layers = _layers(timed, use_symptoms, extra_geq=lambda x, y: _m0_rank(x) >= _m0_rank(y))
    else:
        raise ValueError(rule)

    # 근거 충돌 표시: 의학적 근거 1층인데 M0 단계가 낮음 / M0 높음인데 의학적 근거 1층이 아님
    med_top = set(id(r) for r in (_layers(timed, use_symptoms)[0] if timed else []))
    max_m0 = max((_m0_rank(r) for r in timed), default=0)
    for r in timed:
        if id(r) in med_top and _m0_rank(r) < max_m0 and max_m0 == 3:
            r.conflicts.append("시간·식품군 근거는 앞쪽이지만, 기존 식품 관리 규칙에서 더 확인할 점이 있는 다른 식사가 있어요")
        if id(r) not in med_top and _m0_rank(r) == 3:
            r.conflicts.append("식품 관리 측면(기한·보관 등)에서 확인할 사항이 있지만, 시간·식품군 근거는 다른 식사보다 약해요")
        if r.best_time in ("T5", "T3") and r.cand.m0_level == "높음":
            r.conflicts.append("식품 관리 측면에서 확인할 사항이 있지만, 기록된 섭취 시각은 현재 적용한 잠복기 자료와 겹치지 않아요")
        if r.cand.kind == "cook" and r.cand.intake == "UNKNOWN" and r.best_time in ("T1", "T2", "T2N"):
            r.conflicts.append("시간 조건은 겹치지만 실제 섭취 여부와 시각이 확인되지 않았어요")

    for i, layer in enumerate(layers, start=1):
        for r in layer:
            r.layer = i
    for r in unknown_t:
        r.layer = len(layers) + 1
    eval_groups = [list(x) for x in layers] + ([unknown_t] if unknown_t else [])
    ab, reason = abstains(eval_groups)

    from app.services.symptom_m1 import _red_flags
    notes = []
    if log.contact_with_sick == "YES":
        spread = [c.name_ko for c in kb.causes if c.secondary_infection]
        notes.append("가까운 사람도 비슷한 증상이 있다고 기록했어요. 공식 자료상 사람 사이에서도 옮을 수 있는 원인"
                     f"({', '.join(spread)})이 있어 음식만의 문제가 아닐 수 있어요.")
    return M11Result(mode=mode, use_symptoms=use_symptoms, lexicon_version=lex.version, onset_precision=precision,
                     onset_earliest=earliest, onset_latest=latest, window_hours=window, present=sorted(present),
                     absent=sorted(absent), layers=layers, time_unknown=unknown_t, excluded=excluded,
                     out_of_window=out_of_window, abstain=ab, abstain_reason=reason, red_flags=_red_flags(log, kb),
                     non_food_notes=notes, kb_version=kb.version)


def attach_m0(cands: list[Candidate], m0_suspects: Sequence) -> None:
    """M0 결과(Suspect 목록)를 후보에 붙인다. 요리 한 번(재료 여러 개)은 재료 중 가장 높은 단계.
    M0 의 근거 수·시간·이름 정렬은 쓰지 않는다(단계와 근거 문구만)."""
    by_item: dict[str, list] = {}
    for s in m0_suspects:
        by_item.setdefault(str(s.item_id), []).append(s)
    for c in cands:
        found = [s for i in c.item_ids for s in by_item.get(i, [])]
        if not found:
            continue
        best = max(found, key=lambda s: M0_LEVEL[s.level])
        c.m0_level = best.level
        c.m0_reasons = sorted({r.text for s in found for r in s.reasons if r.code != "no_expiry"})


def load_for_symptom(db: Session, user: User, log: SymptomLog) -> tuple[list[Candidate], list[Fact]]:
    from app.services.symptom_check import check
    cands = load_candidates(db, user)
    facts = facts_from_db(db, user)
    kb = load_kb()
    m0 = check(db, user, log, window=timedelta(hours=kb.window_hours))
    attach_m0(cands, m0.suspects)
    return cands, facts


def new_id() -> str:
    return str(uuid.uuid4())

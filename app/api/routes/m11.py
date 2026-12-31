"""M1.1 — 식사 기록 확인(실제 섭취 여부·시각)과 확인할 식사 이력 + 한 번에 하나씩 추가 질문 (진단 아님, 확률 없음).

- GET  /meal-facts/records          최근 10일 기록과 섭취 확인 상태 (불편감 동의 없이도 사용: 식사 기록 정리 기능)
- POST /meal-facts/intake           실제 섭취 여부·시각 기록/수정 (이전 값은 superseded 로 이력 보존, 재고는 건드리지 않음)
- GET  /symptoms/{id}/m11           M1.1 결과 + 다음 질문 (불편감 동의 필요)
- POST /symptoms/{id}/m11/answer    질문 답 저장 → 다시 분석 → 답이 결과에 준 영향
건강정보를 외부로 보내지 않고 로그에 남기지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.core.enums import DiningType
from app.db.session import get_db
from app.models import MealFact, MealLog, SymptomLog, User
from app.services import m11_questions as Q
from app.services.foodborne_kb import load_kb
from app.services.symptom_m11 import (
    FOOD_BASIS_TEXT,
    T_TEXT,
    CandidateResult,
    M11Result,
    analyze,
    apply_facts,
    facts_from_db,
    load_candidates,
    load_for_symptom,
)

router = APIRouter(tags=["m11"])

# val 에서 고정 규칙으로 고른 설정 (docs/m11/M11_REPORT.md): C8 = C6(M0 단계 우선 + 의학 근거 보조) + 섭취 기록, 증상 비교 켬
MODE_KW = {"mode": "C8", "base_for_c8": "C6", "use_symptoms": True}
QUESTION_STRATEGY = "Q3"
INTAKE_LABEL = {"RECORD": "먹었다고 기록함", "EATEN": "실제로 먹음", "PARTIAL": "일부 먹음", "NOT_EATEN": "먹지 않음",
                "UNKNOWN": "먹었는지 확인 안 됨"}
KIND_LABEL = {"cook": "이 요리 했어요(조리 기록)", "fridge": "냉장고 재료 먹음", "meal": "먹은 것 기록"}
EXCLUDE_TEXT = {"NOT_EATEN": "먹지 않았다고 확인해 직접 섭취 후보에서 뺐어요 (같이 둔 다른 음식과의 접촉 가능성까지 부정하는 것은 아니에요)",
                "AFTER_ONSET": "증상이 시작된 뒤에 먹은 기록이에요"}


class IntakeIn(BaseModel):
    record_kind: Literal["cook", "fridge", "meal"]
    record_ref: str = Field(min_length=1, max_length=64)
    status: Literal["EATEN", "PARTIAL", "NOT_EATEN", "UNKNOWN"]
    precision: Literal["EXACT", "RANGE", "DATE", "UNKNOWN", "SAME_AS_RECORD"] = "UNKNOWN"
    times: list[datetime] = Field(default_factory=list, max_length=6)  # EXACT: 먹은 시각들(여러 번)
    earliest: datetime | None = None  # RANGE
    latest: datetime | None = None
    date: str | None = None  # DATE: YYYY-MM-DD (사용자 시간대 날짜)

    @model_validator(mode="after")
    def _check(self) -> "IntakeIn":
        now = datetime.now(UTC) + timedelta(minutes=5)
        for t in [*self.times, self.earliest, self.latest]:
            if t is not None and (t.tzinfo is None or t > now):
                raise ValueError("미래 시각이나 시간대 없는 시각은 기록할 수 없어요.")
        if self.precision == "RANGE" and not (self.earliest and self.latest and self.earliest <= self.latest):
            raise ValueError("시간 범위의 시작과 끝을 확인해 주세요.")
        if self.precision == "EXACT" and self.status in ("EATEN", "PARTIAL") and not self.times:
            raise ValueError("먹은 시각을 골라 주세요.")
        if self.precision == "DATE":
            try:
                datetime.strptime(self.date or "", "%Y-%m-%d")
            except ValueError:
                raise ValueError("날짜 형식이 올바르지 않아요.") from None
        return self


class RecordOut(BaseModel):
    key: str
    kind: str
    kind_label: str
    ref: str
    name: str
    record_at: datetime
    intake: str
    intake_label: str
    eaten_times: list[list[datetime | None]]
    ingredients: list[dict]


class EvidenceOut(BaseModel):
    cause: str
    time: str
    time_text: str
    symptom: str
    food: str
    food_matched: list[str]
    food_basis: list[str]


class CandidateOut(BaseModel):
    key: str
    kind_label: str
    name: str
    layer: int
    intake_label: str
    exposures: list[list[datetime | None]]
    elapsed: list[list[float | None]]
    time_summary: list[str]
    groups: dict[str, list[str]]
    ingredients: list[str]
    m0_level: str | None
    m0_reasons: list[str]
    evidence: list[EvidenceOut]
    unknowns: list[str]
    conflicts: list[str]


class QuestionOut(BaseModel):
    qid: str
    qtype: str
    text: str
    options: list[str]
    record_at: datetime | None
    choices: list[str]  # 재료 질문: 고를 수 있는 재료 이름(기록된 재료·레시피 재료만, 추정 생성 없음)


class M11Out(BaseModel):
    version: str
    demo: bool  # 시연용 계정(users.demo_seeded_at) — 화면에 '모의 사례' 표시
    rule: str
    abstain: bool
    abstain_reason: str | None
    layers: list[list[CandidateOut]]
    time_unknown: list[CandidateOut]
    excluded: list[dict]
    out_of_window: int
    red_flags: list[str]
    seek_care: list[str]
    non_food_notes: list[str]
    limits: list[str]
    question: QuestionOut | None
    question_end_reason: str | None
    answered: int
    effect: str | None = None
    notice: str


class AnswerIn(BaseModel):
    qid: str = Field(min_length=3, max_length=120)
    value: Literal["YES_SAME", "LATER", "NO", "DK", "SAME", "ENTER", "ADD", "SKIP"]
    times: list[datetime] = Field(default_factory=list, max_length=6)
    ingredients: list[str] = Field(default_factory=list, max_length=20)
    meal_name: str | None = Field(default=None, max_length=60)
    ranges: list[list[datetime]] = Field(default_factory=list, max_length=6)  # M1.3: [시작, 끝] 시간대로 답(정확한 시각 대신)
    meal_at: datetime | None = None


def _ensure_ref(db: Session, user: User, kind: str, ref: str) -> None:
    keys = {c.key for c in load_candidates(db, user)}
    if f"{kind}:{ref}" not in keys:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="기록을 찾을 수 없습니다.")


def _supersede(db: Session, user: User, kind: str, ref: str, fact_type: str) -> None:
    db.execute(sa.update(MealFact).where(MealFact.user_id == user.id, MealFact.record_kind == kind,
                                         MealFact.record_ref == ref, MealFact.fact_type == fact_type,
                                         MealFact.superseded_at.is_(None)).values(superseded_at=datetime.now(UTC)))


def _records(db: Session, user: User, days: int = 10) -> list[RecordOut]:
    since = datetime.now(UTC) - timedelta(days=days)
    cands = apply_facts(load_candidates(db, user), facts_from_db(db, user))
    out = []
    for c in cands:
        if c.record_at < since:
            continue
        times = [[e.lo, e.hi] for e in c.exposures if e.basis == "confirmed"]
        out.append(RecordOut(key=c.key, kind=c.kind, kind_label=KIND_LABEL[c.kind], ref=c.ref, name=c.name,
                             record_at=c.record_at, intake=c.intake, intake_label=INTAKE_LABEL[c.intake],
                             eaten_times=times,
                             ingredients=[{"name": i.name, "basis": FOOD_BASIS_TEXT[i.basis]} for i in c.ingredients]))
    return sorted(out, key=lambda r: r.record_at, reverse=True)


@router.get("/meal-facts/records", response_model=list[RecordOut])
def records(days: int = 10, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[RecordOut]:
    return _records(db, user, max(1, min(days, 14)))


@router.post("/meal-facts/intake", response_model=list[RecordOut])
def record_intake(body: IntakeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[RecordOut]:
    """실제 섭취 기록. 냉장고 재고·요리 기록은 바꾸지 않는다(같은 재료를 다시 입력하지 않고, 다시 차감하지 않음)."""
    _ensure_ref(db, user, body.record_kind, body.record_ref)
    _supersede(db, user, body.record_kind, body.record_ref, "INTAKE")
    base = dict(user_id=user.id, record_kind=body.record_kind, record_ref=body.record_ref, fact_type="INTAKE",
                status=body.status, source="direct", purpose="GENERAL")
    if body.status in ("NOT_EATEN", "UNKNOWN") or body.precision == "UNKNOWN":
        db.add(MealFact(**base, time_precision="UNKNOWN" if body.status in ("EATEN", "PARTIAL") else None))
    elif body.precision == "SAME_AS_RECORD":
        at = next(c.record_at for c in load_candidates(db, user) if c.key == f"{body.record_kind}:{body.record_ref}")
        db.add(MealFact(**base, time_precision="EXACT", eaten_earliest=at, eaten_latest=at))
    elif body.precision == "EXACT":
        for t in body.times:
            db.add(MealFact(**base, time_precision="EXACT", eaten_earliest=t, eaten_latest=t))
    elif body.precision == "RANGE":
        db.add(MealFact(**base, time_precision="RANGE", eaten_earliest=body.earliest, eaten_latest=body.latest))
    else:  # DATE: 그 날 하루 전체 (사용자 시간대)
        from zoneinfo import ZoneInfo
        d = datetime.strptime(body.date, "%Y-%m-%d").replace(tzinfo=ZoneInfo(user.timezone or "Asia/Seoul"))
        end = min(d + timedelta(days=1) - timedelta(seconds=1), datetime.now(UTC))
        if d > datetime.now(UTC):
            raise HTTPException(status_code=422, detail="미래 날짜는 기록할 수 없어요.")
        db.add(MealFact(**base, time_precision="DATE", eaten_earliest=d, eaten_latest=end))
    db.commit()
    return _records(db, user)


def _cand_out(r: CandidateResult) -> CandidateOut:
    c = r.cand
    kb = load_kb()
    names = {x.id: x.name_ko for x in kb.causes}
    ev = [e for e in r.evidence if e.time not in ("T5",)]
    order = {"T1": 0, "T2": 1, "T2N": 1, "T4": 2, "T3": 3, "T6": 4}
    ev.sort(key=lambda e: (order.get(e.time, 9), e.food != "MATCH"))
    summary = []
    for t in ("T1", "T2", "T2N", "T4", "T3"):
        hit = [names[e.cause_id] for e in r.evidence if e.time == t]
        if hit:
            summary.append(f"{T_TEXT[t]}: {', '.join(hit)}")
    if not summary:
        summary.append(T_TEXT["T6"] if all(e.time == "T6" for e in r.evidence) else T_TEXT["T5"])
    return CandidateOut(
        key=c.key, kind_label=KIND_LABEL[c.kind], name=c.name, layer=r.layer, intake_label=INTAKE_LABEL[c.intake],
        exposures=[[e.lo, e.hi] for e in c.exposures], elapsed=[[lo, hi] for lo, hi in r.elapsed],
        time_summary=summary, groups={kb.food_groups.get(g, g): [FOOD_BASIS_TEXT[b] for b in bs] for g, bs in r.groups.items()},
        ingredients=[f"{i.name} ({FOOD_BASIS_TEXT[i.basis]})" for i in c.ingredients],
        m0_level=c.m0_level, m0_reasons=c.m0_reasons,
        evidence=[EvidenceOut(cause=names[e.cause_id], time=e.time, time_text=T_TEXT[e.time], symptom=e.symptom,
                              food=e.food, food_matched=[kb.food_groups.get(g, g) for g in e.food_matched],
                              food_basis=[FOOD_BASIS_TEXT[b] for b in e.food_basis]) for e in ev],
        unknowns=r.unknowns, conflicts=r.conflicts)


def _session(db: Session, user: User, log: SymptomLog) -> tuple[Q.Session, M11Result]:
    cands, facts = load_for_symptom(db, user, log)
    sess = Q.Session(cands, facts, asked=[f.question_id for f in facts if f.question_id])
    return sess, analyze(sess.candidates(), log, **MODE_KW)


def _out(db: Session, user: User, log: SymptomLog, effect: str | None = None) -> M11Out:
    from app.services.symptom_check import NOTICE
    sess, res = _session(db, user, log)
    onset = res.onset_latest or log.occurred_at
    answered = len(set(sess.asked))
    q = Q.choose(QUESTION_STRATEGY, sess, res, log, MODE_KW, onset) if answered < Q.MAX_QUESTIONS else None
    end = None
    if q is None:
        end = ("추가 질문을 마쳤어요." if answered >= Q.MAX_QUESTIONS else
               "지금 기록으로는 더 물어봐도 확인 순서가 바뀌지 않아요. 확인할 식사 이력 정리를 마쳤어요.")
    choices: list[str] = []
    if q and q.qtype == "INGR":
        c = next(c for c in sess.base + sess.added if c.key == q.key)
        choices = list(dict.fromkeys([i.name for i in c.ingredients]))
    kb = load_kb()
    rec = {c.key: c.record_at for c in sess.base}
    return M11Out(
        version="M1.1", demo=user.demo_seeded_at is not None, rule="C8(C6+섭취 기록), 증상 비교 포함", abstain=res.abstain, abstain_reason=res.abstain_reason,
        layers=[[_cand_out(r) for r in layer] for layer in res.layers],
        time_unknown=[_cand_out(r) for r in res.time_unknown],
        excluded=[{"key": r.cand.key, "name": r.cand.name, "reason": EXCLUDE_TEXT.get(r.excluded or "", "")}
                  for r in res.excluded],
        out_of_window=res.out_of_window, red_flags=res.red_flags,
        seek_care=[i["text_ko"] for i in kb.red_flags.get("items", [])], non_food_notes=res.non_food_notes,
        limits=res.limits,
        question=QuestionOut(qid=q.qid, qtype=q.qtype, text=q.text, options=list(q.options), record_at=rec.get(q.key),
                             choices=choices) if q else None,
        question_end_reason=end, answered=answered, effect=effect,
        notice=NOTICE.replace("원인 후보는 가능성 순서일 뿐이에요.", "확인 순서는 근거 종류에 따른 정리일 뿐 확률이 아니에요."))


@router.get("/symptoms/{symptom_id}/m11", response_model=M11Out)
def m11(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> M11Out:
    _require_consent(user)
    return _out(db, user, _own(db, user, symptom_id))


def _signature(res: M11Result) -> tuple:
    return Q._outcome(res)


@router.post("/symptoms/{symptom_id}/m11/answer", response_model=M11Out)
def answer(symptom_id: uuid.UUID, body: AnswerIn, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)) -> M11Out:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    sess, before = _session(db, user, log)
    pending = {q.qid: q for q in Q.generate(sess, before)}
    q = pending.get(body.qid)
    if q is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 답했거나 지금 물을 수 없는 질문이에요.")
    now = datetime.now(UTC) + timedelta(minutes=5)
    for t in [*body.times, body.meal_at]:
        if t is not None and (t.tzinfo is None or t > now):
            raise HTTPException(status_code=422, detail="미래 시각은 기록할 수 없어요.")
    names_before = {r.cand.key: r.cand.name for layer in before.groups_for_eval() for r in layer}
    write_confirm_answer(db, user, log, sess, q, body)
    db.commit()
    _, after = _session(db, user, log)
    effect = _effect(before, after, names_before)
    return _out(db, user, log, effect)


def _effect(before: M11Result, after: M11Result, names: dict[str, str]) -> str:
    if _signature(before) == _signature(after):
        return "답을 기록했어요. 확인 순서는 바뀌지 않았어요."
    parts = []
    gone = {r.cand.key for r in after.excluded} - {r.cand.key for r in before.excluded}
    for k in gone:
        parts.append(f"'{names.get(k, '기록')}'을(를) 직접 섭취 후보에서 뺐어요")
    lb = {r.cand.key: r.layer for g in before.groups_for_eval() for r in g}
    la = {r.cand.key: r.layer for g in after.groups_for_eval() for r in g}
    for k, v in la.items():
        if k not in lb:
            parts.append("새로 기록한 식사가 확인 대상에 들어왔어요")
        elif v != lb[k]:
            parts.append(f"'{names.get(k, '기록')}'의 확인 순서가 {lb[k]}번째 묶음 → {v}번째 묶음으로 바뀌었어요")
    return " · ".join(parts) or "확인 순서가 바뀌었어요."


def write_confirm_answer(db: Session, user: User, log: SymptomLog, sess, q, body: "AnswerIn") -> None:
    """확인형 질문 답을 meal_facts 에 저장 (M1.1·M1.2 공용). 재고는 건드리지 않는다."""
    kind, _, ref = q.key.partition(":")
    if body.value in ("DK", "SKIP") or (q.qtype == "MISSING" and body.value == "NO"):
        db.add(MealFact(user_id=user.id, record_kind="session" if q.key == "session" else kind,
                        record_ref=str(log.id) if q.key == "session" else ref, fact_type="ASKED",
                        status="NO" if body.value == "NO" else "DK", source="question", purpose="SYMPTOM", question_id=q.qid))
    elif q.qtype == "EATEN":
        _supersede(db, user, kind, ref, "INTAKE")
        cand = next(c for c in sess.base if c.key == q.key)
        base = dict(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INTAKE", source="question", purpose="SYMPTOM",
                    question_id=q.qid)
        if body.value == "NO":
            db.add(MealFact(**base, status="NOT_EATEN"))
        elif body.value == "YES_SAME":
            db.add(MealFact(**base, status="EATEN", time_precision="EXACT", eaten_earliest=cand.record_at,
                            eaten_latest=cand.record_at))
        elif body.times or body.ranges:
            for t in body.times:
                db.add(MealFact(**base, status="EATEN", time_precision="EXACT", eaten_earliest=t, eaten_latest=t))
            for r in body.ranges:
                _check_range(r)
                db.add(MealFact(**base, status="EATEN", time_precision="RANGE", eaten_earliest=r[0], eaten_latest=r[1]))
        else:
            db.add(MealFact(**base, status="EATEN", time_precision="UNKNOWN"))
    elif q.qtype == "TIME":
        _supersede(db, user, kind, ref, "INTAKE")
        cand = next(c for c in sess.base if c.key == q.key)
        times = [cand.record_at] if body.value == "SAME" else body.times
        for r in body.ranges if body.value != "SAME" else []:
            _check_range(r)
            db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INTAKE", status="EATEN",
                            time_precision="RANGE", eaten_earliest=r[0], eaten_latest=r[1], source="question",
                            purpose="SYMPTOM", question_id=q.qid))
        if not times and not body.ranges:
            raise HTTPException(status_code=422, detail="먹은 시각을 골라 주세요.")
        for t in times:
            db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INTAKE", status="EATEN",
                            time_precision="EXACT", eaten_earliest=t, eaten_latest=t, source="question", purpose="SYMPTOM", question_id=q.qid))
    elif q.qtype == "INGR":
        db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INGREDIENTS",
                        ingredients=[x.strip() for x in body.ingredients if x.strip()][:20], source="question", purpose="SYMPTOM",
                        question_id=q.qid))
    elif q.qtype == "MISSING":
        # M1.4: 예비 화면이 버튼식 선택기를 쓰면서 시간대(ranges)로도 받는다(시각을 지어내지 않음).
        # 불편감 분석 중 추가한 식사라 purpose=SYMPTOM(동의 철회 때 삭제) — 새 기록에만 적용, 예전 기록은 바꾸지 않음
        if not body.meal_name or not (body.meal_at or body.ranges):
            raise HTTPException(status_code=422, detail="먹은 음식 이름과 먹은 때를 골라 주세요.")
        if body.meal_at:
            db.add(MealLog(user_id=user.id, name=body.meal_name.strip(), eaten_at=body.meal_at, dining_type=DiningType.UNKNOWN,
                           eaten_precision="EXACT", purpose="SYMPTOM"))
        else:
            r = body.ranges[0]
            _check_range(r)
            db.add(MealLog(user_id=user.id, name=body.meal_name.strip(), eaten_at=r[0], eaten_latest=min(r[1], datetime.now(UTC)),
                           eaten_precision="RANGE", dining_type=DiningType.UNKNOWN, purpose="SYMPTOM"))
        db.add(MealFact(user_id=user.id, record_kind="session", record_ref=str(log.id), fact_type="ASKED", status="YES",
                        source="question", purpose="SYMPTOM", question_id=q.qid))


def _check_range(r: list[datetime]) -> None:
    now = datetime.now(UTC) + timedelta(minutes=5)
    if len(r) != 2 or r[0].tzinfo is None or r[1].tzinfo is None or r[0] > r[1] or r[0] > now:
        raise HTTPException(status_code=422, detail="먹은 시간대를 확인해 주세요.")

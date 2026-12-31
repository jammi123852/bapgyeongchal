"""식후 불편감 기록 + 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식 (민감정보, 별도 동의).

동의(POST /symptoms/consent) 없이는 기록하지 않는다. 동의를 끄면(DELETE) 기록을 전부 실제로 지운다.
결과는 진단이 아니다 — 응답에 항상 notice·seek_care 고정 문구를 넣는다.
"""

from __future__ import annotations

import uuid
from typing import Literal
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import SymptomType
from app.db.session import get_db
from app.models import SymptomLog, User
from app.services.risk_profile import profile
from app.services.foodborne_kb import load_kb
from app.services.symptom_check import CheckResult, check
from app.services.symptom_m1 import M1Result, analyze

router = APIRouter(prefix="/symptoms", tags=["symptoms"])


class ConsentStatus(BaseModel):
    enabled: bool
    consented_at: datetime | None


class SymptomCreate(BaseModel):
    symptoms: list[SymptomType] = Field(min_length=1, max_length=9)
    severity: int = Field(ge=1, le=5)  # severity_scale 3: 1 약함·2 보통·3 심함 / 5: 1~5
    severity_scale: Literal[3, 5] = 3
    hours_ago: int = Field(default=0, ge=0, le=72)  # 옛 방식: 불편감이 시작된 때 (지금부터 몇 시간 전)
    # M1 (선택): 실제 증상 시작 시각. 없으면 옛 방식(hours_ago)을 쓴다
    onset_at: datetime | None = None
    onset_precision: Literal["EXACT", "APPROX", "UNKNOWN"] | None = None
    onset_window_hours: int = Field(default=0, ge=0, le=24)  # APPROX 일 때 ± 시간
    # M1.3 간편 입력: '오늘 아침'·'어제' 같은 시간대(APPROX). 정확한 시각으로 저장하지 않고 구간 그대로 저장
    onset_from: datetime | None = None
    onset_to: datetime | None = None
    absent_symptoms: list[SymptomType] = Field(default_factory=list, max_length=9)  # 없었다고 고른 증상
    contact_with_sick: Literal["YES", "NO", "UNKNOWN"] | None = None
    ongoing: bool | None = None
    gi_duration_hours: int | None = Field(default=None, ge=0, le=720)

    @model_validator(mode="after")
    def _check(self) -> "SymptomCreate":
        if self.severity > self.severity_scale:
            raise ValueError("강도는 단계 수를 넘을 수 없어요")
        if self.onset_precision in ("EXACT", "APPROX") and self.onset_at is None and self.onset_from is None:
            raise ValueError("증상 시작 시각을 입력해 주세요")
        if self.onset_at is not None:
            if self.onset_at.tzinfo is None:
                raise ValueError("시각에 시간대가 필요해요")
            now = datetime.now(UTC)
            if self.onset_at > now + timedelta(minutes=5):
                raise ValueError("미래 시각은 기록할 수 없어요")
            if self.onset_at < now - timedelta(days=30):
                raise ValueError("30일보다 오래된 시각은 기록할 수 없어요")
        if (self.onset_from is None) != (self.onset_to is None):
            raise ValueError("시간대의 시작과 끝을 함께 보내 주세요")
        if self.onset_from is not None:
            now = datetime.now(UTC)
            if self.onset_from.tzinfo is None or self.onset_to.tzinfo is None:
                raise ValueError("시각에 시간대가 필요해요")
            if self.onset_from > self.onset_to:
                raise ValueError("시간대의 시작이 끝보다 늦어요")
            if self.onset_from > now + timedelta(minutes=5):
                raise ValueError("미래 시각은 기록할 수 없어요")
            if self.onset_from < now - timedelta(days=30):
                raise ValueError("30일보다 오래된 시각은 기록할 수 없어요")
            self.onset_precision = "APPROX"
        if set(self.symptoms) & set(self.absent_symptoms):
            raise ValueError("같은 증상을 '있음'과 '없음'에 함께 고를 수 없어요")
        return self


class SymptomOut(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    symptoms: list[SymptomType]
    severity: int
    severity_scale: int = 3
    onset_precision: str | None = None
    onset_earliest: datetime | None = None
    onset_latest: datetime | None = None
    absent_symptoms: list[SymptomType] = []
    contact_with_sick: str | None = None
    ongoing: bool | None = None
    gi_duration_hours: int | None = None


class ReasonOut(BaseModel):
    code: str
    text: str


class SuspectOut(BaseModel):
    item_id: uuid.UUID
    source: str  # fridge 냉장고 재료 / meal 먹은 것 기록
    rank: int  # 1~3 = 원인 후보 TOP3
    name: str
    last_eaten_at: datetime
    hours_before: int
    times_eaten: int
    level: str  # 높음 / 보통 / 낮음 (확인해 볼 순서, 원인 판정 아님)
    reasons: list[ReasonOut]
    dining_type: str | None
    advice: str | None  # 직접 조리: 남은 재료 확인 / 외식: 가게 조리·보관
    notes: list[str]  # 알아두기 (식중독 가능성 설명)


class CheckOut(BaseModel):
    symptom: SymptomOut
    window_start: datetime
    suspects: list[SuspectOut]
    care_day: int  # 증상 시작 후 며칠째
    care: list[str]  # 일자별 행동 안내 (진단 아님)
    notice: str
    seek_care: str


class ProfileItemOut(BaseModel):
    label: str
    count: int
    total: int


# ---------- M1 (공식 잠복기·증상·식품군 비교, 진단 아님) ----------

class CauseCheckOut(BaseModel):
    cause_id: str
    name: str
    time: str  # WITHIN 알려진 범위와 겹침 / PARTIAL 일부 겹침 / OUTSIDE 겹치지 않음 / TIME_UNKNOWN
    range_min_h: float
    range_max_h: float
    typical: bool | None  # 일반(대부분) 범위와 겹치는가 — 설명용
    symptom: str  # MATCH / PARTIAL / DIFFERENT / INSUFFICIENT
    symptom_matched: list[str]
    symptom_absent_main: list[str]
    food: str  # MATCH / NO_MATCH / UNKNOWN / NOT_SPECIFIED
    food_matched: list[str]


class MealCheckOut(BaseModel):
    record_id: str
    kind: str  # fridge_eaten / fridge_recipe / meal
    name: str
    at: datetime
    time_basis: str  # recorded 누른 시각 / eaten 먹은 시각
    eaten_confirmed: bool
    elapsed_lo_h: float | None
    elapsed_hi_h: float | None
    state: str  # TSF / TS / T / UNKNOWN / NONE
    state_label: str
    rank: int  # 같은 상태 = 같은 순위 (확인 순서, 확률 아님)
    groups: list[str]
    causes: list[CauseCheckOut]  # 시간이 겹치는 원인만 (OUTSIDE 는 개수만)
    outside_count: int
    unknowns: list[str]
    duplicates: int
    repeat_eaten: int
    repeat_followed: int


class AfterOnsetOut(BaseModel):
    record_id: str
    name: str
    at: datetime


class M1Out(BaseModel):
    variant: str
    symptom: SymptomOut
    onset_precision: str
    onset_earliest: datetime | None
    onset_latest: datetime | None
    window_hours: float
    meals: list[MealCheckOut]
    after_onset: list[AfterOnsetOut]
    out_of_window: int
    red_flags: list[str]  # 기록에 있는 위험 신호 — 식사 분석보다 먼저 보여 준다
    seek_care: list[str]  # 공식 자료의 진료 권고 신호 (항상)
    seek_care_source: str
    non_food_notes: list[str]
    limits: list[str]
    states: dict[str, str]
    kb_version: str
    notice: str


class TimelineItem(BaseModel):
    kind: str  # meal / symptom
    at: datetime
    label: str
    detail: str


class SourceOut(BaseModel):
    id: str
    title: str
    publisher: str
    published: str | None
    accessed: str
    url: str
    note: str


class CauseSourceOut(BaseModel):
    cause_id: str
    name: str
    range_min_h: float
    range_max_h: float
    ranges: list[str]  # "출처 p쪽: 원문"


class SourcesOut(BaseModel):
    kb_version: str
    rule_note: str
    sources: list[SourceOut]
    causes: list[CauseSourceOut]
    out_of_scope: list[str]
    warnings: list[str]


def _require_consent(user: User) -> None:
    if user.symptom_consent_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="불편감 기록 사용에 먼저 동의해 주세요.")


def _own(db: Session, user: User, symptom_id: uuid.UUID) -> SymptomLog:
    log = db.get(SymptomLog, symptom_id)
    if log is None or log.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="기록을 찾을 수 없습니다.")
    return log


def _out(log: SymptomLog) -> SymptomOut:
    return SymptomOut(id=log.id, occurred_at=log.occurred_at, symptoms=[SymptomType(s) for s in log.symptoms],
                      severity=log.severity, severity_scale=log.severity_scale or 3, onset_precision=log.onset_precision,
                      onset_earliest=log.onset_earliest, onset_latest=log.onset_latest,
                      absent_symptoms=[SymptomType(s) for s in (log.absent_symptoms or [])],
                      contact_with_sick=log.contact_with_sick, ongoing=log.ongoing,
                      gi_duration_hours=log.gi_duration_hours)


def _check_out(log: SymptomLog, result: CheckResult) -> CheckOut:
    return CheckOut(
        symptom=_out(log),
        window_start=result.window_start,
        suspects=[SuspectOut(item_id=s.item_id, source=s.source, rank=s.rank, name=s.name,
                             last_eaten_at=s.last_eaten_at, hours_before=s.hours_before, times_eaten=s.times_eaten,
                             level=s.level, reasons=[ReasonOut(code=r.code, text=r.text) for r in s.reasons],
                             dining_type=s.dining_type, advice=s.advice, notes=s.notes)
                  for s in result.suspects],
        care_day=result.care_day,
        care=result.care,
        notice=result.notice,
        seek_care=result.seek_care,
    )


def _m1_out(log: SymptomLog, r: M1Result) -> M1Out:
    from app.services.symptom_m1 import STATES, T_OUTSIDE
    from app.services.symptom_check import NOTICE
    kb = load_kb()
    meals = []
    for m in r.meals:
        timed = [c for c in m.causes if c.time != T_OUTSIDE]
        meals.append(MealCheckOut(
            record_id=m.record.id, kind=m.record.kind, name=m.record.name, at=m.record.at, time_basis=m.record.time_basis,
            eaten_confirmed=m.record.eaten_confirmed, elapsed_lo_h=m.elapsed_lo_h, elapsed_hi_h=m.elapsed_hi_h,
            state=m.state, state_label=STATES[m.state], rank=m.rank, groups=m.groups,
            causes=[CauseCheckOut(**{k: getattr(c, k) for k in CauseCheckOut.model_fields}) for c in timed],
            outside_count=len(m.causes) - len(timed), unknowns=m.unknowns, duplicates=m.duplicates,
            repeat_eaten=m.repeat_eaten, repeat_followed=m.repeat_followed))
    return M1Out(
        variant=r.variant, symptom=_out(log), onset_precision=r.onset_precision, onset_earliest=r.onset_earliest,
        onset_latest=r.onset_latest, window_hours=r.window_hours, meals=meals,
        after_onset=[AfterOnsetOut(record_id=a.id, name=a.name, at=a.at) for a in r.after_onset],
        out_of_window=r.out_of_window, red_flags=r.red_flags,
        seek_care=[i["text_ko"] for i in kb.red_flags.get("items", [])],
        seek_care_source=kb.sources.get(kb.red_flags.get("source", ""), {}).get("title", ""),
        non_food_notes=r.non_food_notes, limits=r.limits, states=STATES, kb_version=r.kb_version,
        notice=NOTICE.replace("원인 후보는 가능성 순서일 뿐이에요.", "확인 순서는 근거 종류에 따른 정리일 뿐 확률이 아니에요."),
    )


@router.get("/consent", response_model=ConsentStatus)
def consent_status(user: User = Depends(get_current_user)) -> ConsentStatus:
    return ConsentStatus(enabled=user.symptom_consent_at is not None, consented_at=user.symptom_consent_at)


@router.post("/consent", response_model=ConsentStatus)
def give_consent(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ConsentStatus:
    if user.symptom_consent_at is None:
        user.symptom_consent_at = datetime.now(UTC)
        db.commit()
    return ConsentStatus(enabled=True, consented_at=user.symptom_consent_at)


@router.delete("/consent", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_consent(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """동의 철회: 불편감 기록 + 분석 질문 답·기록 범위 확인(목적 SYMPTOM·목적 미기록) + 분석 중 추가하고
    '평소 식사 기록에도 저장'을 고르지 않은 식사(meal_logs.purpose=SYMPTOM)를 실제로 지운다.
    평소 식사 기록(요리 뒤 섭취 확인·남은 음식, purpose=GENERAL)·냉장고·기존 식사 기록은 남긴다.
    M1.4: 식후 상태 기록(meal_checks, 건강 관련)과 그 저장 요청 키(응답에 상태가 들어 있음)도 지운다."""
    from app.models import MealCheck, MealFact, MealLog, RequestKey
    db.execute(sa.delete(MealCheck).where(MealCheck.user_id == user.id))
    from app.models import CookContact  # M3: 분석 중 답한 조리도구 접촉 기록
    db.execute(sa.delete(CookContact).where(CookContact.user_id == user.id))
    # M2: 공동 식사에서 내 건강정보 공유도 끈다(공동 식사 참여·섭취 표시는 일반 기록이라 남김)
    from app.models import SharedMealMember
    db.execute(sa.update(SharedMealMember).where(SharedMealMember.user_id == user.id).values(health_share_at=None))
    db.execute(sa.delete(RequestKey).where(RequestKey.user_id == user.id, RequestKey.route == "check"))
    db.execute(sa.delete(MealFact).where(MealFact.user_id == user.id,
                                         sa.or_(MealFact.purpose.is_(None), MealFact.purpose != "GENERAL")))
    db.execute(sa.delete(MealLog).where(MealLog.user_id == user.id, MealLog.purpose == "SYMPTOM"))
    db.execute(sa.delete(SymptomLog).where(SymptomLog.user_id == user.id))
    user.symptom_consent_at = None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("", response_model=CheckOut, status_code=status.HTTP_201_CREATED)
def create(body: SymptomCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CheckOut:
    """불편감을 기록하고 바로 그 전 3일 안에 먹은 음식을 정리해 돌려준다."""
    _require_consent(user)
    now = datetime.now(UTC)
    earliest = latest = None
    if body.onset_from is not None:
        earliest, latest = body.onset_from, min(body.onset_to, now)
        occurred = earliest + (latest - earliest) / 2  # 기존 3일 확인(M0)용 기준점: 구간 가운데(구간 자체는 그대로 저장)
    elif body.onset_precision == "UNKNOWN":
        occurred = now  # 모를 때: M0 는 옛 방식처럼 기록 시각 기준, M1 은 시간 비교를 하지 않는다
    elif body.onset_at is not None:
        occurred = min(body.onset_at, now)
        w = timedelta(hours=body.onset_window_hours if body.onset_precision == "APPROX" else 0)
        earliest, latest = occurred - w, min(occurred + w, now)
    else:
        occurred = now - timedelta(hours=body.hours_ago)
    log = SymptomLog(
        user_id=user.id,
        occurred_at=occurred,
        symptoms=list(dict.fromkeys(s.value for s in body.symptoms)),
        severity=body.severity,
        severity_scale=body.severity_scale,
        onset_precision=body.onset_precision,
        onset_earliest=earliest,
        onset_latest=latest,
        absent_symptoms=list(dict.fromkeys(s.value for s in body.absent_symptoms)),
        contact_with_sick=body.contact_with_sick,
        ongoing=body.ongoing,
        gi_duration_hours=body.gi_duration_hours,
    )
    db.add(log)
    db.flush()
    result = check(db, user, log)
    db.commit()
    return _check_out(log, result)


@router.get("", response_model=list[SymptomOut])
def list_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SymptomOut]:
    _require_consent(user)
    logs = db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == user.id)
                      .order_by(SymptomLog.occurred_at.desc()).limit(30))
    return [_out(log) for log in logs]


@router.get("/profile", response_model=list[ProfileItemOut])
def risk_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ProfileItemOut]:
    """지난 불편감 기록들에서 원인 후보 TOP3 에 반복해서 오른 특징 (진단 아님)."""
    _require_consent(user)
    return [ProfileItemOut(label=p.label, count=p.count, total=p.total) for p in profile(db, user)]


@router.get("/m1/sources", response_model=SourcesOut)
def m1_sources() -> SourcesOut:
    """M1 이 쓰는 공식 자료·원인별 잠복기 원문·분석 제외 범위 (개인정보 없음)."""
    kb = load_kb()
    import json as _json
    from app.services.foodborne_kb import KB_PATH
    rule = _json.loads(KB_PATH.read_text(encoding="utf-8")).get("analysis_range_rule_note", "")
    return SourcesOut(
        kb_version=kb.version, rule_note=rule,
        sources=[SourceOut(id=k, title=v["title"], publisher=v["publisher"], published=v.get("published"),
                           accessed=v["accessed"], url=v["url"], note=v.get("note", "")) for k, v in kb.sources.items()],
        causes=[CauseSourceOut(cause_id=c.id, name=c.name_ko, range_min_h=c.analysis_min_h, range_max_h=c.analysis_max_h,
                               ranges=[f"{x.source}{f' p{x.page}' if x.page else ''}: {x.raw}" for x in c.ranges])
                for c in kb.causes],
        out_of_scope=[f"{o['name']} — {o['reason']}" for o in kb.out_of_scope],
        warnings=[f"{cid}: {w}" for cid, w in kb.warnings],
    )


@router.get("/{symptom_id}/m1", response_model=M1Out)
def m1(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> M1Out:
    """M1: 증상 시작 시각 기준 최대 10일(공식 잠복기 범위) 식사 기록을 시간·증상·식품군과 따로 비교 (진단 아님)."""
    _require_consent(user)
    log = _own(db, user, symptom_id)
    return _m1_out(log, analyze(db, user, log))


@router.get("/{symptom_id}/timeline", response_model=list[TimelineItem])
def timeline(symptom_id: uuid.UUID, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)) -> list[TimelineItem]:
    """식사 기록과 불편감 기록을 한 시간축으로 (증상 시작 10일 전 ~ 지금)."""
    from app.core.enums import SymptomType as _S
    from app.services.symptom_m1 import load_records
    _require_consent(user)
    log = _own(db, user, symptom_id)
    start = (log.onset_earliest or log.occurred_at) - timedelta(hours=load_kb().window_hours)
    labels = {"fridge_eaten": "냉장고 재료 먹음(누른 시각)", "fridge_recipe": "요리에 사용(조리 기록)", "meal": "먹은 것 기록"}
    items = [TimelineItem(kind="meal", at=r.at, label=r.name, detail=labels[r.kind])
             for r in load_records(db, user) if r.at >= start]
    # M1.1: 실제 섭취 확인 기록(먹은 시각·먹지 않음)을 같은 시간축에 함께 보여 준다
    from app.services.symptom_m11 import facts_from_db, load_candidates
    cand_names = {c.key: (c.name, c.record_at) for c in load_candidates(db, user)}
    for f in facts_from_db(db, user):
        if f.fact_type != "INTAKE" or f.key not in cand_names:
            continue
        name, rec_at = cand_names[f.key]
        if f.status == "NOT_EATEN" and rec_at >= start:
            items.append(TimelineItem(kind="intake", at=rec_at, label=name, detail="먹지 않았다고 확인함"))
        elif f.status in ("EATEN", "PARTIAL") and f.lo is not None and f.lo >= start:
            items.append(TimelineItem(kind="intake", at=f.lo, label=name,
                                      detail="실제로 먹은 시각(확인)" if f.lo == f.hi else "실제로 먹은 시간대(확인)"))
    names = {"STOMACH_PAIN": "복통", "DIARRHEA": "설사", "VOMITING": "구토", "NAUSEA": "메스꺼움", "FEVER": "발열",
             "BLOODY_STOOL": "혈변", "BLOATING": "복부팽만", "RASH": "두드러기·가려움", "HEARTBURN": "속쓰림", "OTHER": "기타"}
    for other in db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == user.id, SymptomLog.occurred_at >= start)):
        scale = other.severity_scale or 3
        items.append(TimelineItem(kind="symptom", at=other.occurred_at,
                                  label="·".join(names.get(_S(s).value, s) for s in other.symptoms),
                                  detail=f"강도 {other.severity}/{scale}" + (" (이번 기록)" if other.id == log.id else "")))
    return sorted(items, key=lambda i: i.at)


@router.get("/{symptom_id}/check", response_model=CheckOut)
def check_again(symptom_id: uuid.UUID, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> CheckOut:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    return _check_out(log, check(db, user, log))


@router.delete("/{symptom_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    db.delete(_own(db, user, symptom_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

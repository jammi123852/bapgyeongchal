"""식후 불편감 기록 + 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식 (민감정보, 별도 동의).

동의(POST /symptoms/consent) 없이는 기록하지 않는다. 동의를 끄면(DELETE) 기록을 전부 실제로 지운다.
결과는 진단이 아니다 — 응답에 항상 notice·seek_care 고정 문구를 넣는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import SymptomType
from app.db.session import get_db
from app.models import SymptomLog, User
from app.services.risk_profile import profile
from app.services.symptom_check import CheckResult, check

router = APIRouter(prefix="/symptoms", tags=["symptoms"])


class ConsentStatus(BaseModel):
    enabled: bool
    consented_at: datetime | None


class SymptomCreate(BaseModel):
    symptoms: list[SymptomType] = Field(min_length=1, max_length=6)
    severity: int = Field(ge=1, le=3)  # 1 약함 · 2 보통 · 3 심함
    hours_ago: int = Field(default=0, ge=0, le=72)  # 불편감이 시작된 때 (지금부터 몇 시간 전)


class SymptomOut(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    symptoms: list[SymptomType]
    severity: int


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
                      severity=log.severity)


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
    """동의 철회: 불편감 기록을 전부 실제로 지운다."""
    db.execute(sa.delete(SymptomLog).where(SymptomLog.user_id == user.id))
    user.symptom_consent_at = None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("", response_model=CheckOut, status_code=status.HTTP_201_CREATED)
def create(body: SymptomCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CheckOut:
    """불편감을 기록하고 바로 그 전 3일 안에 먹은 음식을 정리해 돌려준다."""
    _require_consent(user)
    log = SymptomLog(
        user_id=user.id,
        occurred_at=datetime.now(UTC) - timedelta(hours=body.hours_ago),
        symptoms=list(dict.fromkeys(s.value for s in body.symptoms)),
        severity=body.severity,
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

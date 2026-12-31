"""EXP-RECOVERY-02: 증상 경과 기록 + 상태별 식사 안내(배 아파요 결과 아래 영역).

- POST /symptoms/{id}/observations : 빠른 상태(더 심해졌어요·비슷해요·조금 나아졌어요·괜찮아졌어요·다시 아파요) + 선택 세부. 사진 없음.
- GET  /symptoms/{id}/observations : 기록 목록(지운 것 없음).
- GET  /symptoms/{id}/meal-guide   : 지금 상태 → 집에서 만들기(실제 레시피 엔진, 구매분별) · 사서 먹기 · 배달 메뉴 찾기.
추천은 기록을 만들지 않는다(GET). 실제로 먹었다는 기록은 기존 '먹은 것' 기록 경로로만.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.core.enums import InventoryStatus
from app.db.base import not_deleted
from app.db.session import get_db
from app.models import InventoryItem, Recipe, SymptomLog, SymptomObservation, User
from app.services import recovery_reco as RR
from app.services.symptom_m1 import onset_interval

router = APIRouter(tags=["recovery"])
RED_CODES = set(RR.FLAG_KO)


class ObsIn(BaseModel):
    quick: str | None = None
    observed_at: datetime | None = None
    pain: bool | None = None
    diarrhea: bool | None = None
    vomiting: bool | None = None
    loose_today: int | None = Field(default=None, ge=0, le=50)
    appetite: bool | None = None
    can_drink: bool | None = None
    can_cook: bool | None = None
    red_check: list[str] | None = None
    medical_checked: bool = False


def _obs_rows(db: Session, log: SymptomLog) -> list[SymptomObservation]:
    return list(db.scalars(sa.select(SymptomObservation).where(SymptomObservation.symptom_log_id == log.id).order_by(SymptomObservation.seq)))


def _to_obs(r: SymptomObservation) -> RR.Obs:
    return RR.Obs(observed_at=r.observed_at, entered_at=r.created_at, quick=r.quick, pain=r.pain, diarrhea=r.diarrhea, vomiting=r.vomiting,
                  loose_today=r.loose_today, appetite=r.appetite, can_drink=r.can_drink, can_cook=r.can_cook,
                  red_check=None if r.red_check is None else tuple(r.red_check), medical_checked=r.medical_checked)


def _loginfo(log: SymptomLog) -> RR.LogInfo:
    _, lo, hi = onset_interval(log)
    return RR.LogInfo(onset=hi or lo or log.occurred_at, symptoms=tuple(log.symptoms or ()))


@router.post("/symptoms/{symptom_id}/observations", status_code=status.HTTP_201_CREATED)
def add_observation(symptom_id: uuid.UUID, body: ObsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    now = datetime.now(UTC)
    if body.quick is not None and body.quick not in RR.QUICK_KO:
        raise HTTPException(status_code=422, detail="상태 값이 올바르지 않아요.")
    if body.red_check is not None and not set(body.red_check) <= RED_CODES:
        raise HTTPException(status_code=422, detail="위험 신호 값이 올바르지 않아요.")
    at = body.observed_at or now
    if at.tzinfo is None:
        raise HTTPException(status_code=422, detail="시각에 시간대가 필요해요.")
    if at > now + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="아직 오지 않은 시각은 기록할 수 없어요.")
    row = SymptomObservation(user_id=user.id, symptom_log_id=log.id, observed_at=at, quick=body.quick, pain=body.pain, diarrhea=body.diarrhea,
                             vomiting=body.vomiting, loose_today=body.loose_today, appetite=body.appetite, can_drink=body.can_drink,
                             can_cook=body.can_cook, red_check=body.red_check, medical_checked=body.medical_checked)
    db.add(row)
    db.commit()
    return {"id": str(row.id), "state": _state(db, log, datetime.now(UTC))[0]}


def _state(db: Session, log: SymptomLog, as_of: datetime):
    tl = RR.timeline(_loginfo(log), [_to_obs(r) for r in _obs_rows(db, log)], as_of)
    return RR.service_state(tl), tl


@router.get("/symptoms/{symptom_id}/observations")
def list_observations(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    tz = ZoneInfo(user.timezone or "Asia/Seoul")
    rows = _obs_rows(db, log)
    state, tl = _state(db, log, datetime.now(UTC))
    fmt = lambda t: None if t is None else t.astimezone(tz).strftime("%m/%d %H:%M")  # noqa: E731
    return {"items": [{"id": str(r.id), "observed_at": fmt(r.observed_at), "quick": r.quick, "quick_ko": RR.QUICK_KO.get(r.quick or ""),
                       "entered_late": (r.created_at - r.observed_at).total_seconds() > 3600} for r in rows],
            "state": state, "state_ko": RR.STATE_KO[state],
            "flags_now": [RR.FLAG_KO.get(f, f) for f in tl.flags_now], "flags_past": [RR.FLAG_KO.get(f, f) for f in tl.flags_past],
            "symptoms": {k: {"status": v["status"], "first_seen": fmt(v["first_seen"]), "last_seen": fmt(v["last_seen"]),
                             "observed_span_h": None if v["observed_span_h"] is None else round(v["observed_span_h"], 1)}
                         for k, v in tl.per_symptom.items()},
            "note": "기록 사이의 기록 없는 시간은 '계속 아팠다'·'괜찮았다' 어느 쪽으로도 보지 않아요. 지속 시간은 처음과 마지막으로 그 증상을 기록한 때 사이예요.",
            "recurred": tl.recurred}


@router.get("/symptoms/{symptom_id}/meal-guide")
def meal_guide(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    now = datetime.now(UTC)
    state, tl = _state(db, log, now)
    # 분석 결과(배 아파요 종합)에서 구매분 등급 — 기존 계산 재사용
    try:
        from app.api.routes.symptom_overview import overview
        ov = overview(symptom_id, False, user, db)
        lots = RR.lots_from_overview(ov.get("meals") or [])
    except Exception:  # noqa: BLE001 — 분석이 실패해도 안전 정책 제외는 그대로 적용
        lots = {}
    from app.services.food_policy import assess_many
    items = list(db.scalars(sa.select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.status == InventoryStatus.ACTIVE,
                                                         not_deleted(InventoryItem))))
    A = assess_many(db, user, items, now)
    units = []
    for it in items:
        a = A[it.id]
        it._policy_deadline = a.deadline
        units.append(RR.Unit(item=it, policy=a.status, lot=lots.get(str(it.id))))
    today = now.astimezone(ZoneInfo(user.timezone or "Asia/Seoul")).date()
    res = RR.meal_guide(state, tl, list(db.scalars(sa.select(Recipe))), units, list(user.allergens or []), today)
    res["flags_now"] = [RR.FLAG_KO.get(f, f) for f in tl.flags_now]
    res["flags_past"] = [RR.FLAG_KO.get(f, f) for f in tl.flags_past]
    res["notice"] = "식사 안내일 뿐 치료가 아니에요. 추천한 음식을 먹었다고 자동으로 기록하지 않아요 — 실제로 먹었으면 '먹은 것'에 기록해 주세요."
    res["sources"] = ["NIDDK, Eating, Diet, & Nutrition for Food Poisoning", "NIDDK, Symptoms & Causes of Food Poisoning", "CDC 식중독 위험 신호"]
    return res

"""M1.4 — 식후 상태 간편 기록, 반복 섭취 현황, 남은 음식 보관 이력 비교, 배 아파요 상세 연동. (진단 아님)

- GET  /meal-checks/targets           최근 먹은 식사(개별 섭취 단위) + 지금까지 남긴 식후 상태(동의했을 때만)
- POST /meal-checks                   '식사 후 몸은 어땠나요' 답 — 건강 관련 기록이라 불편감 동의가 있어야 저장(403)
- GET  /repeat-intake/{key}           같은 이름 / 같은 종류 재료(실제 사용) / 같은 구매분 / 같은 조리분 기록 현황
- GET  /leftovers/{id}/review         남은 음식 보관 이력을 공식 권고와 비교(안전·원인 판정 아님)
- GET  /symptoms/{id}/m14             배 아파요 상세: 확인 범위 날짜, 섭취마다 보관 비교·반복 기록·식후 상태·증상과의 관계 구분
기존 M0~M1.3 의 순위·질문 규칙은 바꾸지 않는다. 여기 결과는 순위에 섞지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.db.session import get_db
from app.models import Leftover, LeftoverEvent, MealCheck, SymptomLog, User
from app.services.foodborne_kb import load_kb
from app.services.idempotency import claim
from app.services.m14_history import STATE_KO, checks_by_unit, cook_done, intake_units, repeat_summary, review_storage
from app.services.symptom_m12 import NEAR_HOURS

router = APIRouter(tags=["m14"])


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def _when(u, tz: ZoneInfo) -> str:
    if u.lo is None and u.hi is None:
        return "먹은 때 모름"
    if u.lo and u.hi and u.lo != u.hi:
        return f"{u.lo.astimezone(tz).strftime('%m/%d %H:%M')}~{u.hi.astimezone(tz).strftime('%H:%M')}"
    return (u.lo or u.hi).astimezone(tz).strftime("%m/%d %H:%M")


def _unit_or_404(db: Session, user: User, key: str):
    u = next((x for x in intake_units(db, user) if x.key == key), None)
    if u is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="먹은 기록을 찾을 수 없어요.")
    return u


@router.get("/meal-checks/targets")
def check_targets(days: int = 3, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """먹은 것 화면용. 매 식사 응답을 요구하지 않는다(알림 없음). 동의 전에는 식후 상태를 읽거나 쓰지 않는다."""
    tz = _tz(user)
    since = datetime.now(UTC) - timedelta(days=max(1, min(days, 10)))
    units = [u for u in intake_units(db, user, since=since) if u.confirmed]
    consent = user.symptom_consent_at is not None
    cks = checks_by_unit(db, user) if consent else {}
    return {"consent": consent, "items": [
        {"key": u.key, "name": u.name, "eaten": _when(u, tz), "leftover": u.leftover_id is not None,
         "checks": [{"state": c.state, "label": STATE_KO[c.state], "observed": c.observed_at.astimezone(tz).strftime("%m/%d %H:%M"),
                     "symptom_linked": c.symptom_id is not None} for c in cks.get(u.key, [])] if consent else None}
        for u in sorted(units, key=lambda x: x.lo or x.hi or datetime.min.replace(tzinfo=UTC), reverse=True)[:12]]}


class CheckIn(BaseModel):
    intake_key: str = Field(min_length=3, max_length=80)
    state: Literal["OK", "UNCOMFORTABLE", "DK"]
    symptom_id: uuid.UUID | None = None


@router.post("/meal-checks", status_code=status.HTTP_201_CREATED)
def add_check(body: CheckIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
              idempotency_key: str | None = Header(default=None)) -> dict:
    """식후 상태 1건 추가. 이전 기록은 덮어쓰지 않는다(시점마다 따로). 관찰 시점 = 지금(답한 시각)."""
    _require_consent(user)
    cl = claim(db, user, idempotency_key, "check")
    if cl.replay is not None:
        return cl.replay
    u = _unit_or_404(db, user, body.intake_key)
    if body.symptom_id is not None:
        _own(db, user, body.symptom_id)
    now = datetime.now(UTC)
    c = MealCheck(user_id=user.id, intake_key=u.key, intake_name=u.name, eaten_earliest=u.lo, eaten_latest=u.hi, observed_at=now,
                  state=body.state, symptom_id=body.symptom_id, purpose="SYMPTOM")
    db.add(c)
    db.flush()
    n = db.scalar(sa.select(sa.func.count()).select_from(MealCheck).where(MealCheck.user_id == user.id, MealCheck.intake_key == u.key))
    msg = {"OK": "기록했어요. 지금 괜찮았다는 기록이에요 — 나중에 불편해지면 그때 다시 남길 수 있어요.",
           "UNCOMFORTABLE": "기록했어요. 이 음식 때문이라는 뜻은 아니에요.",
           "DK": "기록했어요."}[body.state]
    out = cl.done({"id": str(c.id), "state": c.state, "label": STATE_KO[c.state], "checks_for_meal": n, "message": msg,
                   "offer_symptom": body.state == "UNCOMFORTABLE" and body.symptom_id is None})
    db.commit()
    return out


@router.get("/repeat-intake/{key}")
def repeat(key: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    tz = _tz(user)
    units = intake_units(db, user)
    target = next((x for x in units if x.key == key), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="먹은 기록을 찾을 수 없어요.")
    cks = checks_by_unit(db, user) if user.symptom_consent_at is not None else None
    return repeat_summary(units, target, cks, tz)


@router.get("/leftovers/{leftover_id}/review")
def leftover_review(leftover_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    lo = db.get(Leftover, leftover_id)
    if lo is None or lo.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="남은 음식을 찾을 수 없어요.")
    evs = list(db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.leftover_id == lo.id)))
    eats = sorted([e for e in evs if e.event in ("EAT", "EAT_PARTIAL")], key=lambda e: (e.seq if e.seq is not None else 0, e.created_at))  # QA-04: 시계 무관 순서
    tz = _tz(user)
    done = cook_done(db, user.id, lo.cook_ref)  # M1.5: 실제 조리 완료 때(없으면 모름 → 계산 안 함)
    return {"name": lo.name, "overall": _review_dict(review_storage(lo, evs, None, tz, done)),
            "per_intake": [_review_dict(review_storage(lo, evs, e, tz, done)) for e in eats]}


def _review_dict(r) -> dict:
    return {"category": r.category, "label": r.label, "timeline": r.timeline,
            "checks": [{"rule": c.rule, "category": c.category, "text": c.text} for c in r.checks],
            "missing": r.missing, "sources": r.sources, "notice": r.notice}


@router.get("/symptoms/{symptom_id}/m14")
def symptom_detail(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """'더 자세히 확인하기' 화면. 메인 결과(M1.2·M1.3)와 따로, 펼쳐 볼 때만 부른다."""
    _require_consent(user)
    log: SymptomLog = _own(db, user, symptom_id)
    tz = _tz(user)
    kb = load_kb()
    onset_basis = "기록한 시작 시각"
    onset = log.occurred_at
    if log.onset_latest is not None:
        onset = log.onset_latest
        onset_basis = "고른 시작 시간대의 끝"
    elif log.onset_precision == "UNKNOWN":
        onset_basis = "시작 시각을 몰라 기록한 시각"
    near_from, far_from = onset - timedelta(hours=NEAR_HOURS), onset - timedelta(hours=kb.window_hours)
    rng = {"onset": onset.astimezone(tz).strftime("%m/%d %H:%M"), "onset_basis": onset_basis,
           "near": {"from": near_from.astimezone(tz).strftime("%m/%d %H:%M"), "to": onset.astimezone(tz).strftime("%m/%d %H:%M"),
                    "label": "최근 3일"},
           "far": {"from": far_from.astimezone(tz).strftime("%m/%d %H:%M"), "to": near_from.astimezone(tz).strftime("%m/%d %H:%M"),
                   "label": "그 이전(4~10일 전)"}}
    units = intake_units(db, user, since=far_from - timedelta(days=60))
    in_window = [u for u in units if u.confirmed and (u.hi or u.lo) and far_from <= (u.lo or u.hi) <= onset]
    unknown_time = [u for u in units if u.confirmed and u.lo is None and u.hi is None]
    cks = checks_by_unit(db, user)
    los = {str(x.id): x for x in db.scalars(sa.select(Leftover).where(Leftover.user_id == user.id))}
    evs_by: dict[str, list[LeftoverEvent]] = {}
    for e in db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.user_id == user.id)):
        evs_by.setdefault(str(e.leftover_id), []).append(e)
    items = []
    for u in sorted(in_window, key=lambda x: x.lo or x.hi, reverse=True):
        storage = None
        if u.leftover_id and u.leftover_id in los:
            evs = evs_by.get(u.leftover_id, [])
            eat = next((e for e in evs if str(e.id) == u.leftover_event_id), None)
            storage = _review_dict(review_storage(los[u.leftover_id], evs, eat, tz, cook_done(db, user.id, los[u.leftover_id].cook_ref)))
        elif u.origin == "LEFTOVER":
            storage = {"category": "UNKNOWN_STORAGE", "label": "보관 상태가 확인되지 않은 기록",
                       "timeline": [], "checks": [], "missing": ["남은 음식 기록과 연결되지 않아 조리·보관 이력이 없어요"],
                       "sources": [], "notice": "보관 이력을 비교할 수 없어요."}
        rep = repeat_summary(units, u, cks, tz)
        name_lvl = rep["levels"][0]
        brief = (f"같은 이름의 음식이 이전에도 {max(name_lvl['confirmed'] - 1, 0)}회 기록되었어요. 이전 기록에서 실제 사용 재료가 같은지는 확인되지 않았어요."
                 if name_lvl["confirmed"] > 1 else "같은 이름으로 기록된 다른 식사는 없어요.")
        if any(l["level"] == "PURCHASE" and l["confirmed"] > 1 for l in rep["levels"]):
            brief += " 같은 구매분 재료를 쓴 다른 식사 기록이 있어요(상세에서 확인)."
        mine = cks.get(u.key, [])
        relation = ("USER_LINKED" if any(c.symptom_id == log.id for c in mine)
                    else "TIME_NEAR")
        items.append({"key": u.key, "name": u.name, "eaten": _when(u, tz),
                      "range": "NEAR" if (u.lo or u.hi) >= near_from else "FAR",
                      "relation": relation,
                      "relation_label": {"USER_LINKED": "직접 이 증상과 연결한 식사",
                                         "TIME_NEAR": "시간상 함께 검토할 수 있는 식사(원인 확인 안 됨)"}[relation],
                      "storage": storage, "repeat_brief": brief, "repeat": rep,
                      "checks": [{"label": STATE_KO[c.state], "observed": c.observed_at.astimezone(tz).strftime("%m/%d %H:%M"),
                                  "after_hours": round(((c.observed_at - (u.hi or u.lo)).total_seconds()) / 3600, 1)}
                                 for c in mine]})
    return {"range": rng, "items": items,
            "time_unknown": [{"key": u.key, "name": u.name} for u in unknown_time[:10]],
            "scope_note": "증상 전 3일 기록은 기본 질문으로 확인해요. 그 이전 식사(4~10일 전)는 따로 확인하지 않으면 기록이 빠져 있을 수 있어요.",
            "notice": "한 증상을 여러 식사 중 하나의 원인으로 정하지 않아요. 보관 비교·반복 기록·식후 상태는 확인을 돕는 기록일 뿐 진단이 아니에요."}

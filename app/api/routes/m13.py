"""M1.3 편의성 — 요리 뒤 식사 결과, 남은 음식 보관·다시 먹기, 한 문장 식사 기록 초안, 최근 음식. (진단 아님)

- POST /cooks/{cook_ref}/outcome   다 먹었어요 / 일부 먹고 남겼어요(+남은 음식) / 아직 안 먹었어요 / 먹지 않았어요 / 나중에
- GET  /leftovers                  보관 중(기본) 또는 전체 남은 음식 + 이력
- POST /leftovers                  조리 기록에서 남은 음식 등록
- POST /leftovers/{id}/events      먹었어요 / 일부 먹었어요 / 다시 보관 / 버렸어요 / 다른 사람이 먹었어요 / 정보 수정
- POST /meal-facts/parse           한 문장 → 확인용 초안(저장 안 함) + 연결 후보(남은 음식·최근 조리)
- GET  /meal-facts/recent          최근 먹은 음식·자주 기록한 음식·최근 만든 요리·보관 중 남은 음식(이름만 재사용)
재고 규칙: 생재료 차감은 '이 요리 했어요' 때 한 번뿐. 여기 어떤 기록도 inventory_items 를 바꾸지 않는다.
이 기록들은 평소 식사 기록(purpose=GENERAL)이라 불편감 동의 없이 쓸 수 있고 동의 철회 때 지우지 않는다.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Leftover, LeftoverEvent, MealFact, MealLog, User
from app.services.ingredients import normalize
from app.services.idempotency import claim
from app.services.meal_text import STATUS_LABEL as DRAFT_STATUS_LABEL, parse_full
from app.services.symptom_m11 import load_candidates

router = APIRouter(tags=["m13"])

STORAGE_LABEL = {"FRIDGE": "냉장", "FREEZER": "냉동", "ROOM": "실온", "UNKNOWN": "보관 방법 모름"}
AMOUNT_LABEL = {"LITTLE": "조금", "HALF": "절반 정도", "LOTS": "많이", "UNKNOWN": "양 모름"}
STATUS_LABEL = {"STORED": "보관 중", "FINISHED": "다 먹음", "DISCARDED": "버림", "OTHERS_ATE": "다른 사람이 먹음", "UNKNOWN": "상태 모름"}
EVENT_LABEL = {"CREATE": "남은 음식 등록", "STORE": "보관 장소 기록", "EAT": "다 먹음", "EAT_PARTIAL": "일부 먹음", "DISCARD": "버림",
               "OTHERS_ATE": "다른 사람이 먹음", "EDIT": "정보 수정"}


class When(BaseModel):
    """먹은 때: NOW(방금) / EXACT(시각) / RANGE(시간대) / DATE(날짜만) / UNKNOWN(모름)."""

    precision: Literal["NOW", "EXACT", "RANGE", "DATE", "UNKNOWN"] = "NOW"
    at: datetime | None = None
    earliest: datetime | None = None
    latest: datetime | None = None
    date: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "When":
        now = datetime.now(UTC) + timedelta(minutes=5)
        for t in (self.at, self.earliest, self.latest):
            if t is not None and (t.tzinfo is None or t > now):
                raise ValueError("아직 오지 않은 시각이나 시간대 없는 시각은 기록할 수 없어요.")
        if self.precision == "EXACT" and self.at is None:
            raise ValueError("먹은 시각을 골라 주세요.")
        if self.precision == "RANGE" and not (self.earliest and self.latest and self.earliest <= self.latest):
            raise ValueError("시간대의 시작과 끝을 확인해 주세요.")
        if self.precision == "DATE":
            try:
                datetime.strptime(self.date or "", "%Y-%m-%d")
            except ValueError:
                raise ValueError("날짜 형식이 올바르지 않아요.") from None
        return self

    def interval(self, tz: ZoneInfo) -> tuple[str, datetime | None, datetime | None]:
        now = datetime.now(UTC)
        if self.precision == "NOW":
            return "EXACT", now, now
        if self.precision == "EXACT":
            return "EXACT", self.at, self.at
        if self.precision == "RANGE":
            return "RANGE", self.earliest, min(self.latest, now)
        if self.precision == "DATE":
            d = datetime.strptime(self.date, "%Y-%m-%d").replace(tzinfo=tz)
            if d > now:
                raise HTTPException(status_code=422, detail="미래 날짜는 기록할 수 없어요.")
            return "DATE", d, min(d + timedelta(days=1) - timedelta(seconds=1), now)
        return "UNKNOWN", None, None


class LeftoverIn(BaseModel):
    storage: Literal["FRIDGE", "FREEZER", "ROOM", "UNKNOWN"] | None = None
    scope: Literal["MY_PORTION", "WHOLE", "UNKNOWN"] | None = None
    amount: Literal["LITTLE", "HALF", "LOTS", "UNKNOWN"] | None = None
    amount_note: str | None = Field(default=None, max_length=40)


class OutcomeIn(BaseModel):
    choice: Literal["ALL", "PARTIAL", "NOT_YET", "NOT_EATEN", "LATER"]
    when: When = Field(default_factory=When)
    leftover: LeftoverIn | None = None
    # M1.5: 실제로 요리를 마친 때(선택). 안 보내면 '모름' — 버튼 누른 시각을 조리 완료 시각으로 쓰지 않는다
    cooked: When | None = None


def _save_cook_time(db: Session, user: User, cook_ref: str, when: When) -> None:
    from app.models import CookTime
    precision, a, b = when.interval(_tz(user))
    db.execute(sa.update(CookTime).where(CookTime.user_id == user.id, CookTime.cook_ref == cook_ref, CookTime.superseded_at.is_(None))
               .values(superseded_at=datetime.now(UTC)))
    db.add(CookTime(user_id=user.id, cook_ref=cook_ref, precision=precision, done_earliest=a, done_latest=b))


@router.post("/cooks/{cook_ref}/done-time")
def cook_done_time(cook_ref: str, body: When, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """M1.5: 요리를 마친 때를 따로 남긴다(이전 값은 superseded 로 보존)."""
    _cook(db, user, cook_ref)
    _save_cook_time(db, user, cook_ref, body)
    db.commit()
    return {"ok": True}


class LeftoverOut(BaseModel):
    id: uuid.UUID
    cook_ref: str
    name: str
    cooked_at: datetime
    storage: str | None
    storage_label: str
    amount_label: str | None
    scope: str | None
    status: str
    status_label: str
    stored_at: datetime | None
    eaten_count: int
    history: list[str]


class EventIn(BaseModel):
    event: Literal["EAT", "EAT_PARTIAL", "STORE", "DISCARD", "OTHERS_ATE", "EDIT"]
    when: When = Field(default_factory=When)
    reheated: Literal["YES", "NO", "DK"] | None = None
    storage: Literal["FRIDGE", "FREEZER", "ROOM", "UNKNOWN"] | None = None
    amount: Literal["LITTLE", "HALF", "LOTS", "UNKNOWN"] | None = None


def _basis(when: When) -> str:
    """M1.4: 상태가 실제로 바뀐 때의 근거. '방금'(NOW)은 사용자가 지금 했다고 고른 경우에만 현재 시각을 쓴다."""
    return {"NOW": "CONFIRMED_NOW", "UNKNOWN": "UNKNOWN"}.get(when.precision, "USER_GIVEN")


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def _cook(db: Session, user: User, cook_ref: str):
    c = next((c for c in load_candidates(db, user) if c.key == f"cook:{cook_ref}"), None)
    if c is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="조리 기록을 찾을 수 없어요.")
    return c


def _intake(db: Session, user: User, cook_ref: str, st: str, when: When, source: str) -> MealFact:
    precision, lo, hi = when.interval(_tz(user))
    f = MealFact(user_id=user.id, record_kind="cook", record_ref=cook_ref, fact_type="INTAKE", status=st,
                 time_precision=precision, eaten_earliest=lo, eaten_latest=hi, source=source, purpose="GENERAL")
    db.add(f)
    db.flush()
    return f


def _out(db: Session, lo: Leftover, tz: ZoneInfo | None = None) -> LeftoverOut:
    tz = tz or ZoneInfo("Asia/Seoul")
    evs = list(db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.leftover_id == lo.id).order_by(LeftoverEvent.seq)))
    hist = []
    for e in evs:
        if e.at_earliest:
            when = e.at_earliest.astimezone(tz).strftime("%m/%d %H:%M")
            if e.at_latest and e.at_latest != e.at_earliest:
                when += "~" + e.at_latest.astimezone(tz).strftime("%H:%M")
        elif e.at_latest and e.time_basis == "PRESSED":
            when = e.at_latest.astimezone(tz).strftime("%m/%d %H:%M") + " 이전(정확한 때 모름)"
        else:
            when = "때 모름"
        extra = f" · {STORAGE_LABEL[e.storage]}" if e.storage else ""
        extra += {"YES": " · 데워 먹음", "NO": " · 데우지 않음", "DK": ""}.get(e.reheated or "", "")
        hist.append(f"{when} {EVENT_LABEL[e.event]}{extra}")
    return LeftoverOut(id=lo.id, cook_ref=lo.cook_ref, name=lo.name, cooked_at=lo.cooked_at, storage=lo.storage,
                       storage_label=STORAGE_LABEL.get(lo.storage or "UNKNOWN", "보관 방법 모름"),
                       amount_label=AMOUNT_LABEL.get(lo.amount) if lo.amount else None, scope=lo.scope, status=lo.status,
                       status_label=STATUS_LABEL[lo.status], stored_at=lo.stored_at,
                       eaten_count=sum(e.event in ("EAT", "EAT_PARTIAL") for e in evs), history=hist)


def _create_leftover(db: Session, user: User, cook_ref: str, body: LeftoverIn) -> Leftover:
    c = _cook(db, user, cook_ref)
    lo = db.scalar(sa.select(Leftover).where(Leftover.user_id == user.id, Leftover.cook_ref == cook_ref,
                                             Leftover.status == "STORED"))
    now = datetime.now(UTC)
    if lo is None:
        lo = Leftover(user_id=user.id, cook_ref=cook_ref, name=c.name, cooked_at=c.record_at, status="STORED")
        db.add(lo)
        db.flush()
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event="CREATE", at_earliest=now, at_latest=now,
                             time_basis="CONFIRMED_NOW"))
    lo.storage, lo.scope, lo.amount, lo.amount_note = body.storage, body.scope, body.amount, body.amount_note
    if body.storage:
        # M1.4: 요리 뒤 '어떻게 보관했어요'는 실제로 넣은 시각을 묻지 않는다 → '누른 시각 이전'으로만 남긴다(PRESSED)
        lo.stored_at = lo.stored_at or now
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event="STORE", storage=body.storage, at_earliest=None,
                             at_latest=now, time_basis="PRESSED"))
    lo.updated_at = now
    return lo


@router.post("/cooks/{cook_ref}/outcome")
def cook_outcome(cook_ref: str, body: OutcomeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 idempotency_key: str | None = Header(default=None)) -> dict:
    """요리 뒤 '어떻게 드셨나요'. '다 먹었어요' = 내가 먹으려던 분량을 다 먹음(조리한 전체가 사라졌다는 뜻 아님).
    같은 버튼을 다시 눌러도 이전 답을 바꿀 뿐(이력 보존) 재고는 바꾸지 않는다."""
    _cook(db, user, cook_ref)
    out: dict = {"choice": body.choice, "leftover": None}
    if body.choice == "LATER":
        return out  # 아무것도 확정하지 않음
    cl = claim(db, user, idempotency_key, f"outcome:{cook_ref}")
    if cl.replay is not None:
        return cl.replay
    if body.cooked is not None:
        _save_cook_time(db, user, cook_ref, body.cooked)
    # 남은 음식으로 다시 먹은 기록(source=leftover)은 그대로 두고, 요리 직후 답만 바꾼다(이력은 superseded 로 보존)
    db.execute(sa.update(MealFact).where(MealFact.user_id == user.id, MealFact.record_kind == "cook",
                                         MealFact.record_ref == cook_ref, MealFact.fact_type == "INTAKE",
                                         MealFact.superseded_at.is_(None), MealFact.source != "leftover")
               .values(superseded_at=datetime.now(UTC)))
    st = {"ALL": "EATEN", "PARTIAL": "PARTIAL", "NOT_YET": "NOT_YET", "NOT_EATEN": "NOT_EATEN"}[body.choice]
    when = body.when if st in ("EATEN", "PARTIAL") else When(precision="UNKNOWN")
    _intake(db, user, cook_ref, st, when, "outcome")
    if body.choice == "PARTIAL" and body.leftover is not None:
        lo = _create_leftover(db, user, cook_ref, body.leftover)
        db.flush()
        out["leftover"] = _out(db, lo).model_dump(mode="json")
    cl.done(out)
    db.commit()
    return out


@router.get("/leftovers", response_model=list[LeftoverOut])
def leftovers(all: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[LeftoverOut]:
    q = sa.select(Leftover).where(Leftover.user_id == user.id)
    if not all:
        q = q.where(Leftover.status == "STORED")
    return [_out(db, lo) for lo in db.scalars(q.order_by(Leftover.cooked_at.desc()))]


class LeftoverCreate(LeftoverIn):
    cook_ref: str = Field(min_length=1, max_length=64)


@router.post("/leftovers", response_model=LeftoverOut, status_code=status.HTTP_201_CREATED)
def create_leftover(body: LeftoverCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> LeftoverOut:
    lo = _create_leftover(db, user, body.cook_ref, body)
    db.commit()
    return _out(db, lo)


@router.post("/leftovers/{leftover_id}/events", response_model=LeftoverOut)
def leftover_event(leftover_id: uuid.UUID, body: EventIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db), idempotency_key: str | None = Header(default=None)) -> LeftoverOut:
    lo = db.get(Leftover, leftover_id)
    if lo is None or lo.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="남은 음식을 찾을 수 없어요.")
    cl = claim(db, user, idempotency_key, f"leftover:{leftover_id}")  # 재시도는 상태 확인보다 먼저 처음 응답으로
    if cl.replay is not None:
        return LeftoverOut(**{k: v for k, v in cl.replay.items() if k != "replayed"})
    if lo.status != "STORED" and body.event != "EDIT":
        raise HTTPException(status_code=409, detail=f"이미 '{STATUS_LABEL[lo.status]}'으로 기록된 음식이에요. 정보 수정만 할 수 있어요.")
    now = datetime.now(UTC)
    precision, a, b = body.when.interval(_tz(user))
    basis = _basis(body.when)
    if body.event in ("EAT", "EAT_PARTIAL"):
        # 같은 버튼을 바로 다시 누른 경우(1분 안, 같은 때) 두 번 기록하지 않는다
        recent = db.scalar(sa.select(LeftoverEvent).where(
            LeftoverEvent.leftover_id == lo.id, LeftoverEvent.event == body.event,
            LeftoverEvent.created_at >= now - timedelta(seconds=60)))
        if recent is not None and (recent.at_earliest == a or body.when.precision == "NOW"):
            raise HTTPException(status_code=409, detail="방금 같은 기록을 남겼어요.")
        f = _intake(db, user, lo.cook_ref, "EATEN" if body.event == "EAT" else "PARTIAL", body.when, "leftover")
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event=body.event, at_earliest=a, at_latest=b,
                             reheated=body.reheated, intake_fact_id=f.id, storage=lo.storage, time_basis=basis))
        if body.event == "EAT":
            lo.status = "FINISHED"
    elif body.event == "STORE":
        # M1.4: 보관 장소 변경(냉장·냉동·실온·다시 보관). 이전 장소 이력은 지우지 않고 새 행을 더한다.
        # 실제로 옮긴 때는 사용자가 고른 때(방금 / 시각 / 시간대 / 모름) — 누른 시각을 실제 변경 시각으로 쓰지 않는다.
        lo.storage = body.storage or lo.storage
        lo.stored_at = lo.stored_at or (a if basis != "UNKNOWN" else None) or lo.stored_at
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event="STORE", storage=lo.storage, at_earliest=a, at_latest=b,
                             time_basis=basis))
    elif body.event in ("DISCARD", "OTHERS_ATE"):
        lo.status = "DISCARDED" if body.event == "DISCARD" else "OTHERS_ATE"
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event=body.event, at_earliest=a, at_latest=b, time_basis=basis))
    else:  # EDIT: 보관 방법·양만 고친다(이력은 남김)
        lo.storage = body.storage or lo.storage
        lo.amount = body.amount or lo.amount
        db.add(LeftoverEvent(leftover_id=lo.id, user_id=user.id, event="EDIT", storage=body.storage, at_earliest=now, at_latest=now,
                             time_basis="CONFIRMED_NOW"))
    if body.amount and body.event != "EDIT":
        lo.amount = body.amount
    lo.updated_at = now
    db.flush()
    res = _out(db, lo)
    cl.done(res.model_dump(mode="json"))
    db.commit()
    return res


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@router.post("/meal-facts/parse")
def parse_text(body: ParseIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """규칙 기반 초안만 돌려준다(저장 안 함). 원문은 서버 로그에 남기지 않는다."""
    drafts, held = parse_full(body.text, datetime.now(UTC), _tz(user))
    unparsed = [h.text for h in held]
    stored = list(db.scalars(sa.select(Leftover).where(Leftover.user_id == user.id, Leftover.status == "STORED")))
    cooks = [c for c in load_candidates(db, user) if c.kind == "cook" and c.record_at >= datetime.now(UTC) - timedelta(days=10)]
    out = []
    for d in drafts:
        key = normalize(d.name)
        cands = [{"kind": "leftover", "id": str(lo.id), "label": f"보관 중인 남은 {lo.name} ({lo.cooked_at.astimezone(_tz(user)).strftime('%m/%d')} 조리)"}
                 for lo in stored if key and (key in normalize(lo.name) or normalize(lo.name) in key)]
        cands += [{"kind": "cook", "id": c.ref, "label": f"{c.name} ({c.record_at.astimezone(_tz(user)).strftime('%m/%d %H:%M')} 조리 기록)"}
                  for c in cooks if key and (key in normalize(c.name) or normalize(c.name) in key)]
        out.append({"name": d.name, "day": d.day, "day_label": d.day_label, "slot": d.slot, "precision": d.precision,
                    "earliest": d.lo.isoformat() if d.lo else None, "latest": d.hi.isoformat() if d.hi else None,
                    "origin": d.origin, "partial": d.partial, "notes": d.notes, "source_text": d.source_text,
                    "link_candidates": (cands if d.leftover_hint or cands else []) if d.status == "EATEN" else [],
                    # M1.4: 섭취 상태(EATEN 만 기본 저장 대상) · 확인 필요 항목 · 같은 식사 묶음 번호(자동으로 합치지 않음)
                    "status": d.status, "status_label": DRAFT_STATUS_LABEL[d.status], "needs": d.needs, "group": d.group,
                    "approx": d.approx, "made_day": d.made_day})
    return {"drafts": out, "unparsed": unparsed, "held": [{"text": h.text, "reason": h.reason} for h in held],
            "processing": "우리 서버의 규칙 기반 문장 처리(외부 AI 사용 안 함). 확인한 뒤에만 저장돼요.",
            "supported": "오늘·어제·그저께·이틀 전·N일 전·지난주/이번 주 요일·M월 D일·연도, 아침·점심·저녁·간식·야식·새벽, 오전·오후·밤 N시(반·분·쯤), "
                         "먹다·마시다 앞 음식 이름, 안 먹음·먹을 예정·불확실 표현 구분, 배달·외식·남은 음식 단서"}


@router.get("/meal-facts/recent")
def recent(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """이름만 다시 쓰기 위한 목록. 이름이 같아도 이전 구매분·재료가 같다고 가정하지 않는다."""
    since = datetime.now(UTC) - timedelta(days=30)
    meals = list(db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id, MealLog.eaten_at >= since)
                            .order_by(MealLog.eaten_at.desc())))
    cooks = sorted([c for c in load_candidates(db, user) if c.kind == "cook" and c.record_at >= since],
                   key=lambda c: c.record_at, reverse=True)
    stored = list(db.scalars(sa.select(Leftover).where(Leftover.user_id == user.id, Leftover.status == "STORED")))
    return {"recent": list(dict.fromkeys(m.name for m in meals))[:8],
            "frequent": [n for n, k in Counter(m.name for m in meals).most_common(8) if k >= 2],
            "cooked": [{"cook_ref": c.ref, "name": c.name} for c in cooks[:6]],
            "leftovers": [{"id": str(lo.id), "name": lo.name} for lo in stored]}

"""M6 — 식품별 보관 관리 API. 진단·안전 판정 아님.

- GET  /storage/items                 냉장고 식품별 관리 상태(A~G)·현재 필요한 행동 하나·보관 위치
- GET  /storage/items/{id}            보관 이력 타임라인·공식 보관 방법(원문·출처)·FoodKeeper 조건·경과 막대·행동·모르는 것
- POST /storage/items/{id}/events     보관 사건(보관 위치 변경·개봉·해동 시작/완료·버림). 실제 시각과 누른 시각을 따로 저장
- GET  /storage/leftovers/{id}        남은 음식(M1.3 이력 재사용)의 관리 상태·재가열 안내
- GET  /storage/habits                반복되는 식품 관리 습관(생활 현황 — 확률·위험도 아님)
기존 재고에는 과거 보관 이력을 만들지 않는다. 기존 inventory_item_events(등록·보관 위치 변경을 누른 시각)만 '누른 시각 이전'으로 쓴다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.m13 import When
from app.core.enums import InventoryEventType, InventoryStatus, StorageType
from app.db.session import get_db
from app.models import CookContact, InventoryItem, InventoryItemEvent, Leftover, LeftoverEvent, StorageEvent, StorageHotAnswer, User
from app.services import inventory as inventory_service
from app.services import recall as R
from app.services import storage_m6 as S
from app.services.m14_history import cook_done

router = APIRouter(tags=["m6-storage"])
ST2LOC = {"FRIDGE": "FRIDGE", "FREEZER": "FREEZER", "PANTRY": "ROOM"}
LOC2ST = {"FRIDGE": StorageType.FRIDGE, "FRIDGE_THAW": StorageType.FRIDGE, "FREEZER": StorageType.FREEZER, "ROOM": StorageType.PANTRY}
BASIS_KO = {"USER_GIVEN": "고른 때", "CONFIRMED_NOW": "지금 했다고 확인", "PRESSED": "기록한 시각 이전(정확한 때 모름)", "UNKNOWN": "때 모름",
            "REGISTERED": "등록할 때 고른 위치(그 전은 모름)"}


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def _own(db: Session, user: User, item_id: uuid.UUID) -> InventoryItem:
    it = db.get(InventoryItem, item_id)
    if it is None or it.user_id != user.id or it.deleted_at is not None:
        raise HTTPException(status_code=404, detail="식품을 찾을 수 없어요.")
    return it


class Prefetch:
    """QA-02: 한 요청 안에서 여러 식품의 보관 계산에 필요한 기록을 한 번에 읽는다(식품마다 4번 조회하던 N+1 제거).
    요청이 끝나면 버린다(요청 사이 캐시 없음 → 시간 경과·기록 변경으로 무효화할 것이 없음). 읽는 행·정렬은 식품별 조회와 같다."""

    CHUNK = 500

    def __init__(self, db: Session, user: User, items: list[InventoryItem]):
        from collections import defaultdict

        ids = [it.id for it in items]
        self.sev: dict = defaultdict(list)
        self.iev: dict = defaultdict(list)
        self.hot: dict = defaultdict(dict)
        for i in range(0, len(ids), self.CHUNK):
            part = ids[i:i + self.CHUNK]
            for e in db.scalars(sa.select(StorageEvent).where(StorageEvent.inventory_item_id.in_(part)).order_by(StorageEvent.seq)):
                self.sev[e.inventory_item_id].append(e)
            for e in db.scalars(sa.select(InventoryItemEvent).where(InventoryItemEvent.inventory_item_id.in_(part))
                                .order_by(InventoryItemEvent.seq)):
                self.iev[e.inventory_item_id].append(e)
            for a in db.scalars(sa.select(StorageHotAnswer).where(StorageHotAnswer.superseded_at.is_(None), StorageHotAnswer.inventory_item_id.in_(part))):
                self.hot[a.inventory_item_id][a.segment_key] = a.answer
        self.notices = R.visible_notices(db, user)


def item_changes(db: Session, item: InventoryItem, pre: Prefetch | None = None) -> tuple[list[S.Change], dict]:
    """보관 위치 변경 목록. M6 기록이 있으면 그것을 쓰고, 그 전 구간은 기존 이력(누른 시각)만 쓴다."""
    if pre is not None:
        sev, iev = list(pre.sev.get(item.id, [])), list(pre.iev.get(item.id, []))
    else:
        sev = list(db.scalars(sa.select(StorageEvent).where(StorageEvent.inventory_item_id == item.id).order_by(StorageEvent.seq)))
        iev = list(db.scalars(sa.select(InventoryItemEvent).where(InventoryItemEvent.inventory_item_id == item.id)
                              .order_by(InventoryItemEvent.seq)))
    out: list[S.Change] = []
    meta = {"opened_at": None, "thaw_done": None, "discarded": None, "events": []}
    first_m6 = sev[0].created_at if sev else None
    prev_t = None
    for e in iev:
        if e.event_type == InventoryEventType.CREATED:
            loc = ST2LOC.get((e.new_values or {}).get("storage_type") or "", None)
            out.append(S.Change(loc or "UNKNOWN", None, e.created_at, "REGISTERED", "inventory_event"))
            prev_t = e.created_at
        elif e.event_type == InventoryEventType.STORAGE_CHANGED:
            if any(abs((s.created_at - e.created_at).total_seconds()) < 5 for s in sev):
                continue  # M6 기록과 같은 변경(중복 아님)
            loc = ST2LOC.get((e.new_values or {}).get("storage_type") or "", "UNKNOWN")
            out.append(S.Change(loc, prev_t, e.created_at, "PRESSED", "inventory_event"))
            prev_t = e.created_at
    if not out:
        out.append(S.Change(ST2LOC.get(item.storage_type.value if item.storage_type else "", "UNKNOWN"), None, item.created_at, "REGISTERED", "item"))
    # M6.1: 등록 뒤에 '그보다 이른 실제 시각'으로 남긴 보관 기록이 있으면, 등록 때 고른 위치는 그 시각 이전까지만 알 수 있는 정보다
    #       (예: 지금 등록하고 '1시간 30분 전부터 상온'이라고 기록 → 등록 위치가 현재 위치를 덮지 않게)
    claimed = [x.at_latest or x.at_earliest for x in sev if x.location and x.time_basis in ("USER_GIVEN", "CONFIRMED_NOW") and (x.at_latest or x.at_earliest)]
    for i, ch in enumerate(out):
        if ch.basis == "REGISTERED" and ch.hi is not None:
            earlier = [t for t in claimed if t < ch.hi]
            if earlier:
                out[i] = S.Change(ch.location, None, min(earlier), "REGISTERED", ch.source, ch.temp_c)
    for s in sev:
        meta["events"].append(s)
        lo, hi = s.at_earliest, s.at_latest
        if s.time_basis == "PRESSED":
            lo, hi = None, s.created_at
        if s.event == "OPEN":
            meta["opened_at"] = (lo, hi)
        if s.event == "THAW_DONE":
            meta["thaw_done"] = (lo, hi)
        if s.event == "DISCARD":
            meta["discarded"] = hi or s.created_at
        if s.location:
            out.append(S.Change(s.location, lo, hi, s.time_basis, "storage_event", float(s.measured_temp_c) if s.measured_temp_c is not None else None))
    _ = first_m6
    return out, meta


def _recall_level(db: Session, user: User, item: InventoryItem, notices: list | None = None) -> str | None:
    ms = R.match_item(item, R.visible_notices(db, user) if notices is None else notices)
    lv = sorted(m.level for m in ms)
    return lv[0] if lv else None


def attach_hot(db: Session, segs: list[S.Seg], *, item_id: uuid.UUID | None = None, leftover_id: uuid.UUID | None = None,
               answers: dict | None = None) -> None:
    """M6.1 '특별히 더운 곳이었나요' 선택 답을 같은 구간(segment_key)에만 붙인다. 다른 구간·다른 식품에는 쓰지 않는다."""
    if answers is not None:
        ans = answers
    else:
        q = sa.select(StorageHotAnswer).where(StorageHotAnswer.superseded_at.is_(None))
        q = q.where(StorageHotAnswer.inventory_item_id == item_id) if item_id else q.where(StorageHotAnswer.leftover_id == leftover_id)
        ans = {a.segment_key: a.answer for a in db.scalars(q)}
    for s in segs:
        if s.location == "ROOM" and s.key() in ans:
            s.hot = ans[s.key()]


def _opened_at(item: InventoryItem, meta: dict, tz: ZoneInfo) -> tuple | None:
    if meta["opened_at"]:
        return meta["opened_at"]
    if item.opened_date:
        return S.day_bounds(item.opened_date, tz)
    return None


def item_status(db: Session, user: User, item: InventoryItem, now: datetime | None = None, cutoff: datetime | None = None,
                pre: Prefetch | None = None) -> dict:
    """cutoff(M6.1) = 분석 기준 시점(이 재료를 실제로 조리에 쓴 때 등). 주면 그 뒤의 보관 기록은 쓰지 않는다(회수 정보는 확인 시각과 별개)."""
    now = now or datetime.now(UTC)
    tz = _tz(user)
    entry = S.match_food(item.custom_name, item.food_kind.value if item.food_kind else None, opened=item.opened_date is not None)
    ch, meta = item_changes(db, item, pre)
    unsure = 0
    if cutoff is not None:
        segs, unsure = S.segments_until(ch, cutoff)
        now = cutoff
    else:
        segs = S.segments(ch, now, end=meta["discarded"])
    attach_hot(db, segs, item_id=item.id, answers=None if pre is None else pre.hot.get(item.id, {}))
    if item.purchase_date:
        a = S.day_bounds(item.purchase_date, tz)
        anchor = (a[0], a[1], "구매일")
    else:
        anchor = (None, item.created_at, "등록 시각(구매일 기록 없음 — 실제 경과는 더 길 수 있음)")
    op_at = _opened_at(item, meta, tz)
    if cutoff is not None and op_at and op_at[0] and op_at[0] > cutoff:
        op_at = None  # 기준 시점 뒤에 연 기록은 쓰지 않음
    r = S.evaluate(entry, segs, now=now, anchor=anchor, opened=bool(op_at) or (cutoff is None and bool(item.opened_date)), expiry=item.expiry_date,
                   recall_level=_recall_level(db, user, item, None if pre is None else pre.notices), tz=tz, opened_at=op_at,
                   thaw_done=meta["thaw_done"] if not (cutoff and meta["thaw_done"] and (meta["thaw_done"][1] or cutoff) > cutoff) else None,
                   unsure_changes=unsure)
    r["segments"] = [{"location": s.location, "label": S.LOC_KO.get(s.location, s.location),
                      "start": _span(s.start_lo, s.start_hi, tz), "end": _span(s.end_lo, s.end_hi, tz) if (s.end_hi and s.end_hi < now - timedelta(minutes=1)) else "지금까지",
                      "duration": f"{S._fmt_h(s.dur()[0])}~{S._fmt_h(s.dur()[1])}" if s.dur()[1] != s.dur()[0] else S._fmt_h(s.dur()[0]),
                      "basis": BASIS_KO.get(s.basis, s.basis), "temp_c": s.temp_c} for s in segs]
    r["mapping"] = None if entry is None else {k: entry[k] for k in ("id", "state", "level", "level_label", "foodkeeper_ids", "composite")}
    r["anchor"] = anchor[2]
    r["analysis_cutoff"] = cutoff.isoformat() if cutoff else None
    return r


def _span(lo: datetime | None, hi: datetime | None, tz: ZoneInfo) -> str:
    f = lambda t: t.astimezone(tz).strftime("%m/%d %H:%M")  # noqa: E731
    if lo is None and hi is None:
        return "모름"
    if lo is None:
        return f"{f(hi)} 이전"
    if hi is None or lo == hi:
        return f(lo)
    return f"{f(lo)}~{f(hi)}"


@router.get("/storage/items")
def storage_items(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    items = list(db.scalars(sa.select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.deleted_at.is_(None),
                                                            InventoryItem.status == InventoryStatus.ACTIVE)))
    out = []
    pre = Prefetch(db, user, items)
    for it in items:
        r = item_status(db, user, it, pre=pre)
        bar = r["bars"][0] if r["bars"] else None
        out.append({"id": str(it.id), "name": it.custom_name, "overall": r["overall"], "overall_label": r["overall_label"],
                    "location": r["current_location_label"], "action": r["actions"][0] if r["actions"] else None,
                    "bar": bar, "mapping_level": r["mapping"]["level_label"] if r["mapping"] else "대응 불가"})
    order = {c: i for i, c in enumerate(S.PRIORITY)}
    return sorted(out, key=lambda x: order[x["overall"]])


@router.get("/storage/items/{item_id}")
def storage_item(item_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    it = _own(db, user, item_id)
    r = item_status(db, user, it)
    entry = S.match_food(it.custom_name, it.food_kind.value if it.food_kind else None, opened=it.opened_date is not None)
    rules = list(entry["guidance"]) if entry else []
    for a in r["actions"]:
        rules += a["rules"]
    for f in r["findings"]:
        rules += f["rules"]
    unknown = ["실제 식품 내부 온도(잰 값만 써요)"]
    if not it.purchase_date:
        unknown.append("구매일 — 등록 시각부터만 셌어요")
    if any(s["basis"].startswith("기록한 시각 이전") or s["basis"].startswith("등록할 때") for s in r["segments"]):
        unknown.append("보관 위치를 실제로 바꾼 정확한 때")
    return {"name": it.custom_name, **r, "guidance": S.rule_quotes(rules), "unknown": unknown,
            "foodkeeper_source": S.fk()["source"],
            "notice": "공식 일반 권고와 기록을 비교한 관리 안내예요. 이 식품이 안전하거나 상했다는 판정이 아니에요. 제품 포장의 보관 방법·소비기한이 우선이에요."}


class StorageEventIn(BaseModel):
    event: Literal["STORE", "MOVE", "OPEN", "THAW_START", "THAW_DONE", "DISCARD", "PURCHASE", "USE_PART", "COOK"]  # USE_PART·COOK = 실제 사용 시각(선택)
    location: Literal["ROOM", "FRIDGE", "FREEZER", "FRIDGE_THAW", "UNKNOWN"] | None = None
    when: When = Field(default_factory=lambda: When(precision="NOW"))
    measured_temp_c: float | None = Field(default=None, ge=-40, le=100)


@router.post("/storage/items/{item_id}/events", status_code=status.HTTP_201_CREATED)
def storage_event(item_id: uuid.UUID, body: StorageEventIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    it = _own(db, user, item_id)
    if body.event in ("STORE", "MOVE") and not body.location:
        raise HTTPException(status_code=422, detail="어디에 두었는지 골라 주세요.")
    if body.event == "THAW_START" and body.location not in (None, "FRIDGE_THAW", "ROOM"):
        raise HTTPException(status_code=422, detail="해동 장소를 확인해 주세요.")
    tz = _tz(user)
    precision, lo, hi = body.when.interval(tz)
    basis = {"EXACT": "USER_GIVEN", "RANGE": "USER_GIVEN", "DATE": "USER_GIVEN", "UNKNOWN": "UNKNOWN"}[precision]
    if body.when.precision == "NOW":
        basis = "CONFIRMED_NOW"
    loc = body.location
    if body.event == "THAW_START" and loc is None:
        loc = "FRIDGE_THAW"
    if body.event == "THAW_DONE" and loc is None:
        loc = "FRIDGE"
    db.add(StorageEvent(user_id=user.id, inventory_item_id=it.id, event=body.event, location=loc, at_earliest=lo, at_latest=hi, time_basis=basis,
                        measured_temp_c=body.measured_temp_c))
    changes: dict = {}
    if loc in LOC2ST and it.storage_type != LOC2ST[loc]:
        changes["storage_type"] = LOC2ST[loc]
    if body.event == "OPEN" and it.opened_date is None:
        changes["opened_date"] = (hi or datetime.now(UTC)).astimezone(tz).date()
    if changes:
        inventory_service.apply_changes(db, it, changes)
    db.commit()
    return storage_item(item_id, user, db)


class HotIn(BaseModel):
    segment: str = Field(min_length=3, max_length=80)
    answer: Literal["YES", "NO", "DK"]


def _save_hot(db: Session, user: User, segment: str, answer: str, *, item_id=None, leftover_id=None) -> None:
    q = sa.update(StorageHotAnswer).where(StorageHotAnswer.segment_key == segment, StorageHotAnswer.superseded_at.is_(None))
    q = q.where(StorageHotAnswer.inventory_item_id == item_id) if item_id else q.where(StorageHotAnswer.leftover_id == leftover_id)
    db.execute(q.values(superseded_at=datetime.now(UTC)))
    db.add(StorageHotAnswer(user_id=user.id, inventory_item_id=item_id, leftover_id=leftover_id, segment_key=segment, answer=answer))
    db.commit()


@router.post("/storage/items/{item_id}/hot")
def storage_item_hot(item_id: uuid.UUID, body: HotIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """선택 질문 답. 온도를 묻지 않는다. 이 식품의 그 상온 구간에만 붙는다."""
    it = _own(db, user, item_id)
    keys = {a["segment"] for a in item_status(db, user, it)["asks"]} | {s.key() for s in S.segments(item_changes(db, it)[0], datetime.now(UTC)) if s.location == "ROOM"}
    if body.segment not in keys:
        raise HTTPException(status_code=422, detail="이 식품의 상온 보관 구간이 아니에요.")
    _save_hot(db, user, body.segment, body.answer, item_id=it.id)
    return storage_item(item_id, user, db)


# ───────────────────────── 남은 음식 ─────────────────────────

def leftover_changes(db: Session, user: User, lo: Leftover) -> tuple[list[S.Change], tuple]:
    evs = list(db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.leftover_id == lo.id).order_by(LeftoverEvent.seq)))
    done = cook_done(db, user.id, lo.cook_ref)
    c0_lo, c0_hi = (done if done else (None, lo.cooked_at))
    ch = [S.Change("ROOM", c0_lo, c0_hi, "USER_GIVEN" if done else "PRESSED", "cook")]  # 조리 직후는 상온(식히는 중)으로 둔다
    # QA-03: '이 요리 했어요 → 남김'은 한 요청에서 CREATE(위치 없음)와 STORE(위치)를 함께 남긴다. 이때 CREATE 를 '위치 모름' 구간으로 보면
    # 방금 냉장한 남은 음식이 모두 '보관 정보 부족'이 되고 남은 음식 이력(조리 뒤 1분 안 냉장)과 모순 → 5초 안에 위치 있는 기록이 이어지면 CREATE 는 구간으로 쓰지 않음.
    placed = [e.created_at for e in evs if e.event in ("STORE", "EDIT") and e.storage and e.created_at is not None]
    for e in evs:
        if e.event == "CREATE" and not e.storage and e.created_at is not None and any(
                timedelta(0) <= t - e.created_at <= timedelta(seconds=5) for t in placed):
            continue
        if e.event in ("STORE", "CREATE", "EDIT") and (e.storage or e.event == "CREATE"):
            if e.time_basis == "PRESSED" or e.at_latest is None and e.at_earliest is None or (e.event == "CREATE" and not e.storage):
                a, b = (None, e.at_latest or e.created_at)  # 위치를 고르지 않은 등록은 '등록 시각 이전 언젠가부터 모름'(등록 시각까지 상온이었다고 보지 않음)
                # QA-03: 위치를 고른 '누른 시각 이전' 보관은 조리를 마친 뒤에 일어난 일 → 조리 완료 시각을 정확히 알면 그때가 하한
                # (재고 이력의 '누른 시각 이전' 변경이 직전 변경 시각을 하한으로 쓰는 것과 같은 방식). 위치 없는 등록은 그대로 모름.
                if e.storage and e.time_basis == "PRESSED" and done and c0_lo is not None and (b is None or c0_lo <= b):
                    a = c0_lo
            else:
                a, b = e.at_earliest, e.at_latest
            # M6.1: 보관 위치를 고르지 않은 기록은 '위치 모름'으로 둔다(조리 직후 상온이 계속됐다고 간주하지 않음)
            ch.append(S.Change(e.storage or "UNKNOWN", a, b, e.time_basis or "PRESSED", "leftover_event"))
    return ch, (c0_lo, c0_hi)


@router.get("/storage/leftovers/{leftover_id}")
def storage_leftover(leftover_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    lo = db.get(Leftover, leftover_id)
    if lo is None or lo.user_id != user.id:
        raise HTTPException(status_code=404, detail="남은 음식을 찾을 수 없어요.")
    tz = _tz(user)
    now = datetime.now(UTC)
    entry = S.match_food(lo.name, cooked=True)
    ch, c0 = leftover_changes(db, user, lo)
    end = lo.updated_at if lo.status in ("FINISHED", "DISCARDED", "OTHERS_ATE") else None
    segs = S.segments(ch, now, end=end)
    attach_hot(db, segs, leftover_id=lo.id)
    r = S.evaluate(entry, segs, now=now, anchor=(c0[0], c0[1], "조리를 마친 때" if c0[0] else "'이 요리 했어요'를 누른 시각 이전"), cooked=True, tz=tz)
    rules = list(entry["guidance"]) + [x for a in r["actions"] for x in a["rules"]] + [x for f in r["findings"] for x in f["rules"]]
    r["segments"] = [{"location": s.location, "label": S.LOC_KO.get(s.location, s.location), "start": _span(s.start_lo, s.start_hi, tz),
                      "duration": S._fmt_h(s.dur()[0]) + ("" if s.dur()[1] == s.dur()[0] else f"~{S._fmt_h(s.dur()[1])}"),
                      "basis": BASIS_KO.get(s.basis, s.basis)} for s in segs]
    return {"name": lo.name, "status": lo.status, **r, "guidance": S.rule_quotes(rules),
            "mapping": {k: entry[k] for k in ("id", "level", "level_label", "foodkeeper_ids")},
            "notice": "남은 음식 보관 기록을 공식 권고와 비교한 안내예요. 먹어도 된다는 판정이 아니에요."}


# ───────────────────────── QA-01: 남은 음식 예정 보관 안내(읽기 전용) ─────────────────────────
# 예정 기간은 저장하지 않는다(실제 섭취·보관 기록 아님) → 배 아파요 분석 입력에 섞이지 않는다. 계산: app/services/leftover_plan.py

PlanKey = Literal["TODAY", "TOMORROW", "IN_2", "IN_3_4", "IN_5_PLUS", "UNKNOWN"]


@router.get("/storage/guide")
def storage_guide(name: str = Query(min_length=1, max_length=100), kind: str | None = Query(default=None, max_length=20), opened: bool = False,
                  user: User = Depends(get_current_user)) -> dict:
    """QA-03: 식품 처음 등록할 때 보관 방법 안내(읽기 전용, 저장 안 함). 추천 위치 ≠ 실제 보관 위치."""
    from app.services.storage_guide import guide

    _ = user
    return guide(name, kind, opened)


@router.get("/storage/plan-advice")
def storage_plan_advice(name: str = Query(min_length=1, max_length=100), plan: PlanKey = "UNKNOWN",
                        cooked_at: datetime | None = None, user: User = Depends(get_current_user)) -> dict:
    """요리 직후 남은 음식 저장 전: 음식 이름 + 예정 + (선택) 요리를 마친 때. 보관 기록이 아직 없으므로 공식 지식만 쓴다."""
    from app.services import leftover_plan as LP

    now = datetime.now(UTC)
    if cooked_at is not None and cooked_at.tzinfo is None:
        cooked_at = cooked_at.replace(tzinfo=UTC)
    elapsed, known = LP.elapsed_since(cooked_at, cooked_at, now) if cooked_at else (0.0, False)
    _ = user
    return LP.advise(name, plan, elapsed_days=elapsed, start_known=known)


@router.get("/storage/leftovers/{leftover_id}/plan-advice")
def storage_leftover_plan_advice(leftover_id: uuid.UUID, plan: PlanKey = "UNKNOWN", user: User = Depends(get_current_user),
                                 db: Session = Depends(get_db)) -> dict:
    """이미 있는 남은 음식: 지금까지의 실제 보관 기록 판정(공통 정책)을 먼저 보고, 예정에 맞는 보관 방법을 안내한다."""
    from app.services import leftover_plan as LP

    detail = storage_leftover(leftover_id, user, db)  # 소유자 확인(404)·현재 판정 재사용
    lo = db.get(Leftover, leftover_id)
    _, c0 = leftover_changes(db, user, lo)
    elapsed, known = LP.elapsed_since(c0[0], c0[1], datetime.now(UTC))
    # QA-02: policy.blocked 는 '안내를 보류한 행동 목록'이라 정보 부족(E)만으로도 차 있다 → 그것을 '먹지 않기'로 보면
    # 정보 부족 음식이 폐기 권고처럼 안내되고 상세 판정(E)과 모순된다. 먹지 않기는 회수·폐기·섭취 금지 단계(1·2)일 때만.
    blocked = (detail.get("policy") or {}).get("top_tier") in (1, 2) or any(
        a.get("code") in ("DISCARD", "DO_NOT_EAT", "DO_NOT_EAT_SUGGESTED") for a in detail.get("actions", []))
    return LP.advise(lo.name, plan, elapsed_days=elapsed, start_known=known, history_overall=detail.get("overall"),
                     history_blocked=blocked)


@router.post("/storage/leftovers/{leftover_id}/hot")
def storage_leftover_hot(leftover_id: uuid.UUID, body: HotIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    lo = db.get(Leftover, leftover_id)
    if lo is None or lo.user_id != user.id:
        raise HTTPException(status_code=404, detail="남은 음식을 찾을 수 없어요.")
    keys = {s.key() for s in S.segments(leftover_changes(db, user, lo)[0], datetime.now(UTC)) if s.location == "ROOM"}
    if body.segment not in keys:
        raise HTTPException(status_code=422, detail="이 음식의 상온 보관 구간이 아니에요.")
    _save_hot(db, user, body.segment, body.answer, leftover_id=lo.id)
    return storage_leftover(leftover_id, user, db)


def leftover_status_at(db: Session, user: User, lo: Leftover, cutoff: datetime) -> dict:
    """M6.1 섭취 시점 기준 남은 음식 보관 상태: cutoff(실제 섭취 시각) 뒤의 보관 기록은 쓰지 않는다."""
    ch, c0 = leftover_changes(db, user, lo)
    segs, unsure = S.segments_until(ch, cutoff)
    attach_hot(db, segs, leftover_id=lo.id)
    return S.evaluate(S.match_food(lo.name, cooked=True), segs, now=cutoff, anchor=(c0[0], c0[1], ""), cooked=True, unsure_changes=unsure)


# ───────────────────────── 식품 관리 습관 ─────────────────────────

@router.get("/storage/habits")
def storage_habits(days: int = Query(default=60, ge=7, le=180), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """반복되는 관리 방식만 센다. 이 습관 때문에 식중독 확률이 몇 % 오른다는 식으로 말하지 않는다."""
    since = datetime.now(UTC) - timedelta(days=days)
    now = datetime.now(UTC)
    los = list(db.scalars(sa.select(Leftover).where(Leftover.user_id == user.id, Leftover.created_at >= since)))
    room_after_cook = out_and_back = unknown_lo = 0
    for lo in los:
        ch, c0 = leftover_changes(db, user, lo)
        segs = S.segments(ch, now)
        r = S.evaluate(S.match_food(lo.name, cooked=True), segs, now=now, anchor=(c0[0], c0[1], ""), cooked=True)
        codes = {f["code"] for f in r["findings"]}
        room_after_cook += bool(codes & {"ROOM_OVER_2H"})
        locs = [s.location for s in segs[1:]]
        out_and_back += any(locs[i] in ("FRIDGE", "FREEZER") and locs[i + 1] == "ROOM" and i + 2 < len(locs) and locs[i + 2] in ("FRIDGE", "FREEZER")
                            for i in range(len(locs) - 2))
        unknown_lo += bool(codes & {"ROOM_MAYBE_OVER_2H", "NO_LOCATION"}) or any(s.location == "UNKNOWN" for s in segs)
    items = list(db.scalars(sa.select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.created_at >= since,
                                                            InventoryItem.deleted_at.is_(None))))
    thaw_counter = no_compare = 0
    pre = Prefetch(db, user, items) if items else None  # QA-02: N+1 제거(결과 같음)
    for it in items:
        r = item_status(db, user, it, now, pre=pre)
        codes = {f["code"] for f in r["findings"]}
        thaw_counter += "THAW_ON_COUNTER" in codes
        no_compare += r["overall"] in ("E", "G")
    contacts = db.scalar(sa.select(sa.func.count()).select_from(CookContact).where(CookContact.user_id == user.id, CookContact.created_at >= since,
                                                                                   CookContact.contact.in_(("CONFIRMED", "DK")), CookContact.superseded_at.is_(None))) or 0
    rows = [("ROOM_AFTER_COOK", "조리 후 상온에 2시간 넘게 둔 기록", room_after_cook, ["COOKED_NO_ROOM"]),
            ("OUT_AND_BACK", "남은 음식을 꺼냈다가 다시 넣은 기록", out_and_back, ["COOKED_NO_ROOM"]),
            ("RAW_CONTACT", "날고기·해산물과 다른 재료가 같은 도구에 닿았다고 답한(또는 모른다고 답한) 기록", contacts, ["SEPARATE_RAW"]),
            ("THAW_COUNTER", "상온 해동으로 보이는 기록", thaw_counter, ["THAW_SAFE"]),
            ("NO_COMPARE", "보관 정보가 부족하거나 기준이 없어 비교하지 못한 식품", no_compare, []),
            ("UNKNOWN_LEFTOVER", "보관 위치·시각이 불확실한 남은 음식", unknown_lo, [])]
    habits = [{"code": c, "label": l, "count": n, "repeated": n >= 2, "guidance": S.rule_quotes(g)} for c, l, n, g in rows]
    return {"days": days, "leftovers": len(los), "items": len(items), "habits": habits,
            "notice": "반복되는 식품 관리 방식을 보여 줄 뿐이에요. 이 습관 때문에 식중독 가능성이 몇 % 오른다는 뜻이 아니에요."}


# ───────────────────────── 연구용 성장 모델(제한) ─────────────────────────
import json as _json  # noqa: E402
from functools import lru_cache as _lru  # noqa: E402
from pathlib import Path as _Path  # noqa: E402


@_lru(maxsize=1)
def _growth() -> dict:
    return _json.loads((_Path(__file__).resolve().parent.parent.parent / "data" / "growth_model_v1.json").read_text(encoding="utf-8"))


@router.get("/research/growth-model")
def growth_model(organism: str = "LISTERIA_MONOCYTOGENES", food: str = "SALMON_SOUSVIDE", strain: str | None = None,
                 temp_c: float | None = None, treatment_min: int | None = None) -> dict:
    """공개 실측 데이터로 재현한 성장 곡선(연구·교육용). 확보·검증한 조건(리스테리아·수비드 처리 연어·4/8℃)만.
    사용자 식품·보관 기록을 입력으로 받지 않는다. 범위 밖이면 정량 결과를 주지 않는다(404)."""
    g = _growth()
    if organism != "LISTERIA_MONOCYTOGENES" or food != "SALMON_SOUSVIDE":
        raise HTTPException(status_code=404, detail="이 미생물·식품에는 실제 데이터로 검증한 성장 모델이 없어요.")
    if temp_c is not None and temp_c not in g["temps_c"]:
        raise HTTPException(status_code=404, detail="검증한 온도(4℃·8℃) 밖이라 정량 결과를 주지 않아요(온도 2개뿐이라 보간·외삽 검증 불가).")
    fits = [f for f in g["fits"] if (strain is None or f["strain"] == strain) and (temp_c is None or f["temp_c"] == temp_c)
            and (treatment_min is None or f["treatment_min"] == treatment_min)]
    if not fits:
        raise HTTPException(status_code=404, detail="검증한 조건이 아니에요.")
    return {"status": g["status"], "organism": g["organism"], "matrix": g["matrix"], "model": g["model"], "data": g["data"],
            "conditions": [{k: f.get(k) for k in ("strain", "temp_c", "treatment_min", "model", "y0", "mu_log10_per_day", "lag_day", "ymax", "rmse",
                                                  "author_mu", "author_lag", "author_rmse", "curve")} for f in fits],
            "loto_summary": g["loto_summary"], "reproduction": {k: v for k, v in g["reproduction"].items()}, "use_limits": g["use_limits"],
            "comparison": _json.loads((_Path(__file__).resolve().parent.parent.parent / "data" / "growth_model_compare_v1.json").read_text(encoding="utf-8")),
            "notice": "실험실에서 균을 접종한 연어의 측정 곡선과 모델 재현이에요. 내 냉장고 식품의 균 수·오염 여부를 나타내지 않아요."}

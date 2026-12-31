"""M2 — 함께 먹은 식사·공통 식재료·동의한 참여자 증상 비교. (진단 아님)

- POST /shared-meals                      내 조리·식사 기록으로 공동 식사 만들기(재료·구매 단위 사본)
- POST /shared-meals/{id}/invites         초대 코드 만들기(만든 사람만, 1회용·24시간)
- POST /shared-meals/join                 초대 코드로 참여(본인 계정). 실패가 많으면 잠시 막음
- GET  /shared-meals                      내가 만든·참여한 공동 식사
- GET  /shared-meals/{id}                 음식·참여자·각자 확인한 섭취·공통 노출·(공유 동의한 참여자만) 증상 비교
- POST /shared-meals/{id}/intakes         내가 실제로 먹은 음식(먹음·일부·안 먹음·모름) — 내 '먹은 것' 기록에도 남김
- POST /shared-meals/{id}/health-share    내 증상·식후 상태를 다른 참여자에게 보여 주기(켜기·끄기, 불편감 동의 필요)
- POST /shared-meals/{id}/leave           참여 취소(내 섭취 표시 삭제, 내 개인 식사 기록은 남김)
- DELETE /shared-meals/{id}               만든 사람이 삭제
원칙: 증상을 공유하지 않았거나 기록이 없으면 '증상 없음'으로 보지 않는다. 여러 명이 비슷한 증상이어도 원인을 정하지 않는다.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.feature_flags import require_shared, shared_enabled
from app.api.routes.m13 import When
from app.core.enums import DiningType
from app.db.session import get_db
from app.models import (InventoryItem, MealCheck, MealLog, SharedMeal, SharedMealIntake, SharedMealInvite, SharedMealItem,
                        SharedMealMember, SymptomLog, User)
from app.services.idempotency import claim
from app.services.ingredients import is_pantry, normalize
from app.services.recovery_limit import is_blocked, record_failure
from app.services.symptom_m11 import load_candidates

router = APIRouter(tags=["m2"])
INVITE_TTL = timedelta(hours=24)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 헷갈리는 글자(0·O·1·I) 제외
LEVEL_KO = {"SAME_DISH": "같은 음식을 먹음", "SAME_BATCH": "같은 조리분을 먹음", "SAME_PURCHASE": "같은 구매분 재료가 들어간 음식을 먹음",
            "SAME_LOT": "구매분은 다르지만 제조번호가 같은 재료", "SAME_KIND": "같은 종류 재료(구매분 확인 안 됨)",
            "RECIPE_ONLY": "레시피에만 있는 재료(실제 사용 확인 안 됨)"}
SYMPTOM_KO = {"DIARRHEA": "설사", "VOMITING": "구토", "NAUSEA": "메스꺼움", "STOMACH_PAIN": "복통", "FEVER": "열", "BLOODY_STOOL": "혈변"}


def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def _member(db: Session, meal_id: uuid.UUID, user: User) -> tuple[SharedMeal, SharedMealMember]:
    m = db.get(SharedMeal, meal_id)
    mem = db.scalar(sa.select(SharedMealMember).where(SharedMealMember.shared_meal_id == meal_id, SharedMealMember.user_id == user.id)) if m else None
    if m is None or mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="공동 식사를 찾을 수 없어요.")
    return m, mem


def _snapshot(db: Session, user: User, kind: str, ref: str) -> tuple[str, datetime | None, list[dict]]:
    """내 기록에서 음식 이름·만든 때·재료(근거·구매 단위·제조번호) 사본."""
    c = next((x for x in load_candidates(db, user) if x.key == f"{kind}:{ref}"), None)
    if c is None or kind not in ("cook", "meal"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="내 조리·식사 기록에서 찾을 수 없어요.")
    lots = {}
    ids = [uuid.UUID(i.unit_id) for i in c.ingredients if i.unit_id]
    if ids:
        lots = {str(i.id): i.lot_no for i in db.scalars(sa.select(InventoryItem).where(InventoryItem.id.in_(ids)))}
    ings = [{"name": i.name, "basis": i.basis, "unit_id": i.unit_id, "lot": lots.get(i.unit_id or "")} for i in c.ingredients]
    return c.name, c.record_at, ings


class CreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=40)
    records: list[dict] = Field(min_length=1, max_length=10)  # [{"kind": "cook"|"meal", "ref": "..."}]
    label: str = Field(default="나", max_length=20)


@router.post("/shared-meals", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_shared)])
def create(body: CreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    m = SharedMeal(owner_id=user.id, title=body.title.strip())
    db.add(m)
    db.flush()
    db.add(SharedMealMember(shared_meal_id=m.id, user_id=user.id, role="OWNER", label=body.label.strip() or "나"))
    for r in body.records:
        name, made, ings = _snapshot(db, user, str(r.get("kind")), str(r.get("ref")))
        db.add(SharedMealItem(shared_meal_id=m.id, source_kind=str(r["kind"]), source_ref=str(r["ref"]), name=name, made_at=made,
                              ingredients=ings))
    db.commit()
    return {"id": str(m.id)}


@router.post("/shared-meals/{meal_id}/invites", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_shared)])
def invite(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    m, mem = _member(db, meal_id, user)
    if mem.role != "OWNER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="만든 사람만 초대할 수 있어요.")
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    exp = datetime.now(UTC) + INVITE_TTL
    db.add(SharedMealInvite(shared_meal_id=m.id, code_hash=_hash(code), expires_at=exp))
    db.commit()
    return {"code": code, "expires_at": exp.isoformat(), "note": "한 사람만 쓸 수 있고 24시간 뒤 사라져요. 코드는 다시 보여 주지 않아요."}


class JoinIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    label: str = Field(default="", max_length=20)


@router.post("/shared-meals/join", dependencies=[Depends(require_shared)])
def join(body: JoinIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    key = f"share-join:{user.id}"
    now = datetime.now(UTC)
    if is_blocked(db, key, now):
        raise HTTPException(status_code=429, detail="잘못된 코드를 여러 번 넣었어요. 잠시 뒤 다시 해 주세요.")
    inv = db.scalar(sa.select(SharedMealInvite).where(SharedMealInvite.code_hash == _hash(body.code)).with_for_update())
    if inv is None or inv.used_at is not None or inv.expires_at < now:
        record_failure(db, key, now)
        db.commit()
        reason = "코드를 찾을 수 없어요." if inv is None else "이미 사용한 코드예요." if inv.used_at else "만료된 코드예요."
        raise HTTPException(status_code=status.HTTP_410_GONE if inv is not None else status.HTTP_404_NOT_FOUND, detail=reason)
    exists = db.scalar(sa.select(SharedMealMember).where(SharedMealMember.shared_meal_id == inv.shared_meal_id, SharedMealMember.user_id == user.id))
    if exists is None:
        n = db.scalar(sa.select(sa.func.count()).select_from(SharedMealMember).where(SharedMealMember.shared_meal_id == inv.shared_meal_id))
        db.add(SharedMealMember(shared_meal_id=inv.shared_meal_id, user_id=user.id, role="MEMBER",
                                label=body.label.strip() or f"참여자 {n}"))
    inv.used_at, inv.used_by = now, user.id
    db.commit()
    return {"id": str(inv.shared_meal_id)}


@router.get("/shared-meals")
def mine(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(sa.select(SharedMeal, SharedMealMember).join(SharedMealMember, SharedMealMember.shared_meal_id == SharedMeal.id)
                      .where(SharedMealMember.user_id == user.id).order_by(SharedMeal.created_at.desc())).all()
    tz = _tz(user)
    return [{"id": str(m.id), "title": m.title, "role": mem.role, "created": m.created_at.astimezone(tz).strftime("%m/%d %H:%M"),
             "health_share": mem.health_share_at is not None} for m, mem in rows]


class IntakeIn(BaseModel):
    item_id: uuid.UUID
    status: Literal["EATEN", "PARTIAL", "NOT_EATEN", "UNKNOWN"]
    when: When = Field(default_factory=lambda: When(precision="UNKNOWN"))


@router.post("/shared-meals/{meal_id}/intakes", dependencies=[Depends(require_shared)])
def set_intakes(meal_id: uuid.UUID, body: list[IntakeIn], user: User = Depends(get_current_user), db: Session = Depends(get_db),
                idempotency_key: str | None = Header(default=None)) -> dict:
    """내가 확인한 것만. 먹음·일부면 내 '먹은 것'(평소 식사 기록)에도 같은 음식을 남긴다(재료 이름 사본, 구매분은 만든 사람 것)."""
    m, mem = _member(db, meal_id, user)
    cl = claim(db, user, idempotency_key, f"shared-intake:{meal_id}")
    if cl.replay is not None:
        return cl.replay
    items = {i.id: i for i in db.scalars(sa.select(SharedMealItem).where(SharedMealItem.shared_meal_id == m.id))}
    tz = _tz(user)
    now = datetime.now(UTC)
    for x in body:
        it = items.get(x.item_id)
        if it is None:
            raise HTTPException(status_code=404, detail="이 공동 식사의 음식이 아니에요.")
        prev = db.scalar(sa.select(SharedMealIntake).where(SharedMealIntake.member_id == mem.id, SharedMealIntake.item_id == it.id,
                                                           SharedMealIntake.superseded_at.is_(None)))
        if prev is not None:
            prev.superseded_at = now
        precision, a, b = x.when.interval(tz) if x.status in ("EATEN", "PARTIAL") else ("UNKNOWN", None, None)
        own = prev.own_meal_log_id if prev is not None else None
        if x.status in ("EATEN", "PARTIAL") and own is None and mem.role != "OWNER":
            ml = MealLog(user_id=user.id, name=it.name, eaten_at=a or now, eaten_latest=b, eaten_precision=precision if a else "UNKNOWN",
                         origin="OTHER", purpose="GENERAL", dining_type=DiningType.UNKNOWN,
                         main_ingredients=[g["name"] for g in it.ingredients if g.get("basis") in ("ACTUAL", "RECORDED")][:8] or None)
            db.add(ml)
            db.flush()
            own = ml.id
        db.add(SharedMealIntake(member_id=mem.id, item_id=it.id, status=x.status, precision=precision, eaten_earliest=a, eaten_latest=b,
                                own_meal_log_id=own))
    out = cl.done({"saved": len(body)})
    db.commit()
    return out


class ShareIn(BaseModel):
    share: bool


@router.post("/shared-meals/{meal_id}/health-share")
def health_share(meal_id: uuid.UUID, body: ShareIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _, mem = _member(db, meal_id, user)
    if body.share:
        require_shared()  # M6: 켜기만 막고 끄기는 허용
    if body.share and user.symptom_consent_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="먼저 '배 아파요'에서 불편감 기록 사용에 동의해 주세요.")
    mem.health_share_at = datetime.now(UTC) if body.share else None
    db.commit()
    return {"health_share": mem.health_share_at is not None}


@router.post("/shared-meals/{meal_id}/leave")
def leave(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    m, mem = _member(db, meal_id, user)
    if mem.role == "OWNER":
        raise HTTPException(status_code=409, detail="만든 사람은 공동 식사를 삭제할 수 있어요.")
    db.delete(mem)  # 내 섭취 표시도 함께 삭제(CASCADE). 내 개인 식사 기록(meal_logs)은 남김
    db.commit()
    return {"left": True}


@router.delete("/shared-meals/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    m, mem = _member(db, meal_id, user)
    if mem.role != "OWNER":
        raise HTTPException(status_code=403, detail="만든 사람만 삭제할 수 있어요.")
    db.delete(m)
    db.commit()


def common_exposure(items: list[SharedMealItem], eaten: dict[str, set[uuid.UUID]]) -> list[dict]:
    """참여자별 실제로 먹었다고 확인한 음식 → 둘 이상이 같이 노출된 것만, 근거 수준별로."""
    by_id = {i.id: i for i in items}
    out = []
    members = [k for k, v in eaten.items() if v]
    for it in items:
        who = [k for k in members if it.id in eaten[k]]
        if len(who) >= 2:
            out.append({"level": "SAME_DISH", "label": LEVEL_KO["SAME_DISH"], "what": it.name, "members": who, "via": [it.name]})
    batches: dict[str, list] = {}
    for it in items:
        if it.source_kind == "cook":
            batches.setdefault(it.source_ref, []).append(it)
    for ref, its in batches.items():
        if len(its) > 1:
            who = [k for k in members if any(i.id in eaten[k] for i in its)]
            if len(who) >= 2:
                out.append({"level": "SAME_BATCH", "label": LEVEL_KO["SAME_BATCH"], "what": its[0].name, "members": who, "via": [i.name for i in its]})
    units: dict[str, list] = {}
    lots: dict[tuple[str, str], list] = {}
    kinds: dict[str, list] = {}
    planned: dict[str, list] = {}
    for it in items:
        for g in it.ingredients:
            if is_pantry(normalize(g["name"])) and not g.get("unit_id"):
                continue  # 물·소금 같은 기본 양념은 공통 재료로 보여 주지 않음(냉장고 구매분이면 남김)
            if g.get("basis") in ("ACTUAL", "RECORDED"):
                if g.get("unit_id"):
                    units.setdefault(g["unit_id"], []).append((it, g))
                if g.get("lot"):
                    lots.setdefault((normalize(g["name"]), g["lot"].strip().upper()), []).append((it, g))
                kinds.setdefault(normalize(g["name"]), []).append((it, g))
            elif g.get("basis") == "PLANNED":
                planned.setdefault(normalize(g["name"]), []).append((it, g))
    seen_kind = set()

    def add(level: str, name: str, pairs: list, extra: dict | None = None) -> bool:
        dishes = {it.id for it, _ in pairs}
        who = [k for k in members if eaten[k] & dishes]
        if len(who) >= 2 and len(dishes) >= 1:
            out.append({"level": level, "label": LEVEL_KO[level], "what": name, "members": who,
                        "via": sorted({it.name for it, _ in pairs}), **(extra or {})})
            return True
        return False

    for uid, pairs in units.items():
        if len({it.id for it, _ in pairs}) >= 2 and add("SAME_PURCHASE", pairs[0][1]["name"], pairs, {"unit_id": uid}):
            seen_kind.add(normalize(pairs[0][1]["name"]))
    for (k, lot), pairs in lots.items():
        if len({g.get("unit_id") for _, g in pairs}) >= 2:
            add("SAME_LOT", pairs[0][1]["name"], pairs, {"lot": lot})
    for k, pairs in kinds.items():
        if k not in seen_kind and len({it.id for it, _ in pairs}) >= 2:
            add("SAME_KIND", pairs[0][1]["name"], pairs)
    for k, pairs in planned.items():
        if len({it.id for it, _ in pairs}) >= 2:
            add("RECIPE_ONLY", pairs[0][1]["name"], pairs)
    return out


@router.get("/shared-meals/{meal_id}", dependencies=[Depends(require_shared)])
def detail(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    m, me = _member(db, meal_id, user)
    tz = _tz(user)
    items = list(db.scalars(sa.select(SharedMealItem).where(SharedMealItem.shared_meal_id == m.id)))
    members = list(db.scalars(sa.select(SharedMealMember).where(SharedMealMember.shared_meal_id == m.id).order_by(SharedMealMember.joined_at)))
    intakes = list(db.scalars(sa.select(SharedMealIntake).where(SharedMealIntake.member_id.in_([x.id for x in members]),
                                                                SharedMealIntake.superseded_at.is_(None))))
    lab = {x.id: x.label for x in members}
    eaten: dict[str, set] = {x.label: set() for x in members}
    st: dict[tuple, SharedMealIntake] = {(i.member_id, i.item_id): i for i in intakes}
    for i in intakes:
        if i.status in ("EATEN", "PARTIAL"):
            eaten[lab[i.member_id]].add(i.item_id)
    made = [i.made_at for i in items if i.made_at] or [m.created_at]
    win_lo, win_hi = min(made) - timedelta(hours=12), max(made) + timedelta(days=10)
    people = []
    for x in members:
        row = {"label": x.label, "me": x.user_id == user.id, "role": x.role,
               "intakes": [{"item": it.name, "status": (st.get((x.id, it.id)).status if st.get((x.id, it.id)) else "UNKNOWN"),
                            "when": (st[(x.id, it.id)].eaten_earliest.astimezone(tz).strftime("%m/%d %H:%M")
                                     if st.get((x.id, it.id)) and st[(x.id, it.id)].eaten_earliest else None)} for it in items]}
        owner_user = db.get(User, x.user_id)
        shares = x.health_share_at is not None and owner_user is not None and owner_user.symptom_consent_at is not None
        if not shares:
            row["health"] = {"shared": False, "text": "증상 정보를 공유하지 않았어요(증상이 없다는 뜻이 아니에요)."}
        else:
            logs = list(db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == x.user_id, SymptomLog.occurred_at >= win_lo,
                                                               SymptomLog.occurred_at <= win_hi).order_by(SymptomLog.occurred_at)))
            own_logs = [i.own_meal_log_id for i in intakes if i.member_id == x.id and i.own_meal_log_id]
            keys = [f"meal:{k}" for k in own_logs]
            if x.role == "OWNER":  # 만든 사람: 자기 조리·식사 기록의 섭취 단위 키
                from app.services.m14_history import intake_units
                refs = {(it.source_kind, it.source_ref) for it in items}
                keys += [u.key for u in intake_units(db, owner_user)
                         if (u.kind == "cook" and ("cook", u.cook_ref) in refs) or (u.kind == "meal" and ("meal", u.key.split(":", 1)[1]) in refs)]
            checks = list(db.scalars(sa.select(MealCheck).where(MealCheck.user_id == x.user_id, MealCheck.intake_key.in_(keys)))) if keys else []
            row["health"] = {"shared": True,
                             "symptoms": [{"types": [SYMPTOM_KO.get(s, s) for s in lg.symptoms],
                                           "onset": (lg.onset_latest or lg.occurred_at).astimezone(tz).strftime("%m/%d %H:%M")} for lg in logs],
                             "checks": [{"state": {"OK": "괜찮았어요", "UNCOMFORTABLE": "불편했어요", "DK": "잘 모르겠어요"}[c.state],
                                         "observed": c.observed_at.astimezone(tz).strftime("%m/%d %H:%M")} for c in checks],
                             "text": None if logs else "이 기간 증상 기록이 없어요(증상이 없었다는 뜻은 아니에요)."}
        people.append(row)
    # M5: 앱 없이 웹 링크로 응답한 참여자(본인 응답만, 건강정보는 본인이 보여 주기를 켠 경우만)
    from app.api.routes.m5 import guest_people
    g_people, g_eaten = guest_people(db, m.id, items, tz)
    people += g_people
    eaten.update(g_eaten)
    return {"id": str(m.id), "title": m.title, "my_role": me.role, "my_health_share": me.health_share_at is not None,
            "items": [{"id": str(i.id), "name": i.name, "made": i.made_at.astimezone(tz).strftime("%m/%d %H:%M") if i.made_at else None,
                       "ingredients": [{"name": g["name"], "basis": {"ACTUAL": "실제 사용", "RECORDED": "직접 적음", "PLANNED": "레시피에만 있음",
                                                                       "CONFIRMED": "확인함", "NAME": "이름"}.get(g.get("basis"), g.get("basis")),
                                        "purchase": bool(g.get("unit_id")), "lot": g.get("lot")} for g in i.ingredients]} for i in items],
            "people": people, "common": common_exposure(items, eaten),
            "unconfirmed": [x.label for x in members if not any((x.id, it.id) in st for it in items)],
            "notice": "함께 먹은 기록과 공통 재료를 보여 줄 뿐이에요. 여러 명이 비슷한 증상이어도 원인 음식이나 감염 여부를 정하지 않아요. "
                      "다른 사람의 증상은 그 사람이 직접 공유한 경우에만 보여요."}

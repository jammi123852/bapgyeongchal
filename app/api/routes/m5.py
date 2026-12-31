"""M5 — 개인 시계열 공통 노출 확인 · 증상 사건 관계 · 공동 식사 웹 확인 링크(앱 설치 없이). 진단 아님.

- GET  /exposure/personal                 한 사람의 여러 식사·증상 사건에서 공통 음식·재료·구매분·조리분(불편감 동의 필요)
- GET  /exposure/personal/detail          항목 하나(level·key)의 구매·사용량·조리·섭취·보관·증상·근거·모르는 것
- GET  /symptoms/{id}/episode             이 증상 기록이 앞 기록과 같은 사건인지 물어야 하는지(필요할 때만)
- POST /symptoms/{id}/episode             답 저장(계속·괜찮아졌다가 다시·새 증상·모름 등). 답하지 않아도 된다
- POST /shared-meals/{id}/guest-links     웹 확인 링크 만들기(만든 사람만). 토큰은 응답에 한 번만, 서버에는 sha256 만
- GET  /shared-meals/{id}/guest-links     링크 상태(토큰 없음)
- DELETE /shared-meals/{id}/guest-links/{link_id}  링크 취소
- GET  /guest/meal                        웹 확인 화면(정적 HTML). 토큰은 URL 조각(#)에 있어 서버·로그로 가지 않는다
- GET/POST /guest/api/...                 토큰은 X-Guest-Token / X-Guest-Manage 헤더로만 받는다(경로·쿼리에 넣지 않음)
웹 참여는 설정 GUEST_WEB_ENABLED=true 일 때만 열린다(기본 꺼짐 — 보안 검토 전 실제 서비스에 켜지 않는다).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.feature_flags import require_shared
from app.api.routes.symptoms import _own, _require_consent
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (CookContact, InventoryItem, ItemUse, Leftover, LeftoverEvent, MealCheck, MealFact, Recipe, SharedMeal,
                        SharedMealGuestLink, SharedMealGuestResponse, SharedMealItem, SharedMealMember, SymptomLog, User, UserAction)
from app.services import m5_exposure as X
from app.services.foodborne_kb import load_kb
from app.services.ingredients import normalize
from app.services.m14_history import cook_done, intake_units
from app.services.recovery_limit import client_key, is_blocked, record_failure

router = APIRouter(tags=["m5"])
LINK_TTL = timedelta(hours=48)
SYMPTOM_KO = {"DIARRHEA": "설사", "VOMITING": "구토", "NAUSEA": "메스꺼움", "STOMACH_PAIN": "복통", "FEVER": "열", "BLOODY_STOOL": "혈변"}
GUEST_PAGE = Path(__file__).resolve().parent.parent.parent / "static" / "guest_meal.html"


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def _num(d) -> str:
    return format(d.normalize(), "f") if hasattr(d, "normalize") else str(d)


def _sha(t: str) -> str:
    return hashlib.sha256(t.strip().encode()).hexdigest()


# ───────────────────────── 기록 읽기 (기존 기록을 바꾸지 않음) ─────────────────────────

def collect(db: Session, user: User, days: int) -> tuple[list[X.Intake], list[X.Log], list[X.Check], dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    units = [u for u in intake_units(db, user, since=since - X.LOOKBACK) if u.confirmed]
    facts = list(db.scalars(sa.select(MealFact).where(MealFact.user_id == user.id, MealFact.fact_type == "INGREDIENTS",
                                                      MealFact.superseded_at.is_(None))))
    confirmed_ing: dict[str, list[str]] = {}
    for f in facts:
        confirmed_ing[f"{f.record_kind}:{f.record_ref}"] = list(f.ingredients or [])
    out: list[X.Intake] = []
    for u in units:
        ings = [X.Ing(i.name, i.basis, i.unit_id) for i in u.ingredients]
        ref = f"meal:{u.key.split(':', 1)[1]}" if u.kind == "meal" else f"cook:{u.cook_ref}" if u.cook_ref else None
        have = {normalize(i.name) for i in ings if i.basis in X.STRONG}
        for nm in confirmed_ing.get(ref or "", []):
            if normalize(nm) not in have:
                ings.append(X.Ing(nm, "CONFIRMED"))
                have.add(normalize(nm))
        out.append(X.Intake(u.key, u.name, u.lo, u.hi, u.cook_ref, ings, leftover=u.leftover_id is not None))
    # 음식 이름으로만 짐작: 재료 기록이 없는 식사 이름에 다른 식사의 실제 재료 이름이 들어 있으면 약한 근거로만 표시
    kinds = {normalize(g.name): g.name for it in out for g in it.ingredients if g.basis in X.STRONG and len(normalize(g.name)) >= 2}
    for it in out:
        if not X.has_ingredient_record(it):
            nm = normalize(it.name)
            for k, label in kinds.items():
                if k in nm and not any(normalize(g.name) == k for g in it.ingredients):
                    it.ingredients.append(X.Ing(label, "NAME"))
    logs = [X.Log(str(l.id), l.onset_latest or l.occurred_at, l.episode_relation, str(l.episode_prev_id) if l.episode_prev_id else None, l.ongoing,
                  onset_lo=l.onset_earliest or l.onset_latest or l.occurred_at)
            for l in db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == user.id, SymptomLog.occurred_at >= since - X.LOOKBACK))]
    # EXP-RECOVERY-02: 사용자가 '괜찮아졌어요'를 기록한 뒤, 관계 답 없이 새로 기록한 증상은 '회복 뒤 다시'(별도 사건, 앞 사건 표시).
    # 시간이 지났다는 이유로 회복을 만들지 않고, 회복 기록과 새 기록 사이에 다른 증상 기록이 있으면 그대로 둔다(같은 원인 확정 아님).
    from app.models import SymptomObservation
    rec = sorted((o.observed_at, str(o.symptom_log_id)) for o in db.scalars(sa.select(SymptomObservation).where(
        SymptomObservation.user_id == user.id, SymptomObservation.quick == "RECOVERED")))
    if rec:
        fixed = []
        for lg in sorted(logs, key=lambda x: x.onset):
            prior = [r for r in rec if r[0] <= lg.onset and r[1] != lg.id]
            if lg.relation is None and prior:
                t_rec, id_rec = prior[-1]
                if not [x for x in logs if t_rec < x.onset < lg.onset and x.id != lg.id]:
                    lg = X.Log(lg.id, lg.onset, "RECURRED", id_rec, lg.ongoing, onset_lo=lg.onset_lo)
            fixed.append(lg)
        logs = fixed
    checks = [X.Check(c.intake_key, c.state, c.observed_at)
              for c in db.scalars(sa.select(MealCheck).where(MealCheck.user_id == user.id))]
    meta = {u.key: u for u in units}
    meta["__period_start__"] = since
    return out, logs, checks, meta


def _intersection_view(r: dict, common: list[dict]) -> dict:
    """M6: 전체 교집합을 화면에 보이게. 확인된 독립 사건 기준과 관계 미확인 포함 기준을 따로 둔다."""
    lab = {(c["level"], c["key"]): f"{c['level_label']} · {c['name']}" for c in common}
    conf = [lab[x] for x in r["full_intersection"] if x in lab]
    allx = [lab[x] for x in r["full_intersection_all"] if x in lab]
    ec = r["episode_counts"]
    n_all = ec["confirmed"] + ec["uncertain"]
    return {"confirmed": conf, "all": allx, "confirmed_episodes": ec["confirmed"], "all_episodes": n_all,
            "text": (f"확인된 독립 사건 {ec['confirmed']}건 모두와 시간상 비교 가능한 식사에 공통: {', '.join(conf)}" if conf else
                     f"확인된 독립 사건이 {ec['confirmed']}건이라 '모든 사건 공통'은 계산하지 않았어요." if ec["confirmed"] < 2 else
                     "확인된 독립 사건 모두에 공통인 항목은 없어요."),
            "text_all": (f"관계 미확인 포함 증상 기록 {n_all}건 모두에 공통: {', '.join(allx)} (같은 사건일 수 있음)" if allx else None)}


def _kb_range() -> tuple[float, float]:
    kb = load_kb()
    return min(c.analysis_min_h for c in kb.causes), kb.window_hours


def _contacts(db: Session, user: User) -> list[dict]:
    rows = list(db.scalars(sa.select(CookContact).where(CookContact.user_id == user.id, CookContact.superseded_at.is_(None))))
    from app.api.routes.m3 import TOOL_KO, classify
    out = []
    for c in rows:
        st, text = classify(c, None)
        out.append({"source": c.source_name, "source_unit_id": c.source_unit_id, "tool": TOOL_KO[c.tool], "target": c.target_name,
                    "state": st, "text": text, "kind": "INDIRECT"})
    return out


@router.get("/exposure/personal")
def personal(days: int = Query(default=30, ge=3, le=60), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """혼자 기록한 사람도 쓰는 공통 노출 확인. 증상·식후 상태를 다루므로 불편감 동의가 있어야 한다."""
    _require_consent(user)
    tz = _tz(user)
    intakes, logs, checks, meta = collect(db, user, days)
    min_h, max_h = _kb_range()
    r = X.analyze(intakes, logs, checks, min_h, max_h, period_start=meta["__period_start__"])
    by = {i.key: i for i in intakes}
    names = {i.key: f"{i.name} {X.fmt(i.lo or i.hi, tz) or '먹은 때 모름'}" for i in intakes}
    for e in r["episodes"]:
        e["onset"] = X.fmt(e["onset"], tz)
        e["status_label"] = {"CONFIRMED": "독립 사건으로 확인", "UNCERTAIN": "앞 증상과 같은 사건인지 확인 안 됨"}[e["status"]]
        e["relation_labels"] = [X.RELATION_KO.get(x, "관계 답하지 않음") for x in e["relations"]]
        e["onset_lo"] = X.fmt(e["onset_lo"], tz)
        for k in ("candidates", "time_unknown", "after_onset", "too_close", "order_uncertain"):
            e[k] = [{"key": x, "label": names[x]} for x in e[k] if x in names]
    common = []
    for c in r["common"][:20]:
        c = dict(c)
        c["headline"] = X.headline(c)
        c["intake_labels"] = [names[x] for x in c["intakes"]]
        c["leftover_intakes"] = sum(1 for x in c["intakes"] if by[x].leftover)
        common.append(c)
    contacts = _contacts(db, user)
    return {"days": days, "episodes": r["episodes"], "episode_counts": r["episode_counts"], "check_counts": r["check_counts"],
            "intakes": r["intakes"], "intakes_with_ingredients": r["intakes_with_ingredients"], "related_intakes": len(r["related_intakes"]),
            "common": common, "full_intersection": [list(x) for x in r["full_intersection"]],
            "full_intersection_all": [list(x) for x in r["full_intersection_all"]],
            "intersection_view": _intersection_view(r, common),
            "indirect": contacts,
            "range_basis": f"증상 시작 {min_h:g}시간~{max_h / 24:g}일 전 식사(공식 잠복기 자료의 분석 범위)와 비교해요. 증상 뒤에 먹은 식사는 연결하지 않아요.",
            "limits": [f"먹은 기록 {r['intakes']}건 중 재료가 기록된 식사는 {r['intakes_with_ingredients']}건이에요. 재료가 기록되지 않은 식사는 '안 들어감'으로 보지 않아요.",
                       "식후 상태를 남기지 않은 식사는 '괜찮았음'으로 세지 않아요. '괜찮았어요'는 답한 그 시점의 기록이에요.",
                       "조리도구 접촉은 간접 경로로 따로 보여 주고 먹은 횟수에 넣지 않아요."]
                      + ([f"증상 기록 {r['episode_counts']['records']}건 중 {r['episode_counts']['uncertain']}건은 앞 증상과 같은 사건인지 확인되지 않아 독립 사건 수를 확정하지 않았어요."]
                         if r["episode_counts"]["uncertain"] else []),
            "notice": "기록에서 여러 번 함께 나타난 음식·재료·구매분을 보여 줄 뿐이에요. 횟수는 발병률이나 원인 확률이 아니고, "
                      "특정 재료가 원인이거나 알레르기·불내증이라는 뜻도, 다른 음식이 안전하다는 뜻도 아니에요. 확인을 위해 다시 먹어 보지 마세요."}


@router.get("/exposure/personal/detail")
def personal_detail(level: Literal["DISH", "KIND", "PURCHASE", "BATCH"], key: str = Query(min_length=1, max_length=120),
                    days: int = Query(default=30, ge=3, le=60), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    tz = _tz(user)
    intakes, logs, checks, meta = collect(db, user, days)
    min_h, max_h = _kb_range()
    r = X.analyze(intakes, logs, checks, min_h, max_h, period_start=meta["__period_start__"])
    row = next((x for x in r["all_items"] if x["level"] == level and x["key"] == key), None)
    if row is None:
        raise HTTPException(status_code=404, detail="이 기간 기록에서 찾을 수 없어요.")
    by = {i.key: i for i in intakes}
    ck: dict[str, list[X.Check]] = {}
    for c in checks:
        ck.setdefault(c.intake_key, []).append(c)
    eps = {e["id"]: e for e in r["episodes"]}
    purchase = None
    if level == "PURCHASE":
        try:
            item = db.get(InventoryItem, uuid.UUID(key))
        except ValueError:
            item = None
        if item is not None and item.user_id == user.id:
            uses = list(db.scalars(sa.select(ItemUse).where(ItemUse.inventory_item_id == item.id).order_by(ItemUse.seq)))
            purchase = {"name": item.custom_name,
                        "purchased": item.purchase_date.isoformat() if item.purchase_date else f"{item.created_at.astimezone(tz).strftime('%Y-%m-%d')} 등록(구매일 기록 없음)",
                        "quantity": f"{_num(item.quantity)} {item.quantity_unit or ''}".strip() if item.quantity is not None else "수량 기록 없음",
                        "remaining": (f"{_num(item.quantity_remaining)} {item.quantity_unit or ''}".strip() if item.quantity_remaining is not None else "모름"),
                        "manufacturer": item.manufacturer, "lot": item.lot_no,
                        "uses": [{"at": X.fmt(u.created_at, tz), "amount": ("남은 것 모두" if u.mode == "ALL" else f"{_num(u.amount)} {u.unit or ''}".strip() if u.mode == "AMOUNT" else "양 모름"),
                                  "from_recipe": u.from_recipe} for u in uses]}
    timeline = []
    for k in row["intakes"] + [x for x in (row.get("weak_intakes") or [])]:
        it = by[k]
        u = meta.get(k)
        cook = None
        if it.cook_ref:
            done = cook_done(db, user.id, it.cook_ref)
            cook = {"done": (f"{X.fmt(done[0], tz) or '?'}~{X.fmt(done[1], tz) or '?'}" if done else "요리를 마친 때 기록 없음")}
        storage = None
        if u is not None and u.leftover_id:
            lo = db.get(Leftover, uuid.UUID(u.leftover_id))
            evs = list(db.scalars(sa.select(LeftoverEvent).where(LeftoverEvent.leftover_id == lo.id).order_by(LeftoverEvent.seq))) if lo else []
            storage = [f"{X.fmt(e.at_latest or e.created_at, tz)} {e.event}{' · ' + e.storage if e.storage else ''}" for e in evs]
        g_basis = sorted({g.basis for g in it.ingredients if (level == "KIND" and normalize(g.name) == key) or (level == "PURCHASE" and g.unit_id == key)})
        linked = [e for e in r["episodes"] if k in e["candidates"]]
        timeline.append({"key": k, "name": it.name, "eaten": X.fmt(it.lo, tz) + (f"~{X.fmt(it.hi, tz)}" if it.hi and it.hi != it.lo else "") if it.lo else "먹은 때 모름",
                         "leftover": it.leftover, "cook": cook, "storage": storage,
                         "basis": [X.BASIS_KO.get(b, b) for b in g_basis] or ["기록(음식 자체)"],
                         "checks": [{"state": {"OK": "괜찮았어요", "UNCOMFORTABLE": "불편했어요", "DK": "잘 모르겠어요"}[c.state],
                                     "observed": X.fmt(c.observed_at, tz)} for c in sorted(ck.get(k, []), key=lambda c: c.observed_at)],
                         "episodes": [{"onset": X.fmt(e["onset"], tz), "status": e["status"]} for e in linked]})
    unknown = []
    if row["uncertain_links"]:
        unknown.append(f"레시피 예상·이름 짐작으로만 연결된 식사 {row['uncertain_links']}건은 실제로 들어갔는지 확인되지 않았어요.")
    if row["related"]["unknown"]:
        unknown.append(f"관련 식사 중 {row['related']['unknown']}건은 재료 기록이 없어 들어갔는지 알 수 없어요.")
    if row["checks"]["no_record"]:
        unknown.append(f"식후 상태를 남기지 않은 섭취 {row['checks']['no_record']}건(괜찮았다는 뜻 아님).")
    unknown.append("실제 조리 온도·보관 온도·섭취량은 기록되지 않았어요.")
    return {"item": {k: v for k, v in row.items() if k not in ("intakes",)}, "headline": X.headline(row) if row["exposures"] >= 2 else None,
            "purchase": purchase, "timeline": timeline, "unknown": unknown,
            "evidence": f"{X.LEVEL_KO[level]} 기준 · 강한 근거(실제 사용·사용자 확인·직접 적음)만 노출 횟수로 셌어요.",
            "notice": "기록상 함께 나타난 횟수예요. 원인·발병률·알레르기 판단이 아니에요."}


# ───────────────────────── 증상 사건 관계 ─────────────────────────

class EpisodeIn(BaseModel):
    relation: Literal["CONTINUING", "WORSENED", "IMPROVED", "RECURRED", "NEW", "UNKNOWN"]
    prev_id: uuid.UUID | None = None


def _logs(db: Session, user: User) -> list[X.Log]:
    return [X.Log(str(l.id), l.onset_latest or l.occurred_at, l.episode_relation, str(l.episode_prev_id) if l.episode_prev_id else None, l.ongoing)
            for l in db.scalars(sa.select(SymptomLog).where(SymptomLog.user_id == user.id))]


@router.get("/symptoms/{symptom_id}/episode")
def episode_question(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    tz = _tz(user)
    logs = _logs(db, user)
    me = next(x for x in logs if x.id == str(log.id))
    prev = sorted([x for x in logs if x.id != me.id and me.onset - X.LOOKBACK <= x.onset <= me.onset], key=lambda x: x.onset)
    return {"ask": X.needs_episode_question(me, logs), "answered": log.episode_relation,
            "answered_label": X.RELATION_KO.get(log.episode_relation or "", None),
            "previous": [{"id": x.id, "onset": X.fmt(x.onset, tz)} for x in prev[-3:]],
            "question": "이번 불편함은 이전 증상이 계속되는 건가요?",
            "options": [["CONTINUING", "계속 불편했어요"], ["RECURRED", "괜찮아졌다가 다시 불편해졌어요"], ["NEW", "새로운 증상이에요"], ["UNKNOWN", "잘 모르겠어요"]],
            "more_options": [["WORSENED", "이전보다 심해졌어요"], ["IMPROVED", "나아지는 중이에요"]],
            "note": "답하지 않아도 돼요. 답이 없으면 독립된 증상 횟수를 확정하지 않아요."}


@router.post("/symptoms/{symptom_id}/episode")
def episode_answer(symptom_id: uuid.UUID, body: EpisodeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    if body.prev_id is not None:
        prev = _own(db, user, body.prev_id)
        if prev.id == log.id or (prev.onset_latest or prev.occurred_at) > (log.onset_latest or log.occurred_at):
            raise HTTPException(status_code=422, detail="이전 기록만 고를 수 있어요.")
    log.episode_relation = body.relation
    log.episode_prev_id = body.prev_id
    log.episode_answered_at = datetime.now(UTC)
    db.commit()
    return {"relation": body.relation, "label": X.RELATION_KO[body.relation]}


# ───────────────────────── 공동 식사 웹 확인 링크 ─────────────────────────

def _enabled() -> None:
    if not get_settings().guest_web_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="웹 참여 기능이 꺼져 있어요.")


def _owner(db: Session, meal_id: uuid.UUID, user: User) -> SharedMeal:
    m = db.get(SharedMeal, meal_id)
    mem = db.scalar(sa.select(SharedMealMember).where(SharedMealMember.shared_meal_id == meal_id, SharedMealMember.user_id == user.id)) if m else None
    if m is None or mem is None:
        raise HTTPException(status_code=404, detail="공동 식사를 찾을 수 없어요.")
    if mem.role != "OWNER":
        raise HTTPException(status_code=403, detail="만든 사람만 링크를 만들 수 있어요.")
    return m


@router.post("/shared-meals/{meal_id}/guest-links", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_shared)])
def make_link(meal_id: uuid.UUID, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _enabled()
    m = _owner(db, meal_id, user)
    token = secrets.token_urlsafe(32)  # 256비트. 링크에 이름·음식·증상을 넣지 않는다
    exp = datetime.now(UTC) + LINK_TTL
    ln = SharedMealGuestLink(shared_meal_id=m.id, created_by=user.id, token_hash=_sha(token), expires_at=exp)
    db.add(ln)
    db.commit()
    base = str(request.base_url).rstrip("/")
    return {"id": str(ln.id), "url": f"{base}/guest/meal#t={token}", "expires_at": exp.isoformat(),
            "note": "한 사람만 응답할 수 있고 48시간 뒤 사라져요. 링크는 다시 보여 주지 않아요. 링크에는 이름·음식·증상이 들어 있지 않아요."}


@router.get("/shared-meals/{meal_id}/guest-links", dependencies=[Depends(require_shared)])
def list_links(meal_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    _enabled()
    m = _owner(db, meal_id, user)
    tz = _tz(user)
    now = datetime.now(UTC)
    rows = list(db.scalars(sa.select(SharedMealGuestLink).where(SharedMealGuestLink.shared_meal_id == m.id).order_by(SharedMealGuestLink.created_at)))
    return [{"id": str(l.id), "created": X.fmt(l.created_at, tz),
             "state": "REVOKED" if l.revoked_at else "USED" if l.used_at else "EXPIRED" if l.expires_at < now else "OPEN"} for l in rows]


@router.delete("/shared-meals/{meal_id}/guest-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_link(meal_id: uuid.UUID, link_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    _enabled()
    m = _owner(db, meal_id, user)
    ln = db.get(SharedMealGuestLink, link_id)
    if ln is None or ln.shared_meal_id != m.id:
        raise HTTPException(status_code=404, detail="링크를 찾을 수 없어요.")
    ln.revoked_at = ln.revoked_at or datetime.now(UTC)
    db.commit()
    return Response(status_code=204)


def _guest_link(db: Session, request: Request, token: str | None, lock: bool = False) -> SharedMealGuestLink:
    key = f"guest:{client_key(request)}"
    now = datetime.now(UTC)
    if is_blocked(db, key, now):
        raise HTTPException(status_code=429, detail="잘못된 링크로 여러 번 시도했어요. 잠시 뒤 다시 해 주세요.")
    q = sa.select(SharedMealGuestLink).where(SharedMealGuestLink.token_hash == _sha(token or ""))
    ln = db.scalar(q.with_for_update() if lock else q) if token else None
    if ln is None or ln.revoked_at is not None or ln.expires_at < now:
        record_failure(db, key, now)
        db.commit()
        raise HTTPException(status_code=410 if ln is not None else 404,
                            detail="취소되었거나 만료된 링크예요." if ln is not None else "링크를 찾을 수 없어요.")
    return ln


def _items(db: Session, meal_id: uuid.UUID) -> list[SharedMealItem]:
    return list(db.scalars(sa.select(SharedMealItem).where(SharedMealItem.shared_meal_id == meal_id).order_by(SharedMealItem.name)))


PRIVACY = {"purpose": "함께 먹은 음식 중 실제로 드신 것을 확인해, 초대한 분의 식사 기록 정리에만 써요.",
           "general": "먹은 음식·먹은 시각(선택)·표시 이름을 저장해요. 표시 이름은 실명이 아니어도 돼요.",
           "health": "몸 상태·증상은 따로 동의한 경우에만 저장하고, '초대한 분에게 보여 주기'를 켠 경우에만 보여요. 선택 사항이에요.",
           "retention": "응답 관리 링크로 언제든 고치거나 지울 수 있어요. 공동 식사가 삭제되면 함께 지워져요.",
           "not_shared": "다른 참여자의 응답·건강정보는 이 링크로 볼 수 없어요. 외부 분석 서비스로 보내지 않아요."}


def _nocache(resp: Response) -> None:
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "no-referrer"


@router.get("/guest/meal", response_class=HTMLResponse, include_in_schema=False)
def guest_page() -> HTMLResponse:
    _enabled()
    r = HTMLResponse(GUEST_PAGE.read_text(encoding="utf-8"))
    _nocache(r)
    r.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'"
    return r


@router.get("/guest/api/meal", dependencies=[Depends(require_shared)])
def guest_meal(request: Request, response: Response, x_guest_token: str | None = Header(default=None),
               db: Session = Depends(get_db)) -> dict:
    """초대받은 사람에게 필요한 음식 이름 목록만. 만든 사람 이름·재료 구매 정보·다른 참여자 응답·건강정보는 주지 않는다."""
    _enabled()
    _nocache(response)
    ln = _guest_link(db, request, x_guest_token)
    m = db.get(SharedMeal, ln.shared_meal_id)
    return {"title": m.title, "used": ln.used_at is not None, "expires_at": ln.expires_at.isoformat(),
            "items": [{"id": str(i.id), "name": i.name, "made_date": i.made_at.astimezone(ZoneInfo("Asia/Seoul")).strftime("%m/%d") if i.made_at else None}
                      for i in _items(db, m.id)], "privacy": PRIVACY}


class GuestIntake(BaseModel):
    item_id: uuid.UUID
    status: Literal["EATEN", "PARTIAL", "NOT_EATEN", "DK"]
    eaten_at: datetime | None = None


class GuestIn(BaseModel):
    label: str = Field(default="", max_length=20)
    general_consent: bool
    intakes: list[GuestIntake] = Field(default_factory=list, max_length=20)
    health_consent: bool = False
    health_share: bool = False
    wellbeing: Literal["OK", "UNCOMFORTABLE", "DK", "DECLINE"] | None = None
    symptoms: list[Literal["DIARRHEA", "VOMITING", "NAUSEA", "STOMACH_PAIN", "FEVER", "BLOODY_STOOL"]] | None = Field(default=None, max_length=6)
    onset_at: datetime | None = None


def _apply(r: SharedMealGuestResponse, body: GuestIn, items: dict[str, SharedMealItem], now: datetime) -> None:
    if not body.general_consent:
        raise HTTPException(status_code=422, detail="식사 정보 저장에 동의해야 응답을 저장할 수 있어요.")
    for x in body.intakes:
        if str(x.item_id) not in items:
            raise HTTPException(status_code=404, detail="이 식사의 음식이 아니에요.")
        if x.eaten_at and x.eaten_at > now + timedelta(minutes=5):
            raise HTTPException(status_code=422, detail="앞으로의 시각은 고를 수 없어요.")
    health_given = body.wellbeing is not None or body.symptoms or body.onset_at or body.health_share
    if health_given and not body.health_consent:
        raise HTTPException(status_code=422, detail="몸 상태는 건강정보 저장에 따로 동의한 경우에만 받을 수 있어요.")
    if (body.symptoms or body.onset_at) and body.wellbeing != "UNCOMFORTABLE":
        raise HTTPException(status_code=422, detail="불편했다고 답한 경우에만 증상을 적을 수 있어요.")
    r.label = body.label.strip() or "웹 참여자"
    r.general_consent_at = r.general_consent_at or now
    r.intakes = [{"item_id": str(x.item_id), "status": x.status, "eaten_at": x.eaten_at.isoformat() if x.eaten_at else None} for x in body.intakes]
    if body.health_consent:
        r.health_consent_at = r.health_consent_at or now
        r.wellbeing = body.wellbeing
        r.symptoms = list(body.symptoms) if body.symptoms else None
        r.onset_at = body.onset_at
        r.observed_at = now if body.wellbeing else None
        r.health_share_at = (r.health_share_at or now) if body.health_share else None
    else:
        r.health_consent_at = r.health_share_at = r.wellbeing = r.symptoms = r.onset_at = r.observed_at = None
    r.updated_at = now


@router.post("/guest/api/respond", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_shared)])
def guest_respond(body: GuestIn, request: Request, response: Response, x_guest_token: str | None = Header(default=None),
                  db: Session = Depends(get_db)) -> dict:
    """링크당 한 번. 응답 뒤 링크는 다시 쓸 수 없고, 고치기·지우기는 한 번만 보여 주는 관리 토큰으로만."""
    _enabled()
    _nocache(response)
    ln = _guest_link(db, request, x_guest_token, lock=True)
    if ln.used_at is not None:
        raise HTTPException(status_code=410, detail="이미 응답한 링크예요. 받은 '내 응답 관리' 링크로 고칠 수 있어요.")
    now = datetime.now(UTC)
    items = {str(i.id): i for i in _items(db, ln.shared_meal_id)}
    manage = secrets.token_urlsafe(32)
    r = SharedMealGuestResponse(link_id=ln.id, shared_meal_id=ln.shared_meal_id, manage_hash=_sha(manage), label="", general_consent_at=now,
                                updated_at=now)
    _apply(r, body, items, now)
    db.add(r)
    ln.used_at = now
    db.commit()
    base = str(request.base_url).rstrip("/")
    return {"saved": True, "manage_url": f"{base}/guest/meal#m={manage}",
            "note": "이 '내 응답 관리' 링크로만 응답을 고치거나 지울 수 있어요. 다시 보여 주지 않으니 직접 보관해 주세요."}


def _guest_resp(db: Session, request: Request, manage: str | None) -> SharedMealGuestResponse:
    key = f"guest:{client_key(request)}"
    now = datetime.now(UTC)
    if is_blocked(db, key, now):
        raise HTTPException(status_code=429, detail="잘못된 링크로 여러 번 시도했어요. 잠시 뒤 다시 해 주세요.")
    r = db.scalar(sa.select(SharedMealGuestResponse).where(SharedMealGuestResponse.manage_hash == _sha(manage or ""))) if manage else None
    if r is None:
        record_failure(db, key, now)
        db.commit()
        raise HTTPException(status_code=404, detail="응답을 찾을 수 없어요.")
    return r


def _resp_view(db: Session, r: SharedMealGuestResponse) -> dict:
    m = db.get(SharedMeal, r.shared_meal_id)
    return {"title": m.title, "label": r.label, "intakes": r.intakes,
            "items": [{"id": str(i.id), "name": i.name} for i in _items(db, r.shared_meal_id)],
            "health_consent": r.health_consent_at is not None, "health_share": r.health_share_at is not None,
            "wellbeing": r.wellbeing, "symptoms": r.symptoms, "onset_at": r.onset_at.isoformat() if r.onset_at else None, "privacy": PRIVACY}


@router.get("/guest/api/response")
def guest_get(request: Request, response: Response, x_guest_manage: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    _enabled()
    _nocache(response)
    return _resp_view(db, _guest_resp(db, request, x_guest_manage))


@router.put("/guest/api/response", dependencies=[Depends(require_shared)])
def guest_update(body: GuestIn, request: Request, response: Response, x_guest_manage: str | None = Header(default=None),
                 db: Session = Depends(get_db)) -> dict:
    _enabled()
    _nocache(response)
    r = _guest_resp(db, request, x_guest_manage)
    _apply(r, body, {str(i.id): i for i in _items(db, r.shared_meal_id)}, datetime.now(UTC))
    db.commit()
    return _resp_view(db, r)


@router.post("/guest/api/response/health-withdraw")
def guest_health_withdraw(request: Request, response: Response, x_guest_manage: str | None = Header(default=None),
                          db: Session = Depends(get_db)) -> dict:
    """건강정보 동의 철회: 몸 상태·증상·공유를 지운다(먹은 음식 응답은 남김)."""
    _enabled()
    _nocache(response)
    r = _guest_resp(db, request, x_guest_manage)
    r.health_consent_at = r.health_share_at = r.wellbeing = r.symptoms = r.onset_at = r.observed_at = None
    r.updated_at = datetime.now(UTC)
    db.commit()
    return {"health_consent": False}


@router.delete("/guest/api/response", status_code=status.HTTP_204_NO_CONTENT)
def guest_delete(request: Request, x_guest_manage: str | None = Header(default=None), db: Session = Depends(get_db)) -> Response:
    _enabled()
    r = _guest_resp(db, request, x_guest_manage)
    db.delete(r)
    db.commit()
    resp = Response(status_code=204)
    _nocache(resp)
    return resp


# ───────────────────────── 만든 사람 화면에 넣을 웹 응답 ─────────────────────────

def guest_people(db: Session, meal_id: uuid.UUID, items: list[SharedMealItem], tz: ZoneInfo) -> tuple[list[dict], dict[str, set]]:
    """M2 상세에 붙이는 웹 참여자. 건강정보는 건강정보 동의 + 보여 주기를 켠 경우만. 미응답 음식은 '확인 안 함'."""
    rows = list(db.scalars(sa.select(SharedMealGuestResponse).where(SharedMealGuestResponse.shared_meal_id == meal_id)
                           .order_by(SharedMealGuestResponse.created_at)))
    st_map = {"EATEN": "EATEN", "PARTIAL": "PARTIAL", "NOT_EATEN": "NOT_EATEN", "DK": "UNKNOWN"}
    people, eaten = [], {}
    used = set()
    for n, r in enumerate(rows, 1):
        label = f"{r.label} (웹)"
        while label in used:
            label = f"{r.label} (웹 {n})"
        used.add(label)
        got = {x["item_id"]: x for x in r.intakes}
        eaten[label] = {i.id for i in items if got.get(str(i.id), {}).get("status") in ("EATEN", "PARTIAL")}
        row = {"label": label, "me": False, "role": "GUEST",
               "intakes": [{"item": i.name, "status": st_map.get(got.get(str(i.id), {}).get("status", "DK"), "UNKNOWN"),
                            "when": (datetime.fromisoformat(got[str(i.id)]["eaten_at"]).astimezone(tz).strftime("%m/%d %H:%M")
                                     if str(i.id) in got and got[str(i.id)].get("eaten_at") else None)} for i in items]}
        if r.health_consent_at is None or r.health_share_at is None:
            row["health"] = {"shared": False, "text": "건강정보를 공유하지 않았어요(증상이 없다는 뜻이 아니에요)."}
        else:
            wb = {"OK": "괜찮았어요", "UNCOMFORTABLE": "불편했어요", "DK": "잘 모르겠어요", "DECLINE": "응답하지 않기로 함"}
            row["health"] = {"shared": True,
                             "symptoms": ([{"types": [SYMPTOM_KO.get(s, s) for s in (r.symptoms or [])],
                                            "onset": r.onset_at.astimezone(tz).strftime("%m/%d %H:%M") if r.onset_at else "시작 시각 모름"}]
                                          if r.wellbeing == "UNCOMFORTABLE" and r.symptoms else []),
                             "checks": ([{"state": wb[r.wellbeing], "observed": r.observed_at.astimezone(tz).strftime("%m/%d %H:%M") if r.observed_at else ""}]
                                        if r.wellbeing else []),
                             "text": None if r.wellbeing else "몸 상태를 답하지 않았어요(증상이 없었다는 뜻은 아니에요)."}
        people.append(row)
    return people, eaten

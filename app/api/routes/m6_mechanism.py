"""M6 — 배 아파요 원인별 발생 기전 비교·원인 구분 질문·검사 결과(선택)·반복 증상. 진단·원인 확정 아님.

- GET  /symptoms/{id}/m6            위험 신호 → 원인 × 식사 × 축(T·S·F·C·H·R·X) 상태표 → 다음 질문(필요할 때만) → 원인별 의료 정보(교육용)
- POST /symptoms/{id}/m6/answers    원인 구분 질문 답(YES/NO/DK/SKIP)
- POST /symptoms/{id}/lab           검사로 확인된 원인을 사용자가 직접 적기(선택). 앱은 원인을 추정해 채우지 않는다
- GET  /symptoms/{id}/m6/repeat     반복 배탈·지속 증상·같은 구매분 반복·식품 관리 습관(생활 현황)
불편감 동의가 있어야 하고, 동의 철회 시 답·검사 기록은 증상 기록과 함께 지워진다(CASCADE).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.db.session import get_db
from app.models import CookContact, Leftover, MechanismAnswer, StorageEvent, SymptomLog, User
from app.services import m6_mechanism as MM
from app.services import storage_m6 as S
from app.services.foodborne_kb import load_kb, load_lexicon_v11
from app.services.ingredients import normalize
from app.services.m14_history import intake_units
from app.services.symptom_m1 import _red_flags, onset_interval

router = APIRouter(tags=["m6-mechanism"])


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


def build_case(db: Session, user: User, log: SymptomLog) -> tuple[MM.Case, dict]:
    kb = load_kb()
    lex = load_lexicon_v11()
    prec, o_lo, o_hi = onset_interval(log)
    if o_lo is None:
        o_lo = o_hi = log.occurred_at
    window_lo = o_lo - timedelta(hours=kb.window_hours)
    units = [u for u in intake_units(db, user, since=window_lo - timedelta(days=1)) if u.confirmed]
    # M6.1 섭취마다 기준 시점을 따로 둔다: 조리 후 보관은 그 섭취 시각까지만, 원재료 보관은 그 조리에 쓴 때까지만 본다(미래 정보 누출 방지).
    from app.api.routes.m6_storage import item_status, leftover_status_at, leftover_changes
    from app.models import InventoryItem
    from app.services.m14_history import cook_done
    los = {lo.cook_ref: lo for lo in db.scalars(sa.select(Leftover).where(Leftover.user_id == user.id))}
    from app.api.routes.m3 import classify
    contacts = list(db.scalars(sa.select(CookContact).where(CookContact.user_id == user.id, CookContact.symptom_id == log.id,
                                                            CookContact.superseded_at.is_(None))))
    meals = []
    trace: dict[str, dict] = {}
    for u in units:
        t = u.lo or u.hi
        if t is None or not (window_lo <= t <= o_hi):
            continue
        strong = [i.name for i in u.ingredients if i.basis in ("ACTUAL", "RECORDED")]
        groups = set()
        for nm in strong:
            groups |= set(lex.groups_of(nm))
        basis = "ACTUAL" if strong else "NONE"
        if not strong:
            groups = set(lex.groups_of(u.name))
            basis = "NAME" if groups else "NONE"
        el = (max(0.0, (o_lo - (u.hi or u.lo)).total_seconds() / 3600), max(0.0, (o_hi - (u.lo or u.hi)).total_seconds() / 3600))
        codes: set[str] = set()
        maybe: set[str] = set()
        prompt = False
        eat_lo, eat_hi = (u.lo or u.hi), (u.hi or u.lo)
        lo_obj = los.get(u.cook_ref or "")
        tr = {"intake": [eat_lo.isoformat() if eat_lo else None, eat_hi.isoformat() if eat_hi else None], "post_cook_cutoff": None, "raw": []}
        tr["cook_ref"] = u.cook_ref  # FINAL-2: 종합 결과에서 그 조리분의 남은 음식 관리 안내를 id 로만 연결(이름으로 연결하지 않음)
        if lo_obj is not None and eat_lo is not None:
            r1 = leftover_status_at(db, user, lo_obj, eat_lo)  # 가장 이른 섭취 시각까지 = 확실히 먹기 전
            codes = {f["code"] for f in r1["findings"]}
            if eat_hi and eat_hi != eat_lo:
                maybe = {f["code"] for f in leftover_status_at(db, user, lo_obj, eat_hi)["findings"]} - codes
            segs, _ = S.segments_until(leftover_changes(db, user, lo_obj)[0], eat_lo)
            prompt = len(segs) > 1 and segs[0].location == "ROOM" and (segs[0].dur()[1] or 99) < 2 and segs[1].location in ("FRIDGE", "FREEZER")
            tr["post_cook_cutoff"] = eat_lo.isoformat()
        raw: set[str] | None = None
        direct = False
        if u.cook_ref:
            done = cook_done(db, user.id, u.cook_ref)
            # M6.3: 원재료 사용 시각 ≠ 조리 완료 시각. 사용 시각 상한 = 조리 완료(가장 이른 때)와 섭취 중 이른 쪽.
            #       재료별로 '사용' 기록(USE_PART·COOK 보관 사건, 실제 시각)이 있으면 그 시각을 쓰고, 없으면 상한까지 보되 '사용 시각 미확인'으로 표시
            use_hi = min([t for t in ((done[0] or done[1]) if done else None, eat_lo) if t is not None], default=None)
            for ing in u.ingredients:
                if ing.basis != "ACTUAL" or not ing.unit_id:  # 레시피 예상 재료·적기만 한 재료는 구매분 보관 이력을 연결하지 않음
                    continue
                try:
                    it = db.get(InventoryItem, uuid.UUID(str(ing.unit_id)))
                except ValueError:
                    continue
                if it is None or it.user_id != user.id or use_hi is None:
                    continue
                used = [e for e in db.scalars(sa.select(StorageEvent).where(StorageEvent.inventory_item_id == it.id,
                                                                             StorageEvent.event.in_(("USE_PART", "COOK"))))
                        if (e.at_latest or e.at_earliest) and (e.at_latest or e.at_earliest) <= use_hi]
                if used:
                    ev = max(used, key=lambda e: e.at_latest or e.at_earliest)
                    use_t, use_basis = (ev.at_earliest or ev.at_latest), "기록된 사용 시각"
                else:
                    use_t, use_basis = use_hi, "조리 완료·섭취 이전(실제 사용 시각 미기록 — 그 사이 기록이 섞일 수 있음)"
                rs = item_status(db, user, it, cutoff=use_t)
                rc = {f["code"] for f in rs["findings"]}
                raw = (raw or set()) | rc
                tr["raw"].append({"item": it.custom_name, "item_id": str(it.id), "cutoff": use_t.isoformat(), "use_basis": use_basis, "codes": sorted(rc)})
        elif u.kind == "fridge" and eat_lo is not None:
            # M6.3 조리 없이 직접 먹은 식품: 그 구매분(기록된 재고 id)의 보관 이력을 이 섭취 때까지만. 이름이 같은 다른 구매분은 연결하지 않음
            direct = True
            for ing in u.ingredients:
                if ing.basis != "ACTUAL" or not ing.unit_id:
                    continue
                try:
                    it = db.get(InventoryItem, uuid.UUID(str(ing.unit_id)))
                except ValueError:
                    continue
                if it is None or it.user_id != user.id:
                    continue
                rs = item_status(db, user, it, cutoff=eat_lo)
                dc = {f["code"] for f in rs["findings"]}
                ent = S.match_food(it.custom_name, opened=it.opened_date is not None)
                if ent and ent["state"] in ("COOKED", "COMPOSITE", "RTE"):  # 이미 조리·가공된 식품: 먹기 전 보관 = 조리 후 보관과 같은 조건
                    codes |= dc
                tr["direct"] = {"item": it.custom_name, "item_id": str(it.id), "cutoff": eat_lo.isoformat(), "codes": sorted(dc),
                                "used_as_post_cook": bool(ent and ent["state"] in ("COOKED", "COMPOSITE", "RTE"))}
        ct = None
        for c in contacts:
            if c.target_cook_ref and c.target_cook_ref == u.cook_ref:
                ct = classify(c, True)[0]
        meals.append(MM.Meal(u.key, u.name, el, groups, basis, codes, prompt, leftover=u.leftover_id is not None, contact=ct,
                             storage_maybe=maybe, raw_storage=raw, direct=direct))
        trace[u.key] = tr
    ans = {MM.answer_key(a.question_id, a.target_key): a.answer for a in db.scalars(sa.select(MechanismAnswer).where(
        MechanismAnswer.symptom_id == log.id, MechanismAnswer.superseded_at.is_(None)))}
    case = MM.Case(set(log.symptoms or []), set(log.absent_symptoms or []) - set(log.symptoms or []), log.contact_with_sick, meals, ans)
    return case, {"window_lo": window_lo, "onset_lo": o_lo, "onset_hi": o_hi, "precision": prec, "kb": kb, "trace": trace}


@router.get("/symptoms/{symptom_id}/m6")
def mechanism_view(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    tz = _tz(user)
    case, meta = build_case(db, user, log)
    kb = meta["kb"]
    flags = _red_flags(log, kb)
    neuro = case.answers.get("Q_NEURO")
    if neuro == "YES":
        flags = flags + [MM.mech()["by_id"]["BOTULISM"]["red_flag"]]  # 신경계 위험 신호 → 원인 비교보다 의료기관 안내가 먼저
    res = MM.compare(case, kb)
    q = MM.next_question(case, res, bool(flags), kb)
    M = MM.mech()
    ref = []
    for c in M["causes"]:
        if c["analysis_scope"] != "IN_KB":
            ref.append({"id": c["id"], "name": c["cause_ko"], "reason": c.get("scope_reason"), "red_flag": c.get("red_flag"),
                        "conditions": [x["label"] for x in c["conditions"]]})
    medical = []
    for c in M["causes"]:
        if c.get("medical"):
            # FINAL-1: 적용 조건이 빠진 일부 인용(user_screen=False)은 일반 사용자 화면에 내보내지 않는다(자료는 보존)
            # QA-04: 치료·처방 문장(항생제·장운동 억제제·항독소 등)도 소비자 응답에서 제외(MM.consumer_quote, 자료는 보존)
            shown = [m for m in c["medical"] if MM.consumer_quote(m)]
            if not shown:
                continue
            medical.append({"id": c["id"], "name": c["cause_ko"], "quotes": [{k: v for k, v in {**m, **M["sources"][m["src"]]}.items()
                                                                               if k not in ("text_prev_incomplete", "hidden_reason")} for m in shown],
                            "note": c.get("medical_note") or c.get("complications_note"),
                            "ko_note": "한국어는 원문 범위 그대로 옮긴 번역이에요. 원문이 기준이며 이 앱의 처방·복용 안내가 아니에요."})
    # FINAL-IMPROVEMENT: 근거가 있는 원인만 + 공통 안내(이전: 비교·참고 원인 전체를 넣어 항상 같은 3종)
    from app.services.symptom_overview import meal_results
    cautions = MM.cautions_for(meal_results(case, res, meta["trace"], lambda t: t), list(log.symptoms or []))
    return {"red_flags": flags, "red_flag_first": True, "cause_cautions": cautions,
            "onset": f"{meta['onset_lo'].astimezone(tz).strftime('%m/%d %H:%M')}" + ("" if meta["onset_lo"] == meta["onset_hi"] else f"~{meta['onset_hi'].astimezone(tz).strftime('%m/%d %H:%M')}"),
            "meals": [{"key": m.key, "name": m.name, "trace": meta["trace"].get(m.key)} for m in case.meals], "comparison": res, "question": q,
            "neuro_question": None if neuro or flags else MM.NEURO_Q,
            "confusable_pairs": [list(p["names"]) + [p["meal"]] for p in MM.confusable_pairs(case, res)],
            "unresolved_pairs": MM.unresolved_pairs(case, res),
            "answered": [{"id": k.split("|")[0], "target": (k.split("|") + [None])[1], "answer": v} for k, v in case.answers.items()],
            "terms_ko": M.get("terms_ko"),
            "reference_only": ref, "medical": medical, "lab": {"cause": log.lab_cause, "label": "검사로 확인됨(사용자 기록)" if log.lab_cause else "원인 미확인"},
            "scope_note": f"공식 잠복기 자료의 최대 분석 범위({kb.window_hours / 24:g}일) 안의 식사만 비교해요. 침습성 리스테리아(2~6주)처럼 더 긴 원인은 이 범위로 검토할 수 없어요.",
            "axis_labels": MM.AXIS_KO, "state_labels": MM.STATE_KO,
            "notice": "기록과 공식 자료의 발생 조건을 나란히 비교할 뿐 원인균·원인 음식을 정하지 않아요. 점수나 확률이 아니며 기존 결과의 순서를 바꾸지 않아요. "
                      "약 복용은 의료진과 상의하세요(이 앱은 약을 권하거나 끊으라고 하지 않아요)."}


class AnswerIn(BaseModel):
    question_id: Literal["Q_ROOM_AFTER_COOK", "Q_HANDLED_AFTER_COOK", "Q_LARGE_BATCH", "Q_POULTRY_UNDERCOOKED", "Q_SAME_TOOL", "Q_RAW_SEAFOOD", "Q_GROUND_MEAT",
                         "Q_NEURO"]
    answer: Literal["YES", "NO", "DK", "SKIP"]
    target: str | None = None  # M6.1 식사 key(질문의 target). 식사 질문 답은 그 식사에만 붙는다. Q_NEURO 는 증상 단위(target 없음)


@router.post("/symptoms/{symptom_id}/m6/answers")
def mechanism_answer(symptom_id: uuid.UUID, body: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    target = None if body.question_id == "Q_NEURO" else body.target
    if target is not None:
        case, _ = build_case(db, user, log)
        if target not in {m.key for m in case.meals}:
            raise HTTPException(status_code=422, detail="이 증상 기록의 비교 대상 식사가 아니에요.")
    q = sa.update(MechanismAnswer).where(MechanismAnswer.symptom_id == symptom_id, MechanismAnswer.question_id == body.question_id,
                                         MechanismAnswer.superseded_at.is_(None))
    q = q.where(MechanismAnswer.target_key == target) if target else q.where(MechanismAnswer.target_key.is_(None))
    db.execute(q.values(superseded_at=datetime.now(UTC)))
    db.add(MechanismAnswer(user_id=user.id, symptom_id=symptom_id, question_id=body.question_id, target_key=target, answer=body.answer))
    db.commit()
    return mechanism_view(symptom_id, user, db)


class LabIn(BaseModel):
    cause_id: str | None = None


@router.post("/symptoms/{symptom_id}/lab")
def lab_result(symptom_id: uuid.UUID, body: LabIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    if body.cause_id is not None and body.cause_id not in MM.mech()["by_id"] and body.cause_id != "OTHER":
        raise HTTPException(status_code=422, detail="목록에 있는 원인만 고를 수 있어요.")
    log.lab_cause = body.cause_id
    log.lab_recorded_at = datetime.now(UTC) if body.cause_id else None
    db.commit()
    return {"lab_cause": log.lab_cause, "label": "검사로 확인됨(사용자 기록)" if log.lab_cause else "원인 미확인"}


@router.get("/symptoms/{symptom_id}/m6/repeat")
def repeat_view(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    from app.api.routes.m5 import personal
    from app.api.routes.m6_storage import storage_habits
    pv = personal(60, user, db)
    hb = storage_habits(60, user, db)
    ec = pv["episode_counts"]
    eps = pv["episodes"]
    rec = sum(1 for e in eps if "RECURRED" in e["relations"])
    cont = ec["continuation_records"]
    lines = [f"최근 60일 증상 기록 {ec['records']}건 → 독립 사건 확인 {ec['confirmed']}건 · 관계 미확인 {ec['uncertain']}건 · 이어지는 기록 {cont}건 · 재발로 답한 사건 {rec}건"]
    same_purchase = [c for c in pv["common"] if c["level"] == "PURCHASE" and (c["episodes_confirmed"] + c["episodes_uncertain"]) >= 2]
    same_kind = [c for c in pv["common"] if c["level"] == "KIND" and (c["episodes_confirmed"] + c["episodes_uncertain"]) >= 2]
    M = MM.mech()
    post = M["postinfection"]
    return {"summary": lines, "persistent": cont > 0, "recurrence": rec,
            "same_purchase": [c["headline"] for c in same_purchase], "same_kind": [c["headline"] for c in same_kind],
            "habits": [h for h in hb["habits"] if h["count"] >= 2],
            "lab": log.lab_cause,
            "postinfection": {"source": M["sources"][post["src"]], "quotes": post["quotes"], "use_limit": post["use_limit"],
                              "applies": bool(log.lab_cause), "text": ("검사로 원인이 확인된 기록이 있어요. 아래 연구는 급성 위장관염 이후 성인 집단의 결과로, 개인 위험을 계산한 것이 아니에요."
                                                                      if log.lab_cause else "원인이 확인되지 않은 식후 불편감에는 이 연구 결과를 적용하지 않아요.")},
            "consult": "배탈이 반복되거나 오래가면 의료기관에서 상담해 주세요. 알레르기·유당불내증 등 음식 밖 원인일 수도 있어요.",
            "notice": "반복 기록과 생활 습관을 정리할 뿐, 반복 배탈로 합병증 위험이 쌓인다고 계산하지 않아요."}

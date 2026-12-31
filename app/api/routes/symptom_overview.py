"""FINAL-2 배 아파요 종합 결과.

GET  /symptoms/{id}/overview          음식별 종합 결과 + 기본 질문(최대 1개, 선택)
GET  /symptoms/{id}/overview?more=1   상세 질문(사용자가 '더 자세히'를 고른 경우에만, 1개씩)

기존 M6.3 비교·질문 답 저장(POST /symptoms/{id}/m6/answers)·C8·M5 를 그대로 쓰고 결과만 음식 단위로 묶는다.
위험 신호가 있으면 질문을 내지 않고 의료기관 안내를 먼저 둔다. 확률·점수·진단을 만들지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.m6_mechanism import _tz, build_case
from app.api.routes.symptoms import _own, _require_consent
from app.db.session import get_db
from app.models import Leftover, User
from app.services import m6_mechanism as MM
from app.services import symptom_overview as O
from app.services.food_knowledge import care_plan
from app.services.symptom_check import SEEK_CARE as SEEK_CARE_TEXT
from app.services.symptom_m1 import _red_flags

router = APIRouter(tags=["symptom-overview"])

NOTICE = "진단이 아니에요. 먼저 볼 음식 순서는 원인 가능성 순위가 아니에요."
# FINAL-3: 결과 맨 위에 한 번만 보여 주는 공통 한계(카드마다 반복하지 않음)
LIMIT_TEXT = "기록한 식사만 비교했어요. 원인을 확정할 수 없고, 음식이 아닌 원인일 수도 있어요."


def _care_actions(db: Session, user: User, results: list[dict], log) -> list[dict]:
    """지금 할 일: 기존 일반 행동 안내 + 아직 남아 있는 그 조리분·그 구매분에 대한 기존 보관 정책 안내(재섭취 권고 차단 포함)."""
    from app.api.routes.m6_storage import storage_item, storage_leftover

    out = []
    seen = set()
    for r in results:
        tr = r.get("trace") or {}
        ref = tr.get("cook_ref")
        if ref:
            lo = db.scalar(sa.select(Leftover).where(Leftover.user_id == user.id, Leftover.cook_ref == ref, Leftover.status == "STORED"))
            if lo is not None and lo.id not in seen:
                seen.add(lo.id)
                d = storage_leftover(lo.id, user, db)
                if d.get("actions"):
                    out.append({"target": f"남은 {lo.name}", "text": d["actions"][0]["text"], "source": "보관 정책(남은 음식)"})
        dr = tr.get("direct")
        if dr and dr.get("item_id") and dr["item_id"] not in seen:
            seen.add(dr["item_id"])
            from app.core.enums import InventoryStatus
            from app.models import InventoryItem
            it = db.get(InventoryItem, uuid.UUID(dr["item_id"]))
            if it is None or it.user_id != user.id or it.deleted_at is not None or it.status != InventoryStatus.ACTIVE:
                continue  # 이미 다 먹었거나 버린 식품에는 지금 할 일을 붙이지 않음
            try:
                d = storage_item(uuid.UUID(dr["item_id"]), user, db)
            except Exception:  # noqa: BLE001 — 이미 다 먹어 재고가 없으면 안내 없음
                d = {}
            if d.get("actions"):
                out.append({"target": dr["item"], "text": d["actions"][0]["text"], "source": "보관 정책(냉장고 식품)"})
    return out


def _unverified_flags(kb, log, flags: list[str]) -> list[str]:
    """QA-03: 기록 항목으로 판단할 수 없는 공식 위험 신호(CDC 'When to see a doctor' 저장본, foodborne_causes.json).
    기록하지 않았다고 '없음'으로 보지 않는다 → 해당하면 원인 분석 결과를 기다리지 말고 진료하라고 항상 보여 준다(위험 신호 판단은 원인 비교와 독립)."""
    items = {i["code"]: i["text_ko"] for i in kb.red_flags.get("items", [])}
    out = [items[c] for c in ("HIGH_FEVER", "CANNOT_KEEP_LIQUIDS", "DEHYDRATION") if c in items and items[c] not in flags]
    return out


@router.get("/symptoms/{symptom_id}/overview")
def overview(symptom_id: uuid.UUID, more: bool = Query(default=False), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    tz = _tz(user)
    case, meta = build_case(db, user, log)
    kb = meta["kb"]
    flags = _red_flags(log, kb)
    if case.answers.get("Q_NEURO") == "YES":
        flags = flags + [MM.mech()["by_id"]["BOTULISM"]["red_flag"]]
    res = MM.compare(case, kb)

    def fmt(iso: str) -> str:
        t = datetime.fromisoformat(iso).astimezone(tz)
        return f"{t.month}월 {t.day}일 {t.hour:02d}:{t.minute:02d}"

    results = O.meal_results(case, res, meta["trace"], fmt)
    # FINAL-3: 그 섭취에 실제로 쓴 구매분이 공식 회수 공고와 일치하면 표시(병원체 근거가 아님 — 원인이라는 뜻도 아님)
    try:
        from app.api.routes.m4 import symptom_recalls
        rc = [m for m in symptom_recalls(symptom_id, user, db)["matches"] if m["level"] in ("A", "B")]
    except Exception:  # noqa: BLE001 — 회수 대조는 추가 정보
        rc = []
    for r in results:
        tr = r.get("trace") or {}
        ids = {x.get("item_id") for x in tr.get("raw", [])} | ({tr["direct"]["item_id"]} if tr.get("direct") else set())
        r["recall"] = [{"product": m["notice"]["product_name"], "reason": m["notice"]["reason"], "mock": m["notice"]["mock"],
                        "scope_checked": m["level"] == "A"} for m in rc if m["item_id"] in ids]
    summ = O.summary(results, flags)
    focus = [r for r in results if r["key"] in summ["focus_keys"]]
    # QA-03: 기본 결과 화면의 추가 질문 0개. 질문은 사용자가 '추가 정보로 더 자세히 확인하기'를 고를 때만(more=true),
    # 우선 확인할 음식마다 기존 1단계 탐욕 질문 정책(_best_question = next_question 재계산)으로 고른 질문 하나씩 목록으로 준다.
    # 위험 신호가 있으면 질문 없이 진료 안내가 먼저(질문 완료를 기다리지 않음).
    question = None
    questions: list[dict] = []
    if more and not flags:
        seen = set()
        for m in focus:
            qq = O._best_question(case, res, kb, [m])
            if qq and (qq["id"], qq.get("target")) not in seen:
                seen.add((qq["id"], qq.get("target")))
                questions.append(qq)
        question = questions[0] if questions else None
    more_available = bool(not flags and focus and (questions or O._best_question(case, res, kb, focus)))
    day = max(1, (datetime.now(tz).date() - log.occurred_at.astimezone(tz).date()).days + 1)
    sev = log.severity if (log.severity_scale or 3) == 3 else (1 if log.severity <= 2 else 2 if log.severity == 3 else 3)
    actions = [] if flags else _care_actions(db, user, results, log)
    repeat = None
    try:
        from app.api.routes.m6_mechanism import repeat_view
        rv = repeat_view(symptom_id, user, db)
        from app.api.routes.m5 import personal
        pv = personal(30, user, db)
        same_lot = list(dict.fromkeys(O.josa(c["headline"]) for c in pv["common"] if c["level"] == "PURCHASE" and len(c.get("intakes") or []) >= 2))[:3]
        # QA-03: 같은 구매분을 여러 번 먹은 기록의 식후 상태 비교(보조 정보). 원인 후보 계산에는 쓰지 않는다(이상 없음 기록으로 후보를 빼지 않음).
        lots = []
        for c in pv["common"]:
            if c["level"] != "PURCHASE":
                continue
            ck = c.get("checks") or {}
            lots.append({"name": c["name"], "exposures": c["exposures"], "dishes": c.get("dish_names", []),
                         "ok": ck.get("ok", 0), "uncomfortable": ck.get("uncomfortable", 0) + ck.get("mixed", 0), "unknown": ck.get("dk", 0) + ck.get("no_record", 0),
                         "symptom_events": c.get("episodes_confirmed", 0) + c.get("episodes_uncertain", 0)})
        repeat = {"same_purchase_dishes": same_lot, "summary": rv["summary"], "persistent": rv["persistent"], "recurrence": rv["recurrence"],
                  "purchase_compare": lots[:5],
                  "purchase_note": ("같은 구매분을 먹은 기록의 식후 상태예요(이상 없음·불편·확인 안 함). 이상 없었다는 기록은 확인한 때까지의 기록이라 "
                                    "잠복기가 긴 원인은 그 뒤에 나타날 수 있고, 양·조리·보관이 달랐을 수 있어 원인 후보에서 빼지 않아요.") if lots else None,
                  "note": "같이 먹은 재료라는 기록일 뿐, 원인이라는 뜻은 아니에요."}
    except Exception:  # noqa: BLE001 — 반복 정리는 추가 정보. 실패해도 종합 결과는 그대로
        repeat = None
    answered = [{"question_id": k.split("|")[0], "target": (k.split("|") + [None])[1], "answer": v} for k, v in case.answers.items()]
    return {
        "symptom_id": str(log.id), "demo": user.demo_seeded_at is not None,
        "onset": fmt(meta["onset_lo"].isoformat()),
        "red_flags": flags, "red_flag_first": bool(flags), "seek_care": SEEK_CARE_TEXT,
        "unverified_red_flags": _unverified_flags(kb, log, flags),
        "summary": summ, "meals": results, "question": question, "questions": questions, "more_questions_available": more_available,
        "default_questions": 0,
        "answered": answered, "actions": actions, "care": care_plan(day, sev), "repeat": repeat,
        "no_meals_hint": "비교할 식사 기록이 없어요. 기억나는 식사를 추가하면 다시 비교해요." if not results else None,
        "notice": NOTICE, "limit_text": LIMIT_TEXT,
    }

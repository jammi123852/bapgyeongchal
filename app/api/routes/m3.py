"""M3 — 조리도구를 통한 가능한 접촉 경로 확인. (오염·감염 판정 아님, 확률 없음)

- GET  /symptoms/{id}/contacts   물어볼 만한 짝(날 육류·가금류·해산물·달걀 ↔ 날로 먹는 채소·과일, 증상 전 기간의 실제 조리 기록에서) ·
                                 내가 답한 접촉 · 경로(확인된 연결 / 확인이 필요한 가능 경로 / 연결 아님) · 공식 예방 권고
- POST /symptoms/{id}/contacts   답 저장(같은 짝·도구를 다시 답하면 이전 답은 superseded 로 보존)
경로: 날재료(구매분) → 도구 → 다른 재료 → 그 재료가 들어간 음식 → 실제 섭취 기록.
'확인된 연결' = 같은 도구 사용·날재료 먼저·사이에 안 씻음이 모두 사용자 답으로 확인되고, 그 음식을 먹은 기록이 있는 경우.
그래도 실제로 오염됐다는 뜻은 아니다. 씻었다는 답 = '세척했다고 답함'(살균 확인 아님).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.db.session import get_db
from app.models import CookContact, User
from app.services.foodborne_kb import load_kb, load_lexicon_v11
from app.services.ingredients import normalize
from app.services.m14_history import intake_units

router = APIRouter(tags=["m3"])
RISK = {"POULTRY": "가금류", "MEAT": "육류", "SEAFOOD": "해산물", "EGG": "달걀"}
TOOL_KO = {"KNIFE": "칼", "BOARD": "도마", "TONGS": "집게", "COOK_CONTAINER": "조리 용기", "STORE_CONTAINER": "보관 용기", "HAND": "손", "OTHER": "기타 조리 과정"}
RULES = Path(__file__).resolve().parents[2] / "data" / "hygiene_rules_v1.json"


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads(RULES.read_text(encoding="utf-8"))


def _sources() -> list[dict]:
    r = rules()
    return [{"topic": x["topic"], **{k: r["sources"][q["src"]][k] for k in ("org", "title", "date", "url")}, "quote": q["text"]}
            for x in r["rules"] for q in x["quotes"]]


def _window(db: Session, user: User, symptom_id: uuid.UUID):
    log = _own(db, user, symptom_id)
    onset = log.onset_latest or log.occurred_at
    return log, onset - timedelta(hours=load_kb().window_hours), onset


def _ingredients(db: Session, user: User, lo: datetime, hi: datetime):
    """증상 전 기간의 조리 기록 재료(실제 사용·직접 적음만) + 그 조리분을 먹었는지."""
    lex = load_lexicon_v11()
    risk, fresh = {}, {}
    eaten_refs: set[str] = set()
    cooks: dict[str, str] = {}
    for u in intake_units(db, user, since=lo - timedelta(days=1)):
        at = u.lo or u.hi
        if u.kind != "cook" or at is None or not (lo - timedelta(hours=12) <= at <= hi):
            continue
        cooks[u.cook_ref] = u.name
        if u.confirmed:
            eaten_refs.add(u.cook_ref)
        for i in u.ingredients:
            if i.basis not in ("ACTUAL", "RECORDED"):
                continue
            g = set(lex.groups_of(i.name))
            key = (normalize(i.name), u.cook_ref)
            if g & set(RISK):
                risk[key] = {"name": i.name, "unit_id": i.unit_id, "cook_ref": u.cook_ref, "dish": u.name,
                             "group": RISK[next(iter(g & set(RISK)))]}
            elif "VEGETABLE_FRUIT" in g:
                fresh[key] = {"name": i.name, "cook_ref": u.cook_ref, "dish": u.name}
    return list(risk.values()), list(fresh.values()), eaten_refs, cooks


class ContactIn(BaseModel):
    source_name: str = Field(min_length=1, max_length=40)
    source_unit_id: str | None = Field(default=None, max_length=64)
    source_cook_ref: str | None = Field(default=None, max_length=64)
    target_name: str = Field(min_length=1, max_length=40)
    target_cook_ref: str | None = Field(default=None, max_length=64)
    tool: Literal["KNIFE", "BOARD", "TONGS", "COOK_CONTAINER", "STORE_CONTAINER", "HAND", "OTHER"] = "BOARD"
    contact: Literal["CONFIRMED", "SEPARATE", "DK"]
    washed: Literal["WASHED", "NOT_WASHED", "DK"] | None = None
    use_order: Literal["SOURCE_FIRST", "TARGET_FIRST", "DK"] | None = None


@router.post("/symptoms/{symptom_id}/contacts", status_code=status.HTTP_201_CREATED)
def answer(symptom_id: uuid.UUID, body: ContactIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    _own(db, user, symptom_id)
    if body.contact != "CONFIRMED" and (body.washed or body.use_order):
        raise HTTPException(status_code=422, detail="같은 도구를 썼다고 답한 경우에만 세척·순서를 물어요.")
    prev = sa.update(CookContact).where(CookContact.user_id == user.id, CookContact.symptom_id == symptom_id,
                                        CookContact.source_name == body.source_name, CookContact.target_name == body.target_name,
                                        CookContact.tool == body.tool, CookContact.superseded_at.is_(None))
    db.execute(prev.values(superseded_at=datetime.now(UTC)))
    c = CookContact(user_id=user.id, symptom_id=symptom_id, **body.model_dump())
    db.add(c)
    db.commit()
    return {"id": str(c.id)}


def classify(c: CookContact, eaten: bool | None) -> tuple[str, str]:
    """(경로 상태, 설명). CONFIRMED_PATH / POSSIBLE / WASHED / NOT_A_PATH."""
    tool = TOOL_KO[c.tool]
    if c.contact == "SEPARATE":
        return "NOT_A_PATH", f"{tool}을(를) 따로 썼다고 답했어요."
    if c.contact == "DK":
        return "POSSIBLE", f"같은 {tool}을(를) 썼는지 기억나지 않는다고 답했어요 — 접촉 여부 모름."
    if c.use_order == "TARGET_FIRST":
        return "NOT_A_PATH", f"{c.target_name}을(를) 먼저 손질하고 {c.source_name}을(를) 나중에 손질했다고 답했어요(이 순서로는 {c.source_name}→{c.target_name} 경로가 아님)."
    if c.washed == "WASHED":
        return "WASHED", f"같은 {tool}을(를) 썼고 사이에 씻었다고 답했어요. 씻었다는 답만으로 충분히 살균됐다고 볼 수는 없어요."
    unknown = [x for x, v in (("사용 순서", c.use_order in (None, "DK")), ("세척 여부", c.washed in (None, "DK")),
                               ("그 음식을 먹었는지", eaten is not True)) if v]
    if unknown:
        return "POSSIBLE", f"같은 {tool}을(를) 썼다고 답했어요. 확인 안 된 것: {', '.join(unknown)}."
    return "CONFIRMED_PATH", (f"{c.source_name}을(를) 손질한 {tool}을(를) 씻지 않고 {c.target_name}에 썼다고 답했고, 그 음식을 먹은 기록이 있어요. "
                              "기록상 연결이 확인된 경로일 뿐 실제로 오염됐는지는 알 수 없어요.")


@router.get("/symptoms/{symptom_id}/contacts")
def contacts(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log, lo, hi = _window(db, user, symptom_id)
    risk, fresh, eaten_refs, cooks = _ingredients(db, user, lo, hi)
    rows = list(db.scalars(sa.select(CookContact).where(CookContact.user_id == user.id, CookContact.symptom_id == symptom_id,
                                                        CookContact.superseded_at.is_(None)).order_by(CookContact.created_at)))
    answered = {(c.source_name, c.target_name, c.tool) for c in rows}
    pairs, seen = [], set()
    prio = {"가금류": 0, "육류": 1, "해산물": 2, "달걀": 3}
    for r in sorted(risk, key=lambda x: prio.get(x["group"], 9)):
        for f in sorted(fresh, key=lambda x: x["cook_ref"] not in eaten_refs):
            if (r["name"], f["name"]) in seen:
                continue
            # 같은 요리 안에서 함께 익히는 재료끼리는 묻지 않는다(도구를 통한 옮김이 아니라 같은 냄비)
            if f["cook_ref"] == r["cook_ref"] or (r["name"], f["name"], "BOARD") in answered:
                continue
            seen.add((r["name"], f["name"]))
            pairs.append({"source": r, "target": f, "tool": "BOARD", "target_eaten": f["cook_ref"] in eaten_refs,
                          "question": f"{r['name']}({r['group']})과 {f['name']}을(를) 손질할 때 같은 도마를 사용했나요?",
                          "options": [["CONFIRMED", "사용했어요"], ["SEPARATE", "따로 사용했어요"], ["DK", "기억나지 않아요"]]})
    paths = []
    for c in rows:
        eaten = (c.target_cook_ref in eaten_refs) if c.target_cook_ref else None
        st, text = classify(c, eaten)
        dish = cooks.get(c.target_cook_ref or "", None)
        chain = [c.source_name + (" (같은 구매분)" if c.source_unit_id else ""), TOOL_KO[c.tool], c.target_name]
        if dish:
            chain.append(dish)
            chain.append("먹은 기록 있음" if eaten else "먹었는지 확인 안 됨")
        paths.append({"id": str(c.id), "state": st, "state_label": {"CONFIRMED_PATH": "기록으로 확인된 연결", "POSSIBLE": "확인이 필요한 가능 경로",
                                                                    "WASHED": "세척했다고 답함", "NOT_A_PATH": "연결 아님"}[st],
                      "chain": chain, "text": text,
                      "answers": {"contact": c.contact, "washed": c.washed, "order": c.use_order}})
    # 먹은 기록이 있는 음식 쪽 짝 → 가금류·육류·해산물 → 달걀 순서(물을 순서일 뿐 가능성 순위 아님)
    pairs.sort(key=lambda x: (not x["target_eaten"], prio.get(x["source"]["group"], 9)))
    return {"pairs": pairs[:6], "paths": paths, "sources": _sources(),
            "red_flag_first": True,
            "notice": "조리도구를 함께 썼다는 기록을 정리할 뿐이에요. 실제 오염·감염 여부나 가능성 점수를 계산하지 않고, 원인 음식 순서에도 넣지 않아요. "
                      "답하지 않아도 결과를 볼 수 있어요."}

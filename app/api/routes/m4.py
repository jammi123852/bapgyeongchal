"""M4 — 회수 정보 대조(냉장고·과거 구매·조리·섭취)와 통합 식사·증상 기록 요약.

- GET  /recalls/status           공식 정보 마지막 조회 상태·성공 시각(실패를 '회수 없음'으로 보이지 않게)
- POST /recalls/refresh          공식 정보 다시 가져오기(10분에 한 번까지)
- GET  /recalls/matches          내 재고·과거 구매분과 일치 수준(A~D) + 그 구매분이 쓰인 요리 + 실제로 먹었는지
- POST /recalls/demo             시연 계정에만 모의 공고 넣기(실제 공고와 구분 표시)
- GET  /symptoms/{id}/recalls    증상 전 기간에 쓰거나 먹은 구매분만
- GET  /symptoms/{id}/summary    통합 요약(기본·상세 항목, 공유할 항목 선택은 sections 로)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.symptoms import _own, _require_consent
from app.core.enums import UserActionType
from app.db.session import get_db
from app.models import InventoryItem, MealFact, RecallFetch, RecallNotice, Recipe, User, UserAction
from app.services import recall as R
from app.services.foodborne_kb import load_kb

router = APIRouter(tags=["m4"])


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone or "Asia/Seoul")


@router.get("/recalls/status")
def recall_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return R.status(db)


@router.post("/recalls/refresh")
def recall_refresh(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    last = db.scalar(sa.select(RecallFetch).where(RecallFetch.source == "I0490").order_by(RecallFetch.at.desc()))
    if last is None or last.at < datetime.now(UTC) - timedelta(minutes=10):
        R.refresh(db)
        db.commit()
    return R.status(db)


def _history(db: Session, user: User, item: InventoryItem, tz: ZoneInfo) -> dict:
    """그 구매분: 산 기록 → 쓰인 요리 → 실제로 먹었는지(확인된 것만 '먹음')."""
    acts = list(db.execute(sa.select(UserAction, Recipe).outerjoin(Recipe, Recipe.id == UserAction.recipe_id)
                           .where(UserAction.inventory_item_id == item.id, UserAction.undone_at.is_(None)).order_by(UserAction.seq)).all())
    cooks, ate_direct = [], []
    for a, r in acts:
        if a.action_type not in (UserActionType.CONSUMED, UserActionType.PARTIALLY_CONSUMED):
            continue
        if a.recipe_id is None:
            ate_direct.append(a.created_at.astimezone(tz).strftime("%m/%d %H:%M"))
            continue
        first = db.scalar(sa.select(UserAction.id).where(UserAction.user_id == user.id, UserAction.recipe_id == a.recipe_id,
                                                         UserAction.created_at == a.created_at).order_by(UserAction.seq).limit(1))
        facts = list(db.scalars(sa.select(MealFact).where(MealFact.user_id == user.id, MealFact.record_kind == "cook",
                                                          MealFact.record_ref == str(first), MealFact.fact_type == "INTAKE",
                                                          MealFact.superseded_at.is_(None))))
        st = {f.status for f in facts}
        eaten = "먹음(확인)" if st & {"EATEN", "PARTIAL"} else "먹지 않음(확인)" if "NOT_EATEN" in st else "먹었는지 확인 안 됨"
        cooks.append({"recipe": r.name if r else "요리", "at": a.created_at.astimezone(tz).strftime("%m/%d %H:%M"), "eaten": eaten})
    return {"purchased": (item.purchase_date.isoformat() if item.purchase_date else item.created_at.astimezone(tz).strftime("%Y-%m-%d")) + " 등록",
            "in_fridge": item.status.value == "ACTIVE", "cooks": cooks, "ate_directly": ate_direct}


def _matches(db: Session, user: User, items: list[InventoryItem]) -> list[dict]:
    notices = R.visible_notices(db, user)
    tz = _tz(user)
    out = []
    for it in items:
        for m in R.match_item(it, notices):
            out.append({"item_id": str(it.id), "item": it.custom_name, "level": m.level, "level_label": R.LEVEL_KO[m.level],
                        "matched": m.matched, "to_check": m.to_check, "notice": R.notice_dict(m.notice), "history": _history(db, user, it, tz)})
    return sorted(out, key=lambda x: x["level"])


def _payload(db: Session, user: User, items: list[InventoryItem]) -> dict:
    lacking = [it.custom_name for it in items if not it.barcode and not it.manufacturer]
    st = R.status(db)
    return {"status": st, "matches": _matches(db, user, items),
            "lacking_info": {"level": "D", "label": R.LEVEL_KO["D"], "count": len(lacking), "items": lacking[:20],
                             "text": "바코드·제조사를 적지 않은 재료는 이름으로만 비교해요. 포장에서 확인해 적으면 더 정확히 비교할 수 있어요."},
            "notice": "회수 공고와 일치하거나 비슷하다는 표시일 뿐, 먹은 음식이 증상의 원인이라는 뜻이 아니에요. "
                      "일치하는 공고가 없어도 안전하다는 뜻이 아니에요. 공식 공고 원문을 꼭 확인해 주세요."}


@router.get("/recalls/matches")
def recall_matches(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    items = list(db.scalars(sa.select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.deleted_at.is_(None))))
    return _payload(db, user, items)


@router.get("/recalls/recent")
def recall_recent(limit: int = Query(default=20, ge=1, le=50), user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """FINAL-2: 최근 회수·판매중지 공고 목록(냉장고와 대조하지 않은 그대로). 실제 공고는 모두에게, 데모 전용 가상 공고는 데모 계정에만."""
    from app.services.recall import notice_dict, visible_notices
    ns = sorted(visible_notices(db, user), key=lambda n: (n.registered or "", n.fetched_at), reverse=True)[:limit]
    return {"notices": [{**notice_dict(n), "registered": n.registered} for n in ns]}


CLOCK_SLACK = timedelta(minutes=2)


@router.get("/symptoms/{symptom_id}/recalls")
def symptom_recalls(symptom_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    onset = log.onset_latest or log.occurred_at
    lo = onset - timedelta(hours=load_kb().window_hours)
    # M6.1 간헐 실패 수정: 행동 시각(created_at)은 DB 시계, 증상 시각은 앱·서버 시계라 순간 어긋나면(WSL 시계 역행 등) 방금 쓴 재료가 빠진다.
    # 회수 대조(구매분 식별용 목록)에 한해 두 시계 차이 허용폭을 둔다. 원인 비교(M6 기전)의 섭취 기준 시점에는 쓰지 않는다.
    # M6.3: 허용폭 안(증상 시각 뒤 2분 이내)의 기록은 '앞뒤 순서 불확실'로 따로 표시한다(증상 전에 썼다고 확정하지 않음).
    rows = db.execute(sa.select(UserAction.inventory_item_id, UserAction.created_at).where(
        UserAction.user_id == user.id, UserAction.undone_at.is_(None), UserAction.created_at >= lo, UserAction.created_at <= onset + CLOCK_SLACK)).all()
    ids = {r[0] for r in rows}
    sure = {r[0] for r in rows if r[1] <= onset}
    items = list(db.scalars(sa.select(InventoryItem).where(InventoryItem.id.in_(ids)))) if ids else []
    out = _payload(db, user, items)
    sure_s = {str(x) for x in sure}
    for m in out["matches"]:
        m["order_uncertain"] = m["item_id"] not in sure_s
        if m["order_uncertain"]:
            m["order_note"] = "증상 기록 시각과 거의 같은 때 쓴 기록이라 증상 전인지 확정하지 못했어요(시계 차이 가능)."
    return out


MOCK = [
    {"seq": "MOCK-1", "product_name": "시연용 무항생제 계란 10구", "maker": "시연농장", "barcode": "8800000000017",
     "mnf_date": None, "expiry": "2026-12-05", "reason": "[모의] 살모넬라 기준 초과(시연용 가상 사유)", "food_type": "알가공품"},
    {"seq": "MOCK-2", "product_name": "시연용 슬라이스 햄", "maker": "시연식품", "barcode": "8800000000024",
     "mnf_date": "2026-11-01", "expiry": "2026-12-31", "reason": "[모의] 이물 혼입(시연용 가상 사유)", "food_type": "식육가공품"},
]


@router.post("/recalls/demo")
def recall_demo(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """시연 계정 전용. 모의 공고는 '시연용 모의 공고(실제 회수 공고 아님)'로 표시되고 일반 계정에는 보이지 않는다."""
    if user.demo_seeded_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="시연 계정에서만 쓸 수 있어요.")
    now = datetime.now(UTC)
    for m in MOCK:
        if db.scalar(sa.select(RecallNotice).where(RecallNotice.source == "MOCK", RecallNotice.seq == m["seq"])) is None:
            db.add(RecallNotice(source="MOCK", fetched_at=now, registered=now.date().isoformat(), **m))
    db.commit()
    return {"mock_notices": len(MOCK)}


# ───────────────────────── 통합 식사·증상 기록 요약 ─────────────────────────
SYMPTOM_KO = {"DIARRHEA": "설사", "VOMITING": "구토", "NAUSEA": "메스꺼움", "STOMACH_PAIN": "복통", "FEVER": "열", "BLOODY_STOOL": "혈변"}


@router.get("/symptoms/{symptom_id}/summary")
def summary(symptom_id: uuid.UUID, sections: str | None = Query(default=None, description="쉼표로 고른 항목 key. 없으면 기본 요약"),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """본인이 고른 항목만 담은 요약 글. 진단서·원인 판정서가 아니다. 다른 사람 정보는 그 사람이 공유한 범위만."""
    from app.api.routes.m2 import detail as shared_detail
    from app.api.routes.m3 import contacts as contact_view
    from app.api.routes.m14 import symptom_detail
    from app.models import SharedMeal, SharedMealItem, SharedMealMember

    _require_consent(user)
    log = _own(db, user, symptom_id)
    tz = _tz(user)
    d14 = symptom_detail(symptom_id, user, db)
    items = d14["items"]
    onset = log.onset_latest or log.occurred_at
    onset_txt = (f"{log.onset_earliest.astimezone(tz).strftime('%m/%d %H:%M')}~{log.onset_latest.astimezone(tz).strftime('%m/%d %H:%M')}"
                 if log.onset_earliest and log.onset_latest and log.onset_earliest != log.onset_latest else onset.astimezone(tz).strftime("%m/%d %H:%M"))
    S: list[dict] = []

    def add(key, title, lines, basic=False, health=False, others=False):
        S.append({"key": key, "title": title, "lines": lines or ["기록 없음"], "basic": basic, "health": health, "others": others})

    add("symptom", "증상", [f"{', '.join(SYMPTOM_KO.get(s, s) for s in log.symptoms)} · 시작 {onset_txt}"
                            + (" (시작 시각 모름 — 기록한 시각 기준)" if log.onset_precision == "UNKNOWN" else "")], basic=True, health=True)
    add("meals", "먹은 식사(증상 전 10일)", [f"{i['eaten']} {i['name']} — {i['relation_label']}" for i in items], basic=True, health=True)
    cooks = [i for i in items if i["key"].startswith(("cookfact:", "cook:"))]
    add("cooks", "조리 기록과 실제 먹은 때", [f"{i['name']}: 먹은 때 {i['eaten']}" for i in cooks]
        + [f"먹은 때를 모르는 기록: {', '.join(u['name'] for u in d14['time_unknown'])}"] * bool(d14["time_unknown"]))
    from app.models import MealLog
    win_lo = onset - timedelta(hours=load_kb().window_hours)
    added = list(db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id, MealLog.purpose == "SYMPTOM",
                                                     MealLog.eaten_at >= win_lo, MealLog.eaten_at <= onset)))
    add("added", "누락 식사 확인으로 추가한 기록", [f"{m.name} ({m.eaten_at.astimezone(tz).strftime('%m/%d %H:%M')}{' 무렵' if m.eaten_precision in ('RANGE', 'DATE') else ''})" for m in added], health=True)
    ing_lines = []
    for i in items:
        for lv in i["repeat"]["levels"]:
            if lv["level"] == "PURCHASE":
                ing_lines.append(f"{i['name']}: {lv['label']} — 기록 {lv['confirmed']}회")
    add("ingredients", "실제 사용 재료와 구매분", ing_lines)
    st_lines, rh_lines, cmp_lines = [], [], []
    for i in items:
        s = i.get("storage")
        if not s:
            continue
        st_lines += [f"{i['name']}: {t}" for t in s["timeline"]]
        rh_lines += [f"{i['name']}: {c['text']}" for c in s["checks"] if c["rule"] == "REHEAT"]
        cmp_lines += [f"{i['name']}: [{s['label']}] {c['text']}" for c in s["checks"] if c["rule"] != "REHEAT"]
    add("leftovers", "남은 음식 보관·다시 먹은 기록", st_lines)
    add("reheat", "재가열", rh_lines)
    add("storage_compare", "공식 식품 안전 권고와 비교", cmp_lines)
    add("checks", "식후 상태 기록", [f"{i['name']}: " + " → ".join(f"{c['observed']} {c['label']}" for c in i["checks"]) for i in items if i["checks"]], health=True)
    add("repeat", "같은 음식 반복 기록", [f"{i['name']}: {i['repeat_brief']}" for i in items])
    from app.api.feature_flags import shared_enabled
    # M6: 공동 섭취자 기능 비활성 시 관련 요약 항목을 만들지 않는다(직접 함수 호출로 관문을 우회하지 않음)
    mems = list(db.scalars(sa.select(SharedMealMember).where(SharedMealMember.user_id == user.id))) if shared_enabled() else []
    sm_lines, other_lines, common_lines = [], [], []
    for mem in mems:
        sm = db.get(SharedMeal, mem.shared_meal_id)
        its = list(db.scalars(sa.select(SharedMealItem).where(SharedMealItem.shared_meal_id == sm.id)))
        if not any(it.made_at and onset - timedelta(hours=load_kb().window_hours) <= it.made_at <= onset for it in its):
            continue
        dd = shared_detail(sm.id, user, db)
        me = next(p for p in dd["people"] if p["me"])
        sm_lines.append(f"{dd['title']}: " + ", ".join(f"{x['item']}({ {'EATEN': '먹음', 'PARTIAL': '일부', 'NOT_EATEN': '안 먹음', 'UNKNOWN': '확인 안 함'}[x['status']]})" for x in me["intakes"]))
        for p in dd["people"]:
            if p["me"]:
                continue
            h = p["health"]
            if h["shared"]:
                other_lines.append(f"{dd['title']} · {p['label']}(본인이 공유함): " + ("; ".join(f"{', '.join(s['types'])} {s['onset']}" for s in h["symptoms"]) or h["text"]))
            else:
                other_lines.append(f"{dd['title']} · {p['label']}: 증상 정보 공유 안 함")
        common_lines += [f"{dd['title']}: {c['what']} — {c['label']} ({', '.join(c['members'])})" for c in dd["common"]]
    if shared_enabled():
        add("shared", "함께 먹은 식사", sm_lines)
        add("others", "함께 먹은 사람이 공유한 정보", other_lines, health=True, others=True)
        add("common", "확인된 공통 재료", common_lines)
    cv = contact_view(symptom_id, user, db)
    add("contacts", "조리도구 접촉 기록", [" → ".join(p["chain"]) + f" [{p['state_label']}]" for p in cv["paths"]], health=True)
    add("cross", "교차오염 관련 확인 사항", [p["text"] for p in cv["paths"]], health=True)
    rc = symptom_recalls(symptom_id, user, db)
    add("recalls", "관련 회수 식품 공식 정보", [f"{m['item']}: [{m['level_label']}] {m['notice']['product_name']} · {m['notice']['source']} · 사유 {m['notice']['reason'] or '없음'}"
                                           for m in rc["matches"]] + [f"공식 정보 상태: {rc['status']['last_message']} (마지막 성공 {rc['status']['last_success'] or '없음'})"])
    # M5: 개인 시계열 공통 노출(같은 구매분·종류·조리분)과 증상 사건 구분 — 선택 항목(기본 요약에는 넣지 않음)
    from app.api.routes.m5 import personal as personal_view
    pv = personal_view(30, user, db)
    ex_lines = []
    for c in pv["common"]:
        if c["level"] == "DISH":
            continue
        ex_lines.append(f"[{c['level_label']}] {c['name']}: 실제 노출 {c['exposures']}회 · 음식 {', '.join(c['dish_names'][:4])}"
                        f" · 관련 증상 사건 확인 {c['episodes_confirmed']}건·관계 미확인 {c['episodes_uncertain']}건"
                        f" · 식후 불편 {c['checks']['uncomfortable'] + c['checks']['mixed']}·괜찮음 {c['checks']['ok']}·미기록 {c['checks']['no_record']}"
                        + (" · 평소에도 자주 먹는 재료" if c["frequent"] else ""))
    add("exposure", "이전 식사와의 공통점(같은 구매분·재료·조리분)", ex_lines[:10] + ["기록상 함께 나타난 횟수이며 원인·발병률이 아니에요."] * bool(ex_lines), health=True)
    ec = pv["episode_counts"]
    ep_lines = [f"증상 기록 {ec['records']}건 → 독립 사건으로 확인 {ec['confirmed']}건 · 앞 증상과 관계 미확인 {ec['uncertain']}건 · 이어지는 기록 {ec['continuation_records']}건"]
    ep_lines += [f"{e['onset']} {e['status_label']} ({e['basis']})" for e in pv["episodes"]]
    add("episodes", "증상 사건 구분(지속·재발·관계 미확인)", ep_lines, health=True)
    # M6: 원인별 발생 기전 비교·식품 보관 이력·반복 관리 습관 — 선택 항목(기본 요약에는 넣지 않음)
    from app.api.routes.m6_mechanism import mechanism_view
    from app.api.routes.m6_storage import storage_habits
    mv = mechanism_view(symptom_id, user, db)
    mech_lines = []
    for c in mv["comparison"]["causes"]:
        for m in c["meals"]:
            hits = [f"{mv['axis_labels'][a]} {v['state_label']}" for a, v in m["axes"].items() if v["state"] in ("MATCH", "PARTIAL")]
            if m["axes"]["T"]["state"] in ("MATCH", "PARTIAL") and len(hits) >= 2:
                mech_lines.append(f"{c['name']} · {m['name']}: " + ", ".join(hits))
    add("mechanism", "원인별 발생 조건 비교(진단 아님)", mech_lines[:12] + ["점수·확률이 아니며 원인균·원인 음식을 정하지 않아요."] * bool(mech_lines), health=True)
    hb = storage_habits(60, user, db)
    add("habits", "반복되는 식품 관리 습관", [f"{h['label']} {h['count']}건" for h in hb["habits"] if h["count"] >= 2])
    add("sources_m6", "보관·기전 자료 출처", ["식약처 2026 식중독 표준업무 지침 5장 · 식품안전나라 감염형/독소형 분류 · CDC 예방·임상 안내 · USDA FoodKeeper v128(미국 기준)"])
    unk = [f"먹은 때를 모르는 기록 {len(d14['time_unknown'])}건"] if d14["time_unknown"] else []
    unk += [d14["scope_note"]]
    unk += [f"{i['name']}: 확인 안 된 것 — {', '.join(i['storage']['missing'])}" for i in items if i.get("storage") and i["storage"]["missing"]]
    add("unknown", "확인되지 않은·서로 다른 정보", unk, basic=True)
    add("limits", "출처와 한계", ["이 요약은 본인 식사·증상 기록 정리이며 진단서나 식중독·원인 음식 판정이 아니에요.",
                                "보관 비교: 식약처(2010·2022)·CDC·FDA 일반 권고. 위생: 식약처 6대 요령(2022)·CDC. 회수: 식품안전나라 I0490.",
                                "기록하지 않은 식사·온도·시각은 알 수 없어요. 위험 신호가 있으면 의료기관에 상담하세요."], basic=True)
    chosen = set(sections.split(",")) if sections else {s["key"] for s in S if s["basic"]}
    picked = [s for s in S if s["key"] in chosen]
    text = "\n".join(["내 식사·증상 기록 요약 (진단서 아님)", f"작성 {datetime.now(UTC).astimezone(tz).strftime('%Y-%m-%d %H:%M')}"]
                     + [f"\n[{s['title']}]\n" + "\n".join(f"- {x}" for x in s["lines"]) for s in picked])
    return {"sections": S, "selected": [s["key"] for s in picked], "text": text,
            "notice": "공유할 항목을 고를 수 있어요. 다른 사람 정보는 그 사람이 직접 공유한 범위만 담겨요."}

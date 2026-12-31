"""M1.2 — 실제 섭취 단위 확인 + 기록 안 한 식사 찾기(탐색형) + 기존 기록 확인(확인형) 질문 (진단 아님, 확률 없음).

- GET  /symptoms/{id}/m12          섭취 단위 결과 + 기록 범위 확인 상태 + 구매·조리·섭취 연결 + 다음 질문(Q7, val 에서 고름)
- POST /symptoms/{id}/m12/answer   답 저장(탐색: 기록 범위·새 식사 / 확인: M1.1 과 같은 저장) → 다시 분석 → 바뀐 점 설명
- POST /meal-facts/meals           기록하지 않은 식사 직접 추가(외식·배달·간식·남은 음식·직접 조리, 시각 몰라도 됨, 중복 확인)
불편감 동의가 필요한 것은 /symptoms/* 뿐. 새 식사 기록은 '먹은 것 기록'과 같은 식사 기록이라 동의 없이도 저장된다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.m11 import EXCLUDE_TEXT, AnswerIn, CandidateOut, QuestionOut, _cand_out, write_confirm_answer
from app.api.routes.symptoms import _own, _require_consent
from app.core.enums import DiningType
from app.db.session import get_db
from app.models import MealFact, MealLog, SymptomLog, User
from app.services import m12_questions as Q
from app.services.foodborne_kb import load_kb
from app.services.ingredients import normalize
from app.services.symptom_m11 import M11Result, load_for_symptom
from app.services.symptom_m12 import RANGES, analyze12, build_history, coverage_from_facts, day_counts, ranges

router = APIRouter(tags=["m12"])

POLICY = "Q7"  # docs/m12/eval/SELECTION.txt (val 선택 규칙)
ORIGIN_LABEL = {"HOME": "직접 만든 음식", "EAT_OUT": "외식", "DELIVERY": "배달·포장", "SNACK": "간식·음료",
                "LEFTOVER": "남은 음식", "OTHER": "기타"}
RANGE_LABEL = {"NEAR": "증상 전 3일", "FAR": "그 전 4~10일"}
LINK_STATUS = {"CONFIRMED": "확인됨", "UNCONFIRMED": "확인 안 됨", "DENIED": "아니라고 답함", "POSSIBLE": "가능한 연결(확인 안 됨)",
               "CONFLICT": "기록이 서로 다름"}


class MealIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    origin: Literal["HOME", "EAT_OUT", "DELIVERY", "SNACK", "LEFTOVER", "OTHER"] | None = None
    precision: Literal["EXACT", "DATE", "RANGE", "UNKNOWN"] = "UNKNOWN"
    eaten_at: datetime | None = None  # EXACT
    date: str | None = None  # DATE: YYYY-MM-DD
    earliest: datetime | None = None  # RANGE (M1.3: 아침·점심 같은 시간대 — 입력 편의용 구간, 정확한 시각 아님)
    latest: datetime | None = None
    keep_general: bool = False  # 불편감 분석 중 추가할 때 '평소 식사 기록에도 저장' 선택

    @model_validator(mode="after")
    def _check(self) -> "MealIn":
        now = datetime.now(UTC) + timedelta(minutes=5)
        if self.precision == "EXACT":
            if self.eaten_at is None or self.eaten_at.tzinfo is None:
                raise ValueError("먹은 시각을 골라 주세요. 모르면 '시각 모름'으로 기록할 수 있어요.")
            if self.eaten_at > now:
                raise ValueError("아직 오지 않은 시각은 기록할 수 없어요.")
        if self.precision == "DATE":
            try:
                datetime.strptime(self.date or "", "%Y-%m-%d")
            except ValueError:
                raise ValueError("날짜 형식이 올바르지 않아요.") from None
        if self.precision == "RANGE":
            if not (self.earliest and self.latest) or self.earliest.tzinfo is None or self.latest.tzinfo is None:
                raise ValueError("먹은 시간대를 골라 주세요.")
            if self.earliest > self.latest or self.earliest > now:
                raise ValueError("먹은 시간대를 확인해 주세요. 아직 오지 않은 시간은 고를 수 없어요.")
        return self


class AnswerIn12(AnswerIn):
    value: Literal["YES_SAME", "LATER", "NO", "DK", "SAME", "ENTER", "ADD", "SKIP", "NONE", "PARTIAL"]
    meals: list[MealIn] = Field(default_factory=list, max_length=5)
    force_duplicate: bool = False


class LinkOut(BaseModel):
    text: str
    status: str


class M12Out(BaseModel):
    version: str
    demo: bool
    abstain: bool
    abstain_reason: str | None
    layers: list[list[CandidateOut]]
    time_unknown: list[CandidateOut]
    excluded: list[dict]
    out_of_window: int
    red_flags: list[str]
    seek_care: list[str]
    non_food_notes: list[str]
    limits: list[str]
    links: dict[str, list[LinkOut]]
    coverage: dict[str, str]
    days: dict[str, dict[str, int]]
    n_candidates: int
    question: QuestionOut | None
    question_kind: str | None  # EXPLORE(기록 안 한 식사 찾기) / CONFIRM(기존 기록 확인)
    question_end_reason: str | None
    answered: int
    effect: str | None = None
    notice: str
    # M1.4: 확인 범위(증상 시작 기준 날짜) — 최근 3일 확인을 10일 전체 확인으로 표시하지 않기 위해
    range_dates: dict[str, dict[str, str]] = {}
    scope_note: str | None = None
    far_available: bool = False


def _session(db: Session, user: User, log: SymptomLog) -> tuple[Q.Session, M11Result]:
    cands, facts = load_for_symptom(db, user, log)
    sess = Q.Session(cands, facts, asked=[f.question_id for f in facts if f.question_id])
    return sess, analyze12(sess.records(), log)


def _onset(res: M11Result, log: SymptomLog) -> datetime:
    return res.onset_latest or log.occurred_at


def _pending(sess: Q.Session, res: M11Result, onset: datetime, window: float) -> dict[str, Q.M11.Question]:
    qs = Q.explore_questions(sess, onset, window) + Q.confirm_questions(sess, res)
    return {q.qid: q for q in qs}


def _out(db: Session, user: User, log: SymptomLog, effect: str | None = None, mode: str = "simple", extend: bool = False) -> M12Out:
    from app.services.symptom_check import NOTICE
    kb = load_kb()
    sess, res = _session(db, user, log)
    onset = _onset(res, log)
    answered = len(set(sess.asked))
    mode_kw = {"mode": "C8", "base_for_c8": "C6", "use_symptoms": True}
    if mode == "simple":
        # M1.3 최소 질문: 넓은 '기록 안 한 음식' 질문 한 번만(조리 기록 섭취 확인은 '식사 기록 확인' 목록에서 한꺼번에).
        # M1.2 test 에서 넓은 질문 하나(Q1)가 Q7 과 같은 복원을 더 적은 입력으로 냈다. 더 묻고 싶으면 상세 모드(Q7).
        q = next((x for x in Q.explore_questions(sess, onset, kb.window_hours) if x.qid in ("X:ALL:NEAR", "X:MORE:NEAR")), None)
        if q is not None and q.qid == "X:MORE:NEAR" and any(f.question_id == "X:MORE:NEAR" for f in sess.facts):
            q = None
        if q is None and extend:
            # M1.4: 사용자가 '그 이전 식사도 확인하기'를 고른 경우에만 4~10일 전 범위를 한 번 묻는다
            q = next((x for x in Q.explore_questions(sess, onset, kb.window_hours) if x.qid in ("X:ALL:FAR", "X:MORE:FAR")), None)
            if q is not None and q.qid == "X:MORE:FAR" and any(f.question_id == "X:MORE:FAR" for f in sess.facts):
                q = None
    else:
        q = Q.choose(POLICY, sess, res, log, mode_kw, onset, kb.window_hours) if answered < 8 else None
    end = None
    if q is None and mode == "simple":
        end = "지금 기록으로 정리했어요. 더 확인하고 싶으면 '더 자세히 확인하기'를 눌러 주세요."
    elif q is None:
        st = Q.end_state(sess, res, onset, kb.window_hours, log, mode_kw)
        cov = coverage_from_facts(sess.facts)
        if answered >= 8:
            end = "추가 질문을 마쳤어요. 지금까지 확인한 기록으로 정리했어요."
        elif st["coverage_confirmed"]:
            end = "더 물어봐도 결과가 바뀌지 않아 질문을 마쳤어요."
        elif not cov.answered("ALL", "FAR"):
            end = "기존 기록 확인을 마쳤어요. 기록하지 않은 식사가 생각나면 '식사 추가'로 남길 수 있어요."
        else:
            end = "더 물어볼 질문이 없어요. 확인하지 못한 기록 범위는 '확인 안 됨'으로 남겨 둬요."
    hist = build_history(db, user, sess.records(), sess.facts)
    units = [r for g in res.groups_for_eval() for r in g]
    links = {}
    for r in units:
        out = []
        for link in hist.for_unit(r.cand.key):
            src = hist.purchases.get(link.src, link.src.replace("recipe:", "레시피 재료 ").replace("cook:", "조리 기록 "))
            arrow = "→ 이 요리에 사용" if link.kind == "USED_IN" else "→ 먹음"
            out.append(LinkOut(text=f"{src if link.src.startswith(('purchase', 'recipe')) else '조리 기록'} {arrow} · {link.basis}",
                               status=LINK_STATUS[link.status]))
        links[r.cand.key] = out
    _leftover_notes(db, user, units)
    rec = {c.key: c.record_at for c in sess.base}
    qout = None
    if q:
        choices = []
        if q.qtype == "INGR":
            c = next(c for c in sess.records() if c.key == q.key)
            choices = list(dict.fromkeys(i.name for i in c.ingredients))
        qout = QuestionOut(qid=q.qid, qtype=q.qtype, text=q.text, options=list(q.options), record_at=rec.get(q.key),
                           choices=choices)
    tz = ZoneInfo(user.timezone or "Asia/Seoul")
    rd = {}
    for k, (a, b) in ranges(onset, kb.window_hours).items():
        rd[k] = {"label": RANGE_LABEL[k], "from": a.astimezone(tz).strftime("%m/%d %H:%M"), "to": b.astimezone(tz).strftime("%m/%d %H:%M")}
    cov_now = coverage_from_facts(sess.facts)
    near_done, far_done = cov_now.answered("ALL", "NEAR"), cov_now.answered("ALL", "FAR")
    if near_done and not far_done:
        scope = (f"최근 3일({rd['NEAR']['from']}~{rd['NEAR']['to']})의 식사 기록을 확인했어요. "
                 f"그 이전 식사({rd['FAR']['from']}~{rd['FAR']['to']})는 일부 기록이 빠져 있을 수 있어요.")
    elif near_done and far_done:
        scope = f"최근 3일과 그 이전(4~10일 전, {rd['FAR']['from']}부터) 식사 기록을 확인했어요. 답한 범위만 확인된 것으로 봐요."
    else:
        scope = f"아직 최근 3일({rd['NEAR']['from']}~{rd['NEAR']['to']}) 식사 기록 확인 전이에요. 기록이 빠져 있을 수 있어요."
    if log.onset_precision == "UNKNOWN" or (log.onset_precision is None and log.onset_latest is None):
        scope += " 증상 시작 시각이 정확하지 않아 기록한 시각을 기준으로 범위를 정했어요."
    far_avail = mode == "simple" and q is None and not far_done and any(
        x.qid in ("X:ALL:FAR", "X:MORE:FAR") for x in Q.explore_questions(sess, onset, kb.window_hours))
    return M12Out(
        range_dates=rd, scope_note=scope, far_available=far_avail,
        version="M1.2", demo=user.demo_seeded_at is not None, abstain=res.abstain, abstain_reason=res.abstain_reason,
        layers=[[_with_notes(r) for r in g] for g in res.layers], time_unknown=[_with_notes(r) for r in res.time_unknown],
        excluded=[{"key": r.cand.key, "name": r.cand.name, "reason": EXCLUDE_TEXT.get(r.excluded or "", "")}
                  for r in res.excluded],
        out_of_window=res.out_of_window, red_flags=res.red_flags,
        seek_care=[i["text_ko"] for i in kb.red_flags.get("items", [])], non_food_notes=res.non_food_notes,
        limits=res.limits + ["'없음'이라고 답한 범위만 확인된 것으로 봐요."],
        links=links, coverage={RANGE_LABEL[k]: v for k, v in coverage_from_facts(sess.facts).summary().items()},
        days=day_counts(sess.records(), onset, kb.window_hours, tz), n_candidates=len(units), question=qout,
        question_kind=("EXPLORE" if q.qtype == "EXPLORE" else "CONFIRM") if q else None, question_end_reason=end,
        answered=answered, effect=effect,
        notice=NOTICE.replace("원인 후보는 가능성 순서일 뿐이에요.", "확인 순서는 근거 종류에 따른 정리일 뿐 확률이 아니에요."))


def _duplicates(db: Session, user: User, meals: list[MealIn]) -> list[str]:
    """같은 식사를 두 번 넣는 것을 막는다. 이름이 같아도 시각이 2시간 넘게 다르면 다른 식사(여러 번 먹음)로 본다."""
    out = []
    rows = list(db.scalars(sa.select(MealLog).where(MealLog.user_id == user.id)))
    for m in meals:
        key = normalize(m.name)
        for r in rows:
            if normalize(r.name) != key:
                continue
            if m.precision == "EXACT" and r.eaten_precision in (None, "EXACT") and abs((r.eaten_at - m.eaten_at).total_seconds()) <= 7200:
                out.append(f"{r.name}({r.eaten_at.astimezone().strftime('%m/%d %H:%M')})")
            elif m.precision != "EXACT" and r.created_at and abs((datetime.now(UTC) - r.created_at).total_seconds()) <= 600:
                out.append(f"{r.name}(방금 기록)")
    return out


def _save_meals(db: Session, user: User, meals: list[MealIn], force: bool, purpose: str = "GENERAL") -> int:
    if not force:
        dup = _duplicates(db, user, meals)
        if dup:
            raise HTTPException(status_code=409, detail=f"이미 비슷한 기록이 있어요: {', '.join(dup)}. 다른 식사면 '그래도 추가'를 눌러 주세요.")
    tz = ZoneInfo(user.timezone or "Asia/Seoul")
    now = datetime.now(UTC)
    for m in meals:
        if m.precision == "EXACT":
            lo, hi = m.eaten_at, None
        elif m.precision == "RANGE":
            lo, hi = m.earliest, min(m.latest, now)
        elif m.precision == "DATE":
            d = datetime.strptime(m.date, "%Y-%m-%d").replace(tzinfo=tz)
            if d > now:
                raise HTTPException(status_code=422, detail="미래 날짜는 기록할 수 없어요.")
            lo, hi = d, min(d + timedelta(days=1) - timedelta(seconds=1), now)
        else:
            lo, hi = now, None  # 시각 모름: eaten_at 은 기록한 시각일 뿐(분석에서 시간 비교 안 함)
        db.add(MealLog(user_id=user.id, name=m.name.strip(), eaten_at=lo, eaten_latest=hi, eaten_precision=m.precision,
                       purpose="GENERAL" if (purpose == "GENERAL" or m.keep_general) else "SYMPTOM",
                       origin=m.origin, dining_type=DiningType.DINING_OUT if m.origin in ("EAT_OUT", "DELIVERY")
                       else DiningType.DIRECT_COOK if m.origin in ("HOME", "LEFTOVER") else DiningType.UNKNOWN))
    return len(meals)


@router.post("/meal-facts/meals", status_code=status.HTTP_201_CREATED)
def add_meals(meals: list[MealIn], force_duplicate: bool = False, purpose: Literal["GENERAL", "SYMPTOM"] = "GENERAL",
              user: User = Depends(get_current_user), db: Session = Depends(get_db),
              idempotency_key: str | None = Header(default=None)) -> dict:
    """식사 추가(평소 기록 = GENERAL, 불편감 화면에서 추가 = SYMPTOM — 식사별 keep_general 이면 GENERAL). 재고는 바꾸지 않는다."""
    if not 1 <= len(meals) <= 8:
        raise HTTPException(status_code=422, detail="한 번에 1~8개까지 기록할 수 있어요.")
    from app.services.idempotency import claim
    cl = claim(db, user, idempotency_key, "meals")  # M1.4: 같은 저장 요청(재시도·두 번 누름)은 한 번만
    if cl.replay is not None:
        return cl.replay
    n = _save_meals(db, user, meals, force_duplicate, purpose)
    out = cl.done({"added": n})
    db.commit()
    return out


@router.get("/symptoms/{symptom_id}/m12", response_model=M12Out)
def m12(symptom_id: uuid.UUID, mode: Literal["simple", "detail"] = "simple", extend: bool = False,
        user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> M12Out:
    _require_consent(user)
    return _out(db, user, _own(db, user, symptom_id), mode=mode, extend=extend)


@router.post("/symptoms/{symptom_id}/m12/answer", response_model=M12Out)
def answer12(symptom_id: uuid.UUID, body: AnswerIn12, mode: Literal["simple", "detail"] = "simple",
             user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> M12Out:
    _require_consent(user)
    log = _own(db, user, symptom_id)
    kb = load_kb()
    sess, before = _session(db, user, log)
    onset = _onset(before, log)
    q = _pending(sess, before, onset, kb.window_hours).get(body.qid)
    if q is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 답했거나 지금 물을 수 없는 질문이에요.")
    now = datetime.now(UTC) + timedelta(minutes=5)
    for t in [*body.times, body.meal_at]:
        if t is not None and (t.tzinfo is None or t > now):
            raise HTTPException(status_code=422, detail="미래 시각은 기록할 수 없어요.")
    before_n = sum(len(g) for g in before.groups_for_eval())
    names_before = {r.cand.key: r.cand.name for g in before.groups_for_eval() for r in g}
    added = 0
    if q.qtype == "EXPLORE":
        if body.value not in ("ADD", "NONE", "PARTIAL", "DK", "SKIP", "LATER"):
            raise HTTPException(status_code=422, detail="이 질문에는 쓸 수 없는 답이에요.")
        if body.value == "ADD" and not body.meals:
            raise HTTPException(status_code=422, detail="먹은 음식 이름을 하나 이상 적어 주세요.")
        if body.meals:
            added = _save_meals(db, user, body.meals, body.force_duplicate, purpose="SYMPTOM")
        rng = q.qid.split(":")[2]
        lo, hi = ranges(onset, kb.window_hours)[rng] if rng in RANGES else (None, None)
        st = Q.COV_STATUS[body.value if not (body.value == "ADD" and not body.meals) else "PARTIAL"]
        if q.qid.startswith("X:MORE") and body.value == "NONE":
            st = "COMPLETE"
        db.add(MealFact(user_id=user.id, record_kind="session", record_ref=str(log.id), fact_type="COVERAGE", status=st,
                        eaten_earliest=lo, eaten_latest=hi, source="question", purpose="SYMPTOM", question_id=q.qid))
    elif q.qtype == "TIME_UNKNOWN":
        kind, _, ref = q.key.partition(":")
        if body.value == "ENTER" and (body.times or body.ranges):
            from app.api.routes.m11 import _check_range
            for r in body.ranges:
                _check_range(r)
                db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INTAKE", status="EATEN",
                                time_precision="RANGE", eaten_earliest=r[0], eaten_latest=r[1], source="question",
                                purpose="SYMPTOM", question_id=q.qid))
            for t in body.times:
                db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="INTAKE", status="EATEN",
                                time_precision="EXACT", eaten_earliest=t, eaten_latest=t, source="question",
                                purpose="SYMPTOM", question_id=q.qid))
        else:
            db.add(MealFact(user_id=user.id, record_kind=kind, record_ref=ref, fact_type="ASKED", status="DK",
                            source="question", purpose="SYMPTOM", question_id=q.qid))
    else:
        write_confirm_answer(db, user, log, sess, q, body)
    db.commit()
    _, after = _session(db, user, log)
    after_n = sum(len(g) for g in after.groups_for_eval())
    parts = []
    if added:
        parts.append(f"기록하지 않았던 식사 {added}개를 추가했어요. 확인할 식사 기록이 {before_n}개에서 {after_n}개로 바뀌었어요"
                     " (기록이 늘었다고 위험이 커진 것은 아니에요)")
    elif q.qtype == "EXPLORE" and body.value == "NONE":
        parts.append("이 범위는 다른 식사가 없다고 확인했어요.")
    elif body.value in ("DK", "SKIP") or (q.qtype == "EXPLORE" and body.value in ("LATER", "PARTIAL")):
        parts.append("답하지 않은 부분은 '확인 필요'로 그대로 둬요.")
    parts.append(_effect12(before, after, names_before))
    return _out(db, user, log, " · ".join(p for p in parts if p), mode=mode)


def _effect12(before: M11Result, after: M11Result, names: dict[str, str]) -> str:
    """답 전후 비교. 한 조리분을 여러 번 먹었다고 확인하면 '섭취 n번으로 나눴다'로 한 번만 말한다."""
    from app.services import m11_questions as M11
    if M11._outcome(before) == M11._outcome(after):
        return "확인 순서는 바뀌지 않았어요."
    out = []
    gone = {r.cand.key for r in after.excluded} - {r.cand.key for r in before.excluded}
    out += [f"'{names.get(k, '기록')}'은(는) 먹지 않았다고 확인되어 직접 섭취 기록에서 뺐어요" for k in gone]
    lb = {r.cand.key: r.layer for g in before.groups_for_eval() for r in g}
    la = {r.cand.key: (r.layer, r.cand.parent, r.cand.name) for g in after.groups_for_eval() for r in g}
    split: dict[str, list[str]] = {}
    for k, (_, parent, name) in la.items():
        if k not in lb and parent:
            split.setdefault(parent, []).append(name)
    for parent, ns in split.items():
        out.append(f"'{ns[0]}'을(를) 실제로 먹은 {len(ns)}번을 각각 확인 대상으로 나눴어요")
    if any(k not in lb and not p for k, (_, p, _) in la.items()):
        out.append("새로 기록한 식사가 확인 대상에 들어왔어요")
    moved = [f"'{names.get(k, k)}' {lb[k]}→{v[0]}번째 묶음" for k, v in la.items() if k in lb and v[0] != lb[k]]
    if moved:
        out.append("확인 순서 변화: " + ", ".join(moved))
    return " · ".join(out) or "확인 순서가 바뀌었어요."


_NOTES: dict[str, list[str]] = {}


def _leftover_notes(db: Session, user: User, units) -> None:
    """남은 음식으로 다시 먹은 섭취에 보관·재가열 정보를 덧붙인다(설명용, 순위에는 쓰지 않음)."""
    from app.models import Leftover, LeftoverEvent
    from app.api.routes.m13 import STORAGE_LABEL
    _NOTES.clear()
    evs = db.execute(sa.select(LeftoverEvent, Leftover).join(Leftover, Leftover.id == LeftoverEvent.leftover_id)
                     .where(LeftoverEvent.user_id == user.id, LeftoverEvent.intake_fact_id.is_not(None))).all()
    for r in units:
        e = r.cand.exposures[0] if r.cand.exposures else None
        if not r.cand.parent or e is None or e.lo is None:
            continue
        for ev, lo in evs:
            if f"cook:{lo.cook_ref}" == r.cand.parent and ev.at_earliest == e.lo:
                txt = (f"남은 음식으로 다시 먹은 기록이에요 · 처음 조리 {lo.cooked_at.astimezone(ZoneInfo(user.timezone or 'Asia/Seoul')).strftime('%m/%d %H:%M')}"
                       f" · 보관 {STORAGE_LABEL.get(ev.storage or 'UNKNOWN', '모름')}"
                       + {"YES": " · 데워 먹음", "NO": " · 데우지 않음"}.get(ev.reheated or "", "")
                       + " (보관했다고 안전이 확인된 것은 아니에요)")
                _NOTES.setdefault(r.cand.key, []).append(txt)


def _with_notes(r) -> CandidateOut:
    out = _cand_out(r)
    out.unknowns = _NOTES.get(r.cand.key, []) + out.unknowns
    return out

"""M1.2 질문 — 탐색형(기록 안 한 식사·기록 범위) + 확인형(M1.1 질문 그대로) 통합. 확률 없음.

탐색형 질문
- 범위(NEAR = 증상 전 3일, FAR = 그 전 ~10일, 질문을 나누는 편의상 구간)와 종류(ALL/OUT/SNACK/LEFTOVER)로 묻는다.
  구체적인 음식 이름·오염 여부를 넣지 않는다. 날짜별 질문은 사용자가 '일부만 기억'이라고 답한 범위에서만.
- 답: ADD(식사 추가: 이름 필수, 날짜·시각·종류 선택) / NONE(그 범위·종류에 다른 식사 없음 확인) / PARTIAL(일부만 기억) /
  DK(기억 안 남) / SKIP / LATER. DK·SKIP·LATER 는 '없음'이 아니다(기록 범위는 미확인 그대로).
- 탐색형 질문의 가치는 '확인 안 된 기록 범위를 확인할 수 있는가'로 본다(후보 순위 변화로 보지 않음).

질문 방식 (M1.1 의 Q0~Q4 는 m11_questions.choose 그대로)
- Q5 탐색 우선: 탐색 질문을 정해진 순서로 모두 → 그다음 Q3
- Q6 교대: 탐색·확인을 번갈아, 한쪽이 없으면 다른 쪽
- Q7 기록 상태 기반(규칙 단계 전환): ① 최근 범위(NEAR) 전체 확인 안 됨 → 탐색 ② 방금 새 식사가 나왔거나 일부만 기억 → 같은 범위 탐색 계속
  ③ Q3 가 결과를 바꿀 수 있는 확인 질문이 있으면 → 확인 ④ 이전 범위(FAR) 확인 안 됨 → 탐색 ⑤ 없으면 종료
  (가중합·점수 결합 없음. 같은 단계 안에서는 정해진 순서)
- Q8 Q3 먼저 + 끝나면 탐색: 매번 Q3 를 먼저 보고, 쓸모 있는 확인 질문이 없을 때만 탐색. 새 식사가 나오면 다시 Q3
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.services import m11_questions as M11
from app.services.symptom_m11 import Candidate, Exposure, Fact, M11Result, apply_facts
from app.services.symptom_m12 import NEAR_HOURS, analyze12, coverage_from_facts, ranges, units

EXPLORE_ORDER = (("ALL", "NEAR"), ("OUT", "NEAR"), ("SNACK", "NEAR"), ("LEFTOVER", "NEAR"),
                 ("ALL", "FAR"), ("OUT", "FAR"), ("SNACK", "FAR"), ("LEFTOVER", "FAR"))
RANGE_TEXT = {"NEAR": "증상이 시작되기 전 3일 동안", "FAR": "그보다 전(4~10일 전)에"}
SCOPE_TEXT = {"ALL": "앱에 기록한 음식 말고 드신 음식이 있나요?", "OUT": "외식·배달·포장 음식을 드셨나요? (앱에 기록하지 않은 것)",
              "SNACK": "간식이나 음료를 드셨나요? (앱에 기록하지 않은 것)",
              "LEFTOVER": "전에 만들어 둔 음식을 다시 데워 드신 적이 있나요? (앱에 기록하지 않은 것)"}
EXPLORE_ANSWERS = ("ADD", "NONE", "PARTIAL", "DK", "SKIP", "LATER")
COV_STATUS = {"ADD": "HAS_MORE", "NONE": "COMPLETE", "PARTIAL": "PARTIAL_MEMORY", "DK": "DK", "SKIP": "SKIP",
              "LATER": "LATER"}
POLICIES = ("Q0", "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8")


@dataclass(frozen=True)
class NewMeal:
    name: str
    lo: datetime | None = None  # 먹은 시각(정확) 또는 범위 시작
    hi: datetime | None = None
    precision: str = "UNKNOWN"  # EXACT / DATE / RANGE / UNKNOWN
    origin: str | None = None
    tag: str | None = None  # 평가 전용(모의 사용자가 붙이는 숨은 섭취 id) — 엔진은 읽지 않음


@dataclass(frozen=True)
class XAnswer:
    value: str  # EXPLORE_ANSWERS
    meals: tuple[NewMeal, ...] = ()


@dataclass
class Session(M11.Session):
    """M1.2 질문 상태: 후보는 섭취 단위. kinds = 지금까지 물은 질문 종류(교대 방식용)."""

    kinds: list[str] = field(default_factory=list)
    stopped: bool = False

    def records(self) -> list[Candidate]:
        return apply_facts(self.base + self.added, self.facts)

    def candidates(self) -> list[Candidate]:
        return units(self.records())


def explore_questions(sess: Session, onset: datetime, window_hours: float) -> list[M11.Question]:
    asked = set(sess.asked) | {f.question_id for f in sess.facts if f.question_id}
    cov = coverage_from_facts(sess.facts)
    has_cook = any(c.kind == "cook" for c in sess.base + sess.added)
    out = []
    for scope, rng in EXPLORE_ORDER:
        qid = f"X:{scope}:{rng}"
        if qid in asked or cov.complete(scope, rng):
            continue
        if scope == "LEFTOVER" and not has_cook:
            continue
        out.append(M11.Question(qid, "EXPLORE", "session", f"{RANGE_TEXT[rng]} {SCOPE_TEXT[scope]}", EXPLORE_ANSWERS))
    # 같은 범위에 새 식사를 기록했으면 '더 있나요'를 한 번 더(같은 질문 반복이 아니라 후속 질문)
    for rng in ("NEAR", "FAR"):
        if cov.state.get(("ALL", rng)) == "HAS_MORE" and f"X:MORE:{rng}" not in asked:
            out.insert(0, M11.Question(f"X:MORE:{rng}", "EXPLORE", "session",
                                       f"{RANGE_TEXT[rng]} 그 밖에 더 기억나는 음식이 있나요?", EXPLORE_ANSWERS))
    # 날짜별: '일부만 기억'이라고 답한 범위에서만, 가까운 날부터 최대 3일
    for (scope, rng), st in cov.state.items():
        if st != "PARTIAL_MEMORY" or scope.startswith("DAY"):
            continue
        start, end = ranges(onset, window_hours)[rng]
        d = end
        n = 0
        while d > start and n < 3:
            day = d.date().isoformat()
            qid = f"X:DAY{day}:{rng}"
            if qid not in asked:
                out.append(M11.Question(qid, "EXPLORE", "session", f"{day}에 기록하지 않은 식사가 있나요?", EXPLORE_ANSWERS))
            d -= timedelta(days=1)
            n += 1
    return out


def confirm_questions(sess: Session, res: M11Result) -> list[M11.Question]:
    qs = [q for q in M11.generate(sess, res) if q.qtype != "MISSING"]
    # 새로 기록한 식사인데 시각을 모르는 경우: 시각 확인(확인형)
    asked = set(sess.asked)
    for c in sess.records():
        if c.kind == "meal" and c.exposures and c.exposures[0].basis == "unknown" and f"TIMEU:{c.key}" not in asked:
            qs.append(M11.Question(f"TIMEU:{c.key}", "TIME_UNKNOWN", c.key, f"'{c.name}'은(는) 대략 언제 드셨나요?",
                                   ("ENTER", "DK")))
    return qs


def apply_explore(sess: Session, q: M11.Question, a: XAnswer, onset: datetime, window_hours: float,
                  add_meal: Callable[[NewMeal], Candidate]) -> list[Candidate]:
    """탐색 답 기록. 새 식사는 add_meal(앱: meal_logs 저장 / 평가: 메모리)로 만들고 sess.added 에 넣는다."""
    sess.asked.append(q.qid)
    sess.kinds.append("EXPLORE")
    parts = q.qid.split(":")
    rng = parts[2]
    scope = "ALL" if parts[1] in ("MORE",) else parts[1]
    lo, hi = ranges(onset, window_hours)[rng] if rng in ("NEAR", "FAR") else (None, None)
    status = COV_STATUS[a.value if not (a.value == "ADD" and not a.meals) else "PARTIAL"]
    if parts[1] == "MORE" and a.value == "NONE":
        status = "COMPLETE"  # 추가한 뒤 '더 없음' = 그 범위 확인
    sess.facts.append(Fact("session", "COVERAGE", status=status, lo=lo, hi=hi, question_id=q.qid))
    new = []
    for m in a.meals:
        c = add_meal(m)
        sess.added.append(c)
        new.append(c)
    return new


def apply_time_unknown(sess: Session, q: M11.Question, times: tuple[tuple[datetime, datetime], ...]) -> None:
    sess.asked.append(q.qid)
    sess.kinds.append("CONFIRM")
    for lo, hi in times:
        sess.facts.append(Fact(q.key, "INTAKE", status="EATEN", lo=lo, hi=hi, question_id=q.qid))


def memory_candidate(m: NewMeal, key: str, fallback_at: datetime) -> Candidate:
    """DB 없이 새 식사를 후보로 만들 때(단위 시험용). 시각을 모르면 시간 비교를 하지 않는다."""
    if m.lo is None:
        exp = Exposure(None, None, "unknown")
    else:
        exp = Exposure(m.lo, m.hi or m.lo, "eaten" if m.precision == "EXACT" else "eaten_range")
    return Candidate(key=f"meal:{key}", kind="meal", ref=key, name=m.name, record_at=m.lo or fallback_at,
                     exposures=[exp], ingredients=[], intake="RECORD", item_ids=[key], origin=m.origin)


def choose(policy: str, sess: Session, res: M11Result, log, mode_kw: dict, onset: datetime,
           window_hours: float) -> M11.Question | None:
    if sess.stopped or policy == "Q0":
        return None
    if policy in ("Q1", "Q2", "Q3", "Q4"):  # M1.1 원본(질문 집합 그대로)
        return M11.choose(policy, sess, res, log, mode_kw, onset)
    explore = explore_questions(sess, onset, window_hours)

    def q3():
        return M11.choose("Q3", sess, res, log, mode_kw, onset)

    def time_unknown():
        return next((q for q in confirm_questions(sess, res) if q.qtype == "TIME_UNKNOWN"), None)

    if policy == "Q5":
        return (explore[0] if explore else None) or time_unknown() or q3()
    if policy == "Q6":
        last = sess.kinds[-1] if sess.kinds else "CONFIRM"
        conf = time_unknown() or q3()
        if last == "EXPLORE":
            return conf or (explore[0] if explore else None)
        return (explore[0] if explore else None) or conf
    if policy == "Q7":
        cov = coverage_from_facts(sess.facts)
        near = [q for q in explore if q.qid.endswith(":NEAR")]
        far = [q for q in explore if q.qid.endswith(":FAR")]
        if not cov.answered("ALL", "NEAR") and near:
            return near[0]
        recent = sess.kinds[-1] if sess.kinds else None
        if recent == "EXPLORE" and cov.state.get(("ALL", "NEAR")) in ("HAS_MORE", "PARTIAL_MEMORY") and near:
            return near[0]
        t = time_unknown()
        if t:
            return t
        c = q3()
        if c:
            return c
        if not cov.answered("ALL", "FAR") and far:
            return far[0]
        return None
    if policy == "Q8":
        return q3() or time_unknown() or (explore[0] if explore else None)
    raise ValueError(policy)


def end_state(sess: Session, res: M11Result, onset: datetime, window_hours: float, log, mode_kw: dict) -> dict[str, bool]:
    """종료 상태를 따로 기록(종료 이유 설명용)."""
    cov = coverage_from_facts(sess.facts)
    return {
        "candidates_distinguished": bool(res.layers) and len(res.layers[0]) == 1,
        "candidates_indistinguishable": M11.choose("Q3", sess, res, log, mode_kw, onset) is None,
        "coverage_confirmed": cov.complete("ALL", "NEAR") and cov.complete("ALL", "FAR"),
        "user_stopped": sess.stopped,
        "no_useful_question": not explore_questions(sess, onset, window_hours)
        and M11.choose("Q3", sess, res, log, mode_kw, onset) is None,
    }


__all__ = ["Session", "XAnswer", "NewMeal", "choose", "explore_questions", "confirm_questions", "apply_explore",
           "apply_time_unknown", "memory_candidate", "end_state", "analyze12", "NEAR_HOURS", "POLICIES"]

"""M1.1 추가 질문 — 확률 없는 규칙 기반 '기록 확인' 질문 (의료 문진 아님).

질문은 저장된 식사 기록에서 비어 있거나 확인되지 않은 사실만 묻는다(실제 섭취 여부, 먹은 시각, 실제 재료, 기록 안 한 식사).
특정 음식이 원인이라는 답을 유도하지 않는다. 정보이득·확률은 계산하지 않는다(사전 확률이 없음).

선택 방식 (평가에서 비교)
- Q1 고정 순서: 질문 종류 순서(섭취 → 시각 → 재료 → 빠진 식사), 같은 종류는 오래된 기록부터
- Q2 후보 순서: 지금 검토 순서 앞쪽 후보부터(같은 층이면 최근 기록부터)
- Q3 비확률 후보 분할: 가능한 답(가상 답 격자)마다 다시 분석해 '최악의 경우 1순위 묶음 크기'가 가장 작은 질문,
      같으면 서로 다른 결과 수가 많은 질문
- Q4 미확인 사실·상태 변화: 어떤 답이든 검토 층이 바뀔 수 있는 후보 수 + 확인되는 미확인 사실 수가 가장 큰 질문
'모르겠어요'는 아무것도 바꾸지 않는다(부정으로 처리하지 않음). 한 번 물은 질문은 다시 묻지 않는다.
Q3·Q4 는 어떤 답으로도 결과가 바뀌지 않으면 질문을 멈춘다(구별 불가 → 판단 보류 유지).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.services.foodborne_kb import load_kb, load_lexicon_v11
from app.services.symptom_m11 import Candidate, Exposure, Fact, M11Result, analyze, apply_facts

TYPE_ORDER = ("EATEN", "TIME", "INGR", "MISSING")
BURDEN = {"EATEN": 1, "TIME": 2, "INGR": 2, "MISSING": 3}
MAX_QUESTIONS = 5


@dataclass(frozen=True)
class Question:
    qid: str
    qtype: str
    key: str  # 후보 key ('session' = 빠진 식사 질문)
    text: str
    options: tuple[str, ...]


@dataclass(frozen=True)
class Answer:
    value: str  # YES / NO / DK / SAME / ENTER / ADD / SKIP
    times: tuple[tuple[datetime, datetime], ...] = ()
    ingredients: tuple[str, ...] = ()
    new_meal: tuple[str, datetime] | None = None


@dataclass
class Session:
    """질문 상태 (앱: meal_facts 에서 복원 / 평가: 메모리)."""

    base: list[Candidate]
    facts: list[Fact] = field(default_factory=list)
    added: list[Candidate] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)

    def candidates(self) -> list[Candidate]:
        return apply_facts(self.base + self.added, self.facts)


def _active(res: M11Result) -> list:
    return [r for layer in res.layers for r in layer] + list(res.time_unknown)


def generate(sess: Session, res: M11Result) -> list[Question]:
    asked = set(sess.asked) | {f.question_id for f in sess.facts if f.question_id}
    out = []
    lex = load_lexicon_v11()
    for r in _active(res):
        c = r.cand
        if c.parent:  # M1.2 섭취 단위 후보 → 질문은 원래 기록에 대해 묻는다
            c = next((x for x in getattr(sess, "records", sess.candidates)() if x.key == c.parent), c)
        if c.kind == "cook" and c.intake == "UNKNOWN":
            out.append(Question(f"EATEN:{c.key}", "EATEN", c.key, f"'{c.name}'(조리 기록)을 실제로 드셨나요?",
                                ("YES_SAME", "LATER", "NO", "DK")))
        bases = {e.basis for e in c.exposures}
        if ("recorded" in bases) or (c.kind == "cook" and c.intake in ("EATEN", "PARTIAL") and "confirmed" not in bases):
            out.append(Question(f"TIME:{c.key}", "TIME", c.key, f"'{c.name}'은(는) 대략 언제 드셨나요?",
                                ("SAME", "ENTER", "DK")))
        named = any(lex.groups_of(i.name) for i in c.ingredients if i.basis != "PLANNED")
        if c.planned_only or not (named or lex.groups_of(c.name)):
            out.append(Question(f"INGR:{c.key}", "INGR", c.key, f"'{c.name}'에 실제로 들어간 재료를 골라 주세요",
                                ("ENTER", "DK")))
    out.append(Question("MISSING:session", "MISSING", "session", "증상이 시작되기 전에 앱에 기록하지 않은 식사가 있었나요?",
                        ("ADD", "NO", "DK")))
    seen, uniq = set(), []
    for q in out:
        if q.qid not in asked and q.qid not in seen:
            seen.add(q.qid)
            uniq.append(q)
    return uniq


def apply_answer(sess: Session, q: Question, a: Answer, new_key: Callable[[], str]) -> None:
    """답을 사실로 남긴다. '모르겠어요'·건너뛰기는 물었다는 기록만 남긴다(기존 불확실성 유지)."""
    sess.asked.append(q.qid)
    if a.value in ("DK", "SKIP") or (q.qtype == "MISSING" and a.value == "NO"):
        sess.facts.append(Fact(q.key, "ASKED", status="DK" if a.value != "NO" else "NO", question_id=q.qid))
        return
    if q.qtype == "EATEN":
        cand = next(c for c in sess.base + sess.added if c.key == q.key)
        if a.value == "NO":
            sess.facts.append(Fact(q.key, "INTAKE", status="NOT_EATEN", question_id=q.qid))
        elif a.value == "YES_SAME":  # 만들고 바로 먹음 → 조리 시각 = 먹은 시각
            sess.facts.append(Fact(q.key, "INTAKE", status="EATEN", lo=cand.record_at, hi=cand.record_at, question_id=q.qid))
        elif a.times:  # 나중에 먹음(여러 번 가능)
            for lo, hi in a.times:
                sess.facts.append(Fact(q.key, "INTAKE", status="EATEN", lo=lo, hi=hi, question_id=q.qid))
        else:  # 나중에 먹었지만 시각 모름
            sess.facts.append(Fact(q.key, "INTAKE", status="EATEN", question_id=q.qid))
    elif q.qtype == "TIME":
        cand = next(c for c in sess.base + sess.added if c.key == q.key)
        sess.facts = [f for f in sess.facts if not (f.key == q.key and f.fact_type == "INTAKE" and f.lo is None
                                                    and f.status in ("EATEN", "PARTIAL"))]
        times = ((cand.record_at, cand.record_at),) if a.value == "SAME" else a.times
        for lo, hi in times:
            sess.facts.append(Fact(q.key, "INTAKE", status="EATEN", lo=lo, hi=hi, question_id=q.qid))
    elif q.qtype == "INGR":
        sess.facts.append(Fact(q.key, "INGREDIENTS", ingredients=a.ingredients, question_id=q.qid))
    elif q.qtype == "MISSING" and a.value == "ADD" and a.new_meal:
        name, at = a.new_meal
        k = new_key()
        sess.added.append(Candidate(key=f"meal:{k}", kind="meal", ref=k, name=name, record_at=at,
                                    exposures=[Exposure(at, at, "eaten")], ingredients=[], intake="RECORD", item_ids=[k]))
        sess.facts.append(Fact("session", "ASKED", status="YES", question_id=q.qid))


def _hypotheticals(q: Question, sess: Session, onset: datetime) -> list[Answer]:
    """확률 없이 가능한 답을 몇 가지 정해 둔다(가상 답 격자). '모르겠어요'는 결과를 바꾸지 않으므로 넣지 않는다."""
    if q.qtype in ("EATEN", "TIME"):
        c = next(c for c in sess.base + sess.added if c.key == q.key)
        t0 = c.record_at
        if q.qtype == "EATEN":
            span = max(onset - t0, timedelta(0))
            return [Answer("YES_SAME"), Answer("NO")] + [Answer("LATER", times=((t, t),))
                                                          for t in (t0 + span / 2, max(t0, onset - timedelta(hours=1)))]
        if c.kind == "cook":
            span = max(onset - t0, timedelta(0))
            grid = [t0, t0 + span / 2, max(t0, onset - timedelta(hours=1))]
        else:
            grid = [t0, t0 - timedelta(hours=12), t0 - timedelta(hours=36)]
        return [Answer("ENTER", times=((t, t),)) for t in grid]
    if q.qtype == "INGR":
        lex = load_lexicon_v11()
        groups = sorted({g for cause in load_kb().causes for g in cause.group_codes if g != "WATER"})
        return [Answer("ENTER", ingredients=(lex.groups[g][0],)) for g in groups] + [Answer("ENTER", ingredients=())]
    return [Answer("NO")]


def _outcome(res: M11Result) -> tuple:
    return (tuple(frozenset(r.cand.key for r in layer) for layer in res.groups_for_eval()),
            frozenset(r.cand.key for r in res.excluded))


def _rerun(sess: Session, log, mode_kw: dict) -> M11Result:
    return analyze(sess.candidates(), log, **mode_kw)


def choose(strategy: str, sess: Session, res: M11Result, log, mode_kw: dict, onset: datetime) -> Question | None:
    qs = generate(sess, res)
    if not qs:
        return None
    if strategy == "Q1":
        rec = {c.key: c.record_at for c in sess.base + sess.added}
        far = datetime.max.replace(tzinfo=onset.tzinfo)
        return sorted(qs, key=lambda q: (TYPE_ORDER.index(q.qtype), rec.get(q.key, far)))[0]
    pos = {}
    for i, layer in enumerate(res.groups_for_eval()):
        for r in sorted(layer, key=lambda r: -r.cand.record_at.timestamp()):
            pos.setdefault(r.cand.key, (i, len(pos)))
    if strategy == "Q2":
        return sorted(qs, key=lambda q: (pos.get(q.key, (99, 99)), TYPE_ORDER.index(q.qtype)))[0]
    current = _outcome(res)
    scored = []
    for q in qs:
        outcomes = []
        for a in _hypotheticals(q, sess, onset):
            trial = type(sess)(list(sess.base), list(sess.facts), list(sess.added), list(sess.asked))  # M1.2 세션이면 같은 단위로
            apply_answer(trial, q, a, new_key=lambda: "hyp")
            outcomes.append(_rerun(trial, log, mode_kw))
        keys = [_outcome(o) for o in outcomes]
        changes = any(k != current for k in keys)
        if strategy == "Q3":
            worst = max((len(o.groups_for_eval()[0]) if o.groups_for_eval() else 0) for o in outcomes)
            score = (worst, -len(set(keys)), BURDEN[q.qtype])
        else:  # Q4
            moved = set()
            for o in outcomes:
                lay = {r.cand.key: i for i, g in enumerate(o.groups_for_eval()) for r in g}
                lay.update({r.cand.key: -1 for r in o.excluded})
                cur = {r.cand.key: i for i, g in enumerate(res.groups_for_eval()) for r in g}
                moved |= {k for k in set(lay) | set(cur) if lay.get(k) != cur.get(k)}
            score = (-(len(moved) + 1), BURDEN[q.qtype])
        scored.append((changes, score, pos.get(q.key, (99, 99)), q))
    useful = [s for s in scored if s[0]]
    if not useful:
        return None  # 어떤 답으로도 결과가 바뀌지 않음 → 질문 종료
    return sorted(useful, key=lambda s: (s[1], s[2]))[0][3]

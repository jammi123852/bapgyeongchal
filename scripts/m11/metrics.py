"""M1.1 공정 평가 지표 (동점 묶음 기준). 평가 실행 전에 고정한다 — 규칙 원문은 docs/m11/EVAL_PROTOCOL.md.

입력 = 방법별 '검토 순서' 결과: 동점 묶음 목록 groups=[[key, ...], ...] (앞 묶음이 먼저 검토할 대상)
       + excluded(직접 섭취 아님 등으로 후보에서 뺀 key) + 정답 key(None = 음식 아님, '__UNRECORDED__' = 기록 안 됨)
균등 선택 기대값은 '동점 묶음 안에서 아무 순서로 검토한다고 할 때'의 평가상 기대 적중률이며 의료적 확률이 아니다.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

UNRECORDED = "__UNRECORDED__"
BUDGETS = (1, 3, 5)


def abstains(groups: list[list[str]]) -> bool:
    """판단 보류 규칙(고정): 후보 0개 / 1순위 묶음이 3개 이상 / 후보가 2개 이상인데 1순위 묶음이 후보 전체."""
    n = sum(len(g) for g in groups)
    if n == 0:
        return True
    top = len(groups[0])
    return top >= 3 or (n >= 2 and top == n)


@dataclass
class CaseScore:
    evaluable: bool  # 정답이 기록된 음식인 사례
    generated: bool | None  # 정답이 후보 목록(직접 섭취 후보)에 있는가
    wrongly_excluded: bool | None  # 정답이 '직접 섭취 아님' 등으로 빠졌는가
    start: int | None  # 정답 묶음의 첫 자리 (1부터)
    size: int | None  # 정답 묶음 크기
    n_candidates: int
    top_size: int
    sole_top1: bool  # 1순위가 하나뿐인가 (단독 지목)
    abstain: bool
    expected_abstain: bool | None

    def hit_best(self, k: int) -> bool:
        return self.start is not None and self.start <= k

    def hit_worst(self, k: int) -> bool:
        return self.start is not None and self.start + self.size - 1 <= k

    def hit_expected(self, k: int) -> float:
        if self.start is None:
            return 0.0
        return max(0.0, min(1.0, (k - self.start + 1) / self.size))

    @property
    def rank_expected(self) -> float | None:
        return None if self.start is None else self.start + (self.size - 1) / 2

    @property
    def rr_expected(self) -> float:
        if self.start is None:
            return 0.0
        return statistics.mean(1 / r for r in range(self.start, self.start + self.size))

    @property
    def review_worst(self) -> int | None:
        """정답까지 최악의 경우 검토해야 하는 식사 수."""
        return None if self.start is None else self.start + self.size - 1


def score_case(groups: list[list[str]], excluded: list[str], truth: str | None,
               expected_abstain: bool | None = None) -> CaseScore:
    evaluable = bool(truth) and truth != UNRECORDED
    n = sum(len(g) for g in groups)
    top = len(groups[0]) if groups else 0
    start = size = None
    pos = 1
    for g in groups:
        if evaluable and truth in g:
            start, size = pos, len(g)
        pos += len(g)
    return CaseScore(
        evaluable=evaluable,
        generated=(start is not None) if evaluable else None,
        wrongly_excluded=(truth in excluded) if evaluable else None,
        start=start, size=size, n_candidates=n, top_size=top, sole_top1=top == 1,
        abstain=abstains(groups), expected_abstain=expected_abstain,
    )


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 3) if xs else None


def summarize(scores: list[CaseScore]) -> dict:
    ev = [s for s in scores if s.evaluable]
    nt = [s for s in scores if not s.evaluable]
    out = {
        "n_cases": len(scores), "n_evaluable": len(ev), "n_no_truth": len(nt),
        # A 단독 Top1 적중 / B 공동 Top1 포함 / C 1순위 묶음 크기
        "A_sole_top1_hit": sum(s.sole_top1 and s.start == 1 for s in ev),
        "B_joint_top1_incl": sum(s.start == 1 for s in ev),
        "C_top_size_mean": _mean([s.top_size for s in scores]),
        "C_top_size_when_incl": _mean([s.top_size for s in ev if s.start == 1]),
    }
    # D 고정 검토 예산
    for k in BUDGETS:
        out[f"D_top{k}_best"] = sum(s.hit_best(k) for s in ev)
        out[f"D_top{k}_worst"] = sum(s.hit_worst(k) for s in ev)
        out[f"D_top{k}_expected"] = round(sum(s.hit_expected(k) for s in ev), 2)
    out.update({
        # E 평균 순위(찾은 사례만, 기대 순위) / MRR(못 찾으면 0)
        "E_rank_expected_found": _mean([s.rank_expected for s in ev]),
        "E_MRR_expected": round(statistics.mean(s.rr_expected for s in ev), 3) if ev else None,
        # F 후보 수 대비 보존
        "F_candidates_mean": _mean([s.n_candidates for s in scores]),
        "F_retained": sum(bool(s.generated) for s in ev),
        "F_review_worst_mean_found": _mean([s.review_worst for s in ev]),
        # G 판단 보류
        "G_abstain": sum(s.abstain for s in scores),
        "G_abstain_appropriate": sum(s.abstain == s.expected_abstain for s in scores if s.expected_abstain is not None),
        "G_labeled": sum(s.expected_abstain is not None for s in scores),
        # H 후보 생성 단계 누락 / 잘못 뺀 정답
        "H_not_generated": sum(s.generated is False for s in ev),
        "H_wrongly_excluded": sum(bool(s.wrongly_excluded) for s in ev),
        # I 정답 없는 사례: 단독 지목 수 / 보류 수
        "I_no_truth_sole_pick": sum(s.sole_top1 and s.n_candidates > 0 for s in nt),
        "I_no_truth_abstain": sum(s.abstain for s in nt),
    })
    return out

"""QA-02: 날짜 종류(소비기한·제조일 등) 문구와 날짜 위치 연결.

배경: 날짜 숫자를 읽는 인식 모델(PP-OCRv6_medium_rec)은 문자 사전에 한글이 0자라 '소비기한'·'제조일'을 읽지 못한다
(QA-02 확인: 사전 18,708자 중 한글 0). 그래서 날짜 숫자는 기존 모델 그대로 읽고, 종류 문구만 이미 설치된 한국어 인식 모델
(korean_PP-OCRv5_mobile_rec, 이름 읽기에 쓰던 것)로 읽어 날짜와 연결한다.

연결 규칙(보수적 — 애매하면 종류를 정하지 않는다):
1. 같은 줄: 한국어 줄 안에 문구와 날짜가 함께 있으면 기존 keyword_kind 규칙(날짜 앞 문구 우선, '…까지')으로 정한다.
2. 문구만 있는 줄: 같은 높이(세로 겹침 ≥ 50%)에서 오른쪽에 있는 날짜 줄 가운데 가장 가까운 것, 없으면 바로 아래
   (문구 줄 높이의 1.6배 안, 가로 겹침 있음) 가장 가까운 것 하나에만 연결. 같은 거리 후보가 둘 이상이면 연결하지 않는다.
3. 한 날짜(값)에 서로 다른 종류가 붙으면 그 날짜는 '확인 불가'로 둔다.
4. 날짜가 없는 문구는 아무 날짜에도 붙이지 않는다(제조일만 읽힌 사진에서 소비기한을 만들지 않음).
반환: {날짜(date): (kind, source)}. kind ∈ EXPIRY·SELL_BY·BEST_BEFORE·MFG, source ∈ SAME_LINE·SPATIAL_RIGHT·SPATIAL_BELOW.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.services.expiry_parse import KEYWORD_KINDS, find_dates, keyword_kind, normalize_text


@dataclass(frozen=True)
class BoxLine:
    text: str
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def h(self) -> float:
        return max(1.0, self.y2 - self.y1)


def kinds_in(text: str) -> set[str]:
    t = normalize_text(text)
    return {kind for kind, words in KEYWORD_KINDS if any(w in t for w in words if w != "까지")}


def _vov(a: BoxLine, b: BoxLine) -> float:
    inter = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    return inter / min(a.h, b.h)


def _hov(a: BoxLine, b: BoxLine) -> bool:
    return min(a.x2, b.x2) - max(a.x1, b.x1) > 0


def link_kinds(lines: list[BoxLine], today: date | None = None) -> dict[date, tuple[str, str]]:
    found: dict[date, set[tuple[str, str]]] = {}

    def put(d: date, kind: str, src: str) -> None:
        found.setdefault(d, set()).add((kind, src))

    dated = []  # (line, [dates])
    for ln in lines:
        t = normalize_text(ln.text)
        ds = find_dates(t, today)
        if ds:
            dated.append((ln, ds))
            for c in ds:
                k = c.keyword_kind
                if k:
                    put(c.value, k, "SAME_LINE")
    for ln in lines:
        t = normalize_text(ln.text)
        if find_dates(t, today):
            continue
        ks = kinds_in(t)
        if len(ks) != 1:
            continue  # 문구가 없거나 한 줄에 여러 종류 → 위치만으로 정하지 않음
        kind = next(iter(ks))
        right = [(d_ln.x1 - ln.x2, d_ln, ds) for d_ln, ds in dated if _vov(ln, d_ln) >= 0.5 and d_ln.x1 >= ln.x2 - ln.h * 0.5]
        below = [(d_ln.y1 - ln.y2, d_ln, ds) for d_ln, ds in dated if 0 <= d_ln.y1 - ln.y2 + ln.h * 0.3 <= ln.h * 1.6 and _hov(ln, d_ln)]
        for cands, src in ((right, "SPATIAL_RIGHT"), (below, "SPATIAL_BELOW")):
            if not cands:
                continue
            cands.sort(key=lambda x: x[0])
            if len(cands) > 1 and abs(cands[0][0] - cands[1][0]) < ln.h * 0.3:
                break  # 같은 거리 후보 둘 이상 → 연결 안 함
            _, d_ln, ds = cands[0]
            if len({c.value for c in ds}) == 1:  # 그 줄의 날짜가 하나일 때만(여러 날짜면 어느 것인지 모름)
                put(ds[0].value, kind, src)
            break
    out: dict[date, tuple[str, str]] = {}
    for d, s in found.items():
        kinds = {k for k, _ in s}
        if len(kinds) == 1:
            src = sorted(s, key=lambda x: ("SAME_LINE", "SPATIAL_RIGHT", "SPATIAL_BELOW").index(x[1]))[0][1]
            out[d] = (next(iter(kinds)), src)
    return out


def shown_best(cands: list, best):
    """화면에 '가장 그럴듯한 소비기한'으로 보여 줄 후보. 제조일로 확인된 날짜는 보여 주지 않고,
    그때 종류가 소비기한(EXPIRY)인 후보가 정확히 하나면 그것을, 아니면 없음. 자동 저장은 하지 않는다(앱에서 사용자가 고름)."""
    if best is not None and getattr(best, "keyword_kind", None) != "MFG":
        return best
    exp = {c.value: c for c in cands if getattr(c, "keyword_kind", None) == "EXPIRY"}
    return next(iter(exp.values())) if len(exp) == 1 else None

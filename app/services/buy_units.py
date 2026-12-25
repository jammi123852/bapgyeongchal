"""재료 g/ml 표기 → '사는 개수' 환산 (가정에서 흔히 쓰는 근사치, 공식 출처 아님).

식약처 레시피(COOKRCP01)는 재료 양을 대부분 g/ml 로 준다('양파 40g'). 마트에서는 이런
과일·채소·두부·계란류를 낱개·모·단 단위로 판다. 이 표는 "그럼 몇 개를 사면 되는지" 안내용
근사치일 뿐이다 — 농산물유통정보(KAMIS)·식약처 같은 공식 통계가 아니라 사람이 가늠한
household 추정값이며, 실제 무게는 품종·크기마다 다르다.

과일/채소/두부/계란처럼 "낱개로 사는" 품목만 담는다(소고기·쌀·가루류처럼 g 단위 그대로
사는 품목은 넣지 않는다 — 몇 개를 사라는 안내가 의미 없다).

매칭 원칙(§2-16 과 같은 이유로 퍼지 매칭 금지): app.services.ingredients.normalize() 로
이미 정규화된 키와 정확히 같을 때만 쓴다. '사과'→'풋사과' 같은 끝말·포함 매칭은 하지 않는다.

표 구성(2026-10-03): 식약처 COOKRCP01 1,152개 레시피의 '더 필요' 후보(기본 양념 제외
재료 8,995건) 중 g/ml 로 양이 적힌 8,023건(89.2%)을 재료 키로 집계해, 그중 빈도가 높고
낱개 구매가 자연스러운 품목을 선택했다. 사용자가 예시로 든 품목(자두 등, 1,152개 레시피엔
없거나 드묾)도 포함한다.
"""

from __future__ import annotations

import math
import re

# 키: (1단위 평균 무게(g), 단위 이름). 전부 추정값 — 참고용이지 정답 아님.
BUY_UNIT_GRAMS: dict[str, tuple[int, str]] = {
    "양파": (200, "개"),
    "파": (100, "대"),
    "당근": (200, "개"),
    "고추": (10, "개"),
    "청고추": (10, "개"),
    "계란": (50, "개"),
    "메추리알": (10, "개"),
    "두부": (300, "모"),
    "토마토": (150, "개"),
    "방울토마토": (15, "개"),
    "감자": (150, "개"),
    "고구마": (150, "개"),
    "오이": (150, "개"),
    "파프리카": (170, "개"),
    "청피망": (150, "개"),
    "홍피망": (150, "개"),
    "피망": (150, "개"),
    "무": (1000, "개"),
    "표고버섯": (15, "개"),
    "새송이버섯": (50, "개"),
    "양송이버섯": (15, "개"),
    "느타리버섯": (150, "봉"),
    "팽이버섯": (150, "봉"),
    "사과": (250, "개"),
    "배": (550, "개"),
    "자두": (70, "개"),
    "바나나": (100, "개"),
    "레몬": (100, "개"),
    "오렌지": (200, "개"),
    "파인애플": (1000, "개"),
    "애호박": (300, "개"),
    "단호박": (1000, "개"),
    "가지": (150, "개"),
    "브로콜리": (300, "개"),
    "양배추": (1200, "통"),
    "양상추": (500, "통"),
    "배추": (2000, "포기"),
    "시금치": (250, "단"),
    "부추": (200, "단"),
    "쑥갓": (100, "단"),
    "숙주": (300, "봉"),
    "비트": (200, "개"),
    "아스파라거스": (20, "개"),
    "대추": (5, "알"),
    "깻잎": (2, "장"),
    "새우": (15, "마리"),
    "오징어": (250, "마리"),
    "고등어": (400, "마리"),
    "조기": (300, "마리"),
    # 닭고기는 넣지 않는다: 가슴살·다리살 팩으로 사는 품목이라 '가슴살 150g → 약 1마리' 같은 틀린 안내가 나온다 (2026-11-12)
}

# 한 단위의 이 비율보다 적게 필요하면 '약 1통 사기' 대신 조금만 쓴다는 안내로 바꾼다 ('쑥갓 1.3g → 약 1단' 방지)
SMALL_NEED_RATIO = 0.25

_GRAM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|ml|mL|g)(?![a-zA-Z가-힣])")


def parse_grams(amount: str) -> float | None:
    """레시피 양 표기에서 g/ml 수치만 뽑는다('40g (1/4개)' → 40.0). 없으면 None.

    ml 은 물 밀도 기준 g 과 같다고 본다(과일·채소·액체 조미료는 근사로 충분).
    """
    match = _GRAM_RE.search(amount or "")
    if match is None:
        return None
    value = float(match.group(1).replace(",", "."))
    unit = match.group(2).lower()
    return value * 1000 if unit == "kg" else value


def buy_hint(key: str, grams: float) -> str | None:
    """'약 N개 (1개 약 Xg)' — 올림, 최소 1개. 표에 없으면 None."""
    info = BUY_UNIT_GRAMS.get(key)
    if info is None or grams <= 0:
        return None
    unit_grams, unit = info
    if grams < unit_grams * SMALL_NEED_RATIO:
        return f"1{unit}보다 훨씬 적게 필요 (1{unit} 약 {unit_grams}g)"
    count = max(1, math.ceil(grams / unit_grams))
    return f"약 {count}{unit} (1{unit} 약 {unit_grams}g)"


_WEIGHT_UNIT = r"(kg|g|ml|l)"
_RANGE_RE = re.compile(
    rf"(\d+(?:\.\d+)?)\s*{_WEIGHT_UNIT}?\s*~\s*(\d+(?:\.\d+)?)\s*{_WEIGHT_UNIT}(?![a-z가-힣])", re.IGNORECASE
)
_SINGLE_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*{_WEIGHT_UNIT}(?![a-z가-힣])", re.IGNORECASE)
_COUNT_WORDS = "개입|개|통|봉지|봉|모|단|마리|포기|캔|알|장"
_UNIT_COUNT_RE = re.compile(rf"^\s*(\d+)\s*({_COUNT_WORDS})")
_AMOUNT_COUNT_RE = re.compile(rf"(\d+\s*/\s*\d+|\d+(?:\.\d+)?|½|¼|¾)\s*({_COUNT_WORDS})")
_FRACTION_CHARS = {"½": 0.5, "¼": 0.25, "¾": 0.75}


def _to_grams(value: str, unit: str) -> float:
    number = float(value)
    return number * 1000 if unit.lower() in ("kg", "l") else number


def unit_weight_range(price_unit: str) -> tuple[float, float] | None:
    """가격 단위 표기에서 한 단위 무게(g) 범위: '1망(1.5kg)'→(1500,1500), '1단(500~800g)'→(500,800)."""
    m = _RANGE_RE.search(price_unit or "")
    if m:
        low = _to_grams(m.group(1), m.group(2) or m.group(4))
        high = _to_grams(m.group(3), m.group(4))
        return (low, high) if 0 < low <= high else None
    m = _SINGLE_RE.search(price_unit or "")
    if m:
        grams = _to_grams(m.group(1), m.group(2))
        return (grams, grams) if grams > 0 else None
    return None


def _amount_count(amount: str) -> float | None:
    m = _AMOUNT_COUNT_RE.search(amount or "")
    if m is None:
        return None
    raw = m.group(1).replace(" ", "")
    if raw in _FRACTION_CHARS:
        return _FRACTION_CHARS[raw]
    if "/" in raw:
        num, den = raw.split("/")
        return float(num) / float(den) if float(den) else None
    return float(raw)


def use_fraction(key: str, price_unit: str, amount: str) -> tuple[float, float] | None:
    """레시피에 쓰는 양이 가격 한 단위의 몇 배인지 (최소, 최대). 알 수 없으면 None.

    '쓰는 만큼' 금액 안내용 근사다: 무게가 적힌 단위는 무게로, 개수 단위('10개', '1통')는
    레시피의 개수 표기나 BUY_UNIT_GRAMS 의 대략 무게로 환산한다. 단위 무게가 범위면
    무거운 쪽으로 나눈 값이 최소, 가벼운 쪽으로 나눈 값이 최대다.
    """
    grams = parse_grams(amount)
    weights = unit_weight_range(price_unit)
    if weights is not None:
        if grams is None:
            count = _amount_count(amount)
            info = BUY_UNIT_GRAMS.get(key)
            if count is None or info is None:
                return None
            grams = count * info[0]
        return grams / weights[1], grams / weights[0]
    m = _UNIT_COUNT_RE.match(price_unit or "")
    if m is None:
        return None
    per_unit = float(m.group(1))
    count = _amount_count(amount)
    if count is None and grams is not None and key in BUY_UNIT_GRAMS:
        count = grams / BUY_UNIT_GRAMS[key][0]
    if count is None or per_unit <= 0:
        return None
    return count / per_unit, count / per_unit


def buy_hint_for(key: str, amount: str) -> str | None:
    """재료 키 + 레시피 양 표기 → 사는 개수 안내 (모르면 None)."""
    # 이미 개수로 적힌 양('1개(150g)', '1/2모')은 다시 개수로 바꾸면 같은 말 반복이라 안내하지 않는다
    if re.search(r"\d\s*(개|모|대|봉|캔|장|단|송이|쪽|줄기|마리)", amount or ""):
        return None
    grams = parse_grams(amount)
    if grams is None:
        return None
    return buy_hint(key, grams)

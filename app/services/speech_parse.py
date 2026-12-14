"""말로 한 음식 등록 문장 → 음식 목록 (이름 · 기한 · 보관 위치).

소리 → 글자 변환은 폰·브라우저 기본 음성 인식이 한다 (외부 STT 서비스 없음, 2026-10-02 사용자 선택).
여기서는 그 글자만 받아 규칙으로 나눈다. 결과는 후보일 뿐이고 앱이 보여준 뒤 사용자가 저장한다.

예) "두부 내일까지 우유 냉장 일주일 그리고 만두 냉동"
    → [두부 / 내일], [우유 / 7일 뒤 / 냉장], [만두 / 기한 없음 / 냉동]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.core.enums import StorageType

# 음식 사이 구분: 쉼표, '그리고', '하고', '랑', '이랑', '와', '과'(이름 끝 조사)
_SPLIT = re.compile(r"\s*(?:,|，|\.|그리고|또|하고|이랑)\s*")

_NATIVE_DAYS = {"하루": 1, "이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "엿새": 6, "이레": 7, "열흘": 10, "보름": 15}
_NATIVE_NUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_SINO_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9, "십": 10}

_STORAGE = {"냉장": StorageType.FRIDGE, "냉동": StorageType.FREEZER, "실온": StorageType.PANTRY, "상온": StorageType.PANTRY}

# 기한 표현 (뒤의 '까지 / 뒤 / 후 / 남음 / 정도'는 같이 지운다)
_TAIL = r"(?:\s*(?:뒤|후|안|이내|남음|남았어|정도|쯤))?(?:\s*까지)?"
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일" + _TAIL), "md"),
    (re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})" + _TAIL), "md"),
    (re.compile(r"(\d{1,3})\s*(일|주|달|개월)" + _TAIL), "num"),
    (re.compile(r"(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(주|달)" + _TAIL), "native_unit"),
    (re.compile(r"(일|이|삼|사|오|육|칠|팔|구|십)\s*일" + _TAIL), "sino_day"),
    (re.compile(r"(일주일|하루|이틀|사흘|나흘|닷새|엿새|이레|열흘|보름)" + _TAIL), "word"),
    (re.compile(r"(오늘|내일|모레|글피)" + _TAIL), "relative"),
    (re.compile(r"다음\s*주" + _TAIL), "next_week"),
]

# 이름에서 지울 말 (기한·보관 표현을 지운 뒤 남는 군더더기)
_FILLER = re.compile(r"(?:\s|^)(?:소비기한|유통기한|기한|은|는|이|가|을|를|에|보관|이야|이에요|예요|있어|넣어|넣었어|추가|등록|해줘|해 줘)(?=\s|$)")


@dataclass(frozen=True)
class SpokenFood:
    name: str
    expiry_date: date | None
    storage_type: StorageType | None


def _add_months(today: date, months: int) -> date:
    month = today.month - 1 + months
    year = today.year + month // 12
    month = month % 12 + 1
    day = min(today.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30,
                          31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def _expiry(match: re.Match[str], kind: str, today: date) -> date | None:
    if kind == "md":
        month, day = int(match.group(1)), int(match.group(2))
        try:
            value = date(today.year, month, day)
        except ValueError:
            return None
        # 이미 지난 날짜면 내년으로 본다 (예: 12월에 "1월 5일")
        return value if value >= today - timedelta(days=1) else date(today.year + 1, month, day)
    if kind == "num":
        n, unit = int(match.group(1)), match.group(2)
        if unit == "일":
            return today + timedelta(days=n)
        if unit == "주":
            return today + timedelta(weeks=n)
        return _add_months(today, n)
    if kind == "native_unit":
        n, unit = _NATIVE_NUM[match.group(1)], match.group(2)
        return today + timedelta(weeks=n) if unit == "주" else _add_months(today, n)
    if kind == "sino_day":
        return today + timedelta(days=_SINO_NUM[match.group(1)])
    if kind == "word":
        word = match.group(1)
        return today + timedelta(days=7 if word == "일주일" else _NATIVE_DAYS[word])
    if kind == "relative":
        return today + timedelta(days={"오늘": 0, "내일": 1, "모레": 2, "글피": 3}[match.group(1)])
    if kind == "next_week":
        return today + timedelta(weeks=1)
    return None


def _parse_piece(piece: str, today: date) -> SpokenFood | None:
    text = f" {piece.strip()} "
    expiry: date | None = None
    for pattern, kind in _PATTERNS:
        match = pattern.search(text)
        if match:
            expiry = _expiry(match, kind, today)
            text = text[: match.start()] + " " + text[match.end():]
            break
    storage: StorageType | None = None
    for word, value in _STORAGE.items():
        found = re.search(word + r"(?:실|고|보관|에)?", text)
        if found:
            storage = value
            text = text[: found.start()] + " " + text[found.end():]
            break
    text = _FILLER.sub(" ", text)
    name = re.sub(r"\s+", " ", text).strip(" ,.")
    # 이름 끝 조사 정리 ("두부랑" → "두부", "두부를" → "두부"). '와/과/이/가'는 사과·오이·고추가 처럼
    # 음식 이름 끝 글자와 겹쳐서 지우지 않는다
    name = re.sub(r"(?<=[가-힣]{2})(?:랑|을|를|은|는)$", "", name).strip()
    if not name:
        return None
    return SpokenFood(name=name[:60], expiry_date=expiry, storage_type=storage)


_FILLER_WORDS = {"소비기한", "유통기한", "기한", "은", "는", "이", "가", "을", "를", "에", "보관", "이야", "이에요", "예요",
                 "있어", "넣어", "넣었어", "추가", "등록", "해줘"}


def _attr_spans(piece: str) -> list[tuple[int, int]]:
    """기한·보관 표현이 차지하는 글자 범위."""
    spans: list[tuple[int, int]] = []
    for pattern, _ in _PATTERNS:
        for match in pattern.finditer(piece):
            if not any(a < match.end() and match.start() < b for a, b in spans):
                spans.append((match.start(), match.end()))
    for word in _STORAGE:
        for match in re.finditer(word + r"(?:실|고|보관|에)?", piece):
            if not any(a < match.end() and match.start() < b for a, b in spans):
                spans.append((match.start(), match.end()))
    return spans


def _split_items(piece: str) -> list[str]:
    """구분어 없이 이어 말한 경우: 이름 → (기한·보관) → 다시 이름이 나오면 새 음식으로 끊는다."""
    spans = _attr_spans(piece)
    groups: list[str] = []
    current: list[str] = []
    has_name = False
    attr_after_name = False
    for token in re.finditer(r"\S+", piece):
        is_attr = any(a < token.end() and token.start() < b for a, b in spans)
        is_filler = token.group() in _FILLER_WORDS
        if not is_attr and not is_filler:
            if has_name and attr_after_name:
                groups.append(" ".join(current))
                current, attr_after_name = [], False
            has_name = True
        elif is_attr and has_name:
            attr_after_name = True
        current.append(token.group())
    if current:
        groups.append(" ".join(current))
    return groups


def parse_spoken_foods(text: str, today: date) -> list[SpokenFood]:
    """문장 하나 → 음식 목록 (최대 10개). 기한·보관을 못 찾은 항목은 None."""
    pieces = [p for p in _SPLIT.split(text) if p.strip()]
    items = [item for piece in pieces for item in _split_items(piece)]
    foods = [f for f in (_parse_piece(p, today) for p in items) if f is not None]
    return foods[:10]

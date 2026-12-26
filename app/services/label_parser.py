"""포장지 사진 글자 → 나눔 등록 자동 입력값 (이름·소비기한·내용량·알레르기 표시).

원작: 이웃냉장고(https://github.com/minu2246/NeighborFridge) apps/api/src/modules/ocr/label-parser.ts 를
같은 규칙·같은 시험 사례로 파이썬에 옮겼다 (2026-11-24). 규칙 기반이라 결과는 항상 사용자가 확인한다.
글자 인식 자체는 밥경찰 OCR 서버(ocr_service, PaddleOCR)의 /name 이 돌려주는 줄 목록을 쓴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

# 식약처 알레르기 유발물질 표시 대상 → 포장지 표현. 앞의 이름은 원작과 같고, 뒤의 코드는 밥경찰
# app/services/food_knowledge.ALLERGENS 코드(사용자가 정보 화면에서 고른 알레르기와 비교용)
ALLERGENS: dict[str, tuple[str, tuple[str, ...]]] = {
    "알류": ("EGG", ("알류", "난류", "계란", "계라", "달걀", "난백", "난황", "가금류")),  # 계라: OCR 받침 누락
    "우유": ("MILK", ("우유", "유청", "분유", "탈지분유", "전지분유", "연유", "버터", "치즈")),
    "메밀": ("BUCKWHEAT", ("메밀",)),
    "땅콩": ("PEANUT", ("땅콩",)),
    "대두": ("SOY", ("대두", "콩", "두유", "대두유")),
    "밀": ("WHEAT", ("밀", "밀가루", "소맥", "소맥분", "글루텐")),
    "고등어": ("MACKEREL", ("고등어",)),
    "게": ("CRAB", ("게",)),
    "새우": ("SHRIMP", ("새우",)),
    "돼지고기": ("PORK", ("돼지고기", "돼지", "돈육")),
    "복숭아": ("PEACH", ("복숭아",)),
    "토마토": ("TOMATO", ("토마토",)),
    "아황산류": ("SULFITE", ("아황산류", "아황산", "이산화황")),
    "호두": ("WALNUT", ("호두",)),
    "닭고기": ("CHICKEN", ("닭고기", "닭", "계육")),
    "쇠고기": ("BEEF", ("쇠고기", "소고기", "우육")),
    "오징어": ("SQUID", ("오징어",)),
    "조개류": ("SHELLFISH", ("조개류", "조개", "굴", "전복", "홍합")),
    "잣": ("PINE_NUT", ("잣",)),
}
NAME_TO_CODE = {name: code for name, (code, _) in ALLERGENS.items()}
SYNONYM_TO_ALLERGEN = {word: name for name, (_, words) in ALLERGENS.items() for word in words}
SYNONYMS_LONGEST_FIRST = sorted(SYNONYM_TO_ALLERGEN, key=len, reverse=True)

EXPIRY_KEYWORD = re.compile(r"소비기한|유통기한|품질유지기한|까지|EXP", re.I)
MANUFACTURE_KEYWORD = re.compile(r"제조")
ALLERGEN_KEYWORD = re.compile(r"알레르기|알러지|알레르겐|함유")
WEIGHT_KEYWORD = re.compile(r"내용량|중량|용량")
CROSS_CONTAMINATION = re.compile(r"같은\s*(제조)?\s*시설|혼입|사용한\s*제품과")
NAME_LABEL = re.compile(r"^(?:제\s*품\s*명|품\s*명|상\s*품\s*명)\s*[:：]?\s*")
OTHER_LABEL = re.compile(r"^(?:내\s*용\s*량|식품\s*유형|식품의\s*유형|소비기한|원재료|포장재질|품목)")
DATE = re.compile(r"(20\d{2}|\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?")
COMPACT_DATE = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|g|ml|l)(?![a-z])", re.I)
BEFORE_SEPARATOR = re.compile(r"[,·•/()\[\]{}:;.|과와및]")
AFTER_SEPARATOR = re.compile(r"[,·•/()\[\]{}:;.|과와및을를은는이가도]")


@dataclass
class LabelInfo:
    item_name: str | None = None
    expiry_date: str | None = None  # YYYY-MM-DD
    weight_text: str | None = None  # 예: "500g"
    weight_grams: float | None = None  # ml·L 는 1ml≈1g 로 근사
    allergens: list[str] = field(default_factory=list)  # 식약처 표시 이름 (예: '알류')
    allergen_label_found: bool = False  # 표시 문구를 못 찾으면 '없음'이 아니라 '확인 불가'

    @property
    def allergen_codes(self) -> list[str]:
        return [NAME_TO_CODE[name] for name in self.allergens]


def parse_label(text: str) -> LabelInfo:
    lines = [line.strip() for line in re.split(r"\r?\n", text) if line.strip()]
    weight_text, weight_grams = _find_weight(lines)
    allergens, found = _find_allergens(lines)
    return LabelInfo(_find_item_name(lines), _find_expiry(lines), weight_text, weight_grams, allergens, found)


def _find_item_name(lines: list[str]) -> str | None:
    for i, line in enumerate(lines):
        match = NAME_LABEL.match(line)
        if not match:
            continue
        same = line[match.end():].strip()
        value = same or (lines[i + 1].strip() if i + 1 < len(lines) and not OTHER_LABEL.match(lines[i + 1]) else "")
        if value:
            return value[:50]
    return None


def _to_date(year: str, month: str, day: str) -> list[str]:
    y = 2000 + int(year) if len(year) == 2 else int(year)
    try:
        return [date(y, int(month), int(day)).isoformat()]
    except ValueError:  # 13월, 2월 30일 등 OCR 오인식
        return []


def _dates_in(line: str) -> list[str]:
    return [d for m in DATE.finditer(line) for d in _to_date(*m.groups())]


def _compact_dates_in(line: str) -> list[str]:
    return [d for m in COMPACT_DATE.finditer(line) for d in _to_date(*m.groups())]


def _find_expiry(lines: list[str]) -> str | None:
    keyed: list[str] = []
    others: list[str] = []
    for index, line in enumerate(lines):
        if MANUFACTURE_KEYWORD.search(line) and not EXPIRY_KEYWORD.search(line):
            continue  # 제조일자 줄
        dates = _dates_in(line)
        previous_is_label = index > 0 and EXPIRY_KEYWORD.search(lines[index - 1]) and not _dates_in(lines[index - 1])
        if EXPIRY_KEYWORD.search(line) or previous_is_label:
            keyed += dates + _compact_dates_in(line)
        else:
            others += dates
    if keyed:
        return keyed[0]
    return max(others) if others else None  # 키워드가 없으면 가장 늦은 날짜


def _fix_weight_ocr(line: str) -> str:
    """OCR 은 g 를 9 로 자주 읽는다('300g'→'3009'). 내용량 줄에 단위가 하나도 없을 때만 보정."""
    if WEIGHT.search(line):
        return line
    line = re.sub(r"(\d)\s*k9(?!\d)", r"\1kg", line, count=1, flags=re.I)
    return re.sub(r"(\d)9(?!\d)", r"\1g", line, count=1)


def _find_weight(lines: list[str]) -> tuple[str | None, float | None]:
    def keyed_at(index: int) -> bool:
        if WEIGHT_KEYWORD.search(lines[index]):
            return True
        for j in range(index - 1, max(-1, index - 3), -1):
            if len(lines[j]) <= 1:
                continue  # '-' 같은 1글자 줄
            return bool(WEIGHT_KEYWORD.search(lines[j])) and not re.search(r"\d", lines[j])
        return False

    for index, raw in enumerate(lines):
        if not keyed_at(index):
            continue  # 내용량·중량 줄에서 읽은 값만 쓴다 ('탄수화물 79g' 같은 값을 잡지 않게)
        line = _fix_weight_ocr(raw)
        for m in WEIGHT.finditer(line):
            if line[m.end():m.end() + 1] == "당":
                continue  # '100g당 245kcal' 은 영양정보 기준량
            number = re.sub(r",(\d{3})$", r"\1", m.group(1)).replace(",", ".", 1)
            unit = m.group(2).lower()
            grams = float(number) * (1000 if unit in ("kg", "l") else 1)
            if grams < 10:
                continue  # 10g 미만은 오인식으로 본다 (틀린 값보다 빈칸)
            shown = number[:-2] if number.endswith(".0") else number
            return f"{shown}{'L' if unit == 'l' else unit}", grams
    return None, None


def _allergens_in(text: str) -> set[str]:
    s = re.sub(r"\s", "", text)

    def match_at(at: int) -> str | None:
        exact = next((w for w in SYNONYMS_LONGEST_FIRST if s.startswith(w, at)), None)
        if exact:
            return exact
        # 3글자 이상 이름 중 한 글자만 다른 것 (OCR 오인식: '대지고기' → 돼지고기)
        return next((w for w in SYNONYMS_LONGEST_FIRST if len(w) >= 3 and at + len(w) <= len(s)
                     and sum(1 for k, ch in enumerate(w) if s[at + k] != ch) == 1), None)

    found: set[str] = set()
    last_end = -1
    i = 0
    while i < len(s):
        word = match_at(i)
        if word:
            end = i + len(word)
            before = i == 0 or i == last_end or bool(BEFORE_SEPARATOR.match(s[i - 1]))
            after = end >= len(s) or bool(AFTER_SEPARATOR.match(s[end])) or s.startswith("함유", end) \
                or match_at(end) is not None
            if len(word) > 1 or (before and after):  # 한 글자 이름(밀·게·콩…)은 단어 속이면 무시 ('밀봉', '가게')
                found.add(SYNONYM_TO_ALLERGEN[word])
                last_end = end
                i = end
                continue
        i += 1
    return found


def _find_allergens(lines: list[str]) -> tuple[list[str], bool]:
    """'○○ 함유'·'알레르기 유발물질' 줄(과 이어지는 다음 줄)만 본다. 교차오염 안내는 함유가 아니라 제외."""
    index = next((i for i, line in enumerate(lines)
                  if ALLERGEN_KEYWORD.search(line) and not CROSS_CONTAMINATION.search(line)), -1)
    if index < 0:
        return [], False
    label = lines[index]
    following = lines[index + 1] if index + 1 < len(lines) else None
    region = label if ("함유" in label or not following or CROSS_CONTAMINATION.search(following)) else f"{label},{following}"
    found = _allergens_in(region)
    return [name for name in ALLERGENS if name in found], True

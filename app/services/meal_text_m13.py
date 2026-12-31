"""[보존본 — M1.3 원래 파서, M1.4 비교 평가 전용. 앱은 app/services/meal_text.py(M1.4) 를 쓴다] 한 문장 식사 기록 → 확인용 초안 (M1.3, 규칙 기반·로컬 처리, 외부 AI·유료 API 없음). 저장하지 않는다.

지원 범위 (이것만 처리, 나머지는 '해석 못 한 부분'으로 원문과 함께 돌려줌)
- 날짜: 오늘 / 어제 / 그저께·그제 / N일 전 / M월 D일 / D일(이번 달)
- 끼니·때: 아침 / 점심 / 저녁 / 간식 / 야식·밤에 / 새벽  (시간 범위는 입력 편의용 구간, 정확한 시각이 아님)
- 시각: N시(오전·오후) / N시 M분
- 먹다·마시다 계열 동사 앞의 음식 이름(조사 을/를/도/은/는/이/가/랑/하고 제거). '와/과/,/랑/하고'로 나열된 음식은 각각
- 종류 단서: 배달·시켜 → 배달, 사 먹·외식·식당 → 외식, 간식 → 간식, 남은·남긴·다시·데워 → 남은 음식(연결 후보만)
- 일부 섭취: 절반·반·조금·남기고 → 일부
말하지 않은 음식·시각·재료·보관 방법은 만들지 않는다. 날짜를 말하지 않으면 날짜 없음(확인 필요).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SLOTS = {"새벽": (0, 5), "아침": (5, 10), "점심": (11, 14), "저녁": (17, 21), "야식": (21, 24), "밤": (21, 24)}
SLOT_LABEL = {"새벽": "새벽", "아침": "아침", "점심": "점심", "저녁": "저녁", "야식": "야식", "밤": "밤"}
VERB = r"(먹었|먹고|먹음|먹어|먹은|마셨|마시고|마심|마신|시켜\s*먹|사\s*먹|데워\s*먹|해\s*먹|먹엇)"
PARTICLE = re.compile(r"(을|를|도|은|는|이|가|랑|이랑|하고|만|까지|에서|으로|로)$")
STOP = {"나", "저", "제가", "내가", "그리고", "또", "그거", "그것", "남은", "남은거", "남긴", "거", "것",
        "같이", "혼자", "집에서", "회사에서", "밖에서", "배달로", "배달", "시켜", "사", "만든", "만들어", "둔"}
SKIP = {"좀", "다", "다시", "절반", "반", "조금", "많이", "반쯤", "절반만", "조금만", "데워서", "또"}  # 부사: 건너뛰고 계속
FOODLESS = {"밥은", "아무것도"}


@dataclass
class Draft:
    name: str
    day: str | None = None  # YYYY-MM-DD
    day_label: str | None = None
    slot: str | None = None
    precision: str = "UNKNOWN"  # EXACT / RANGE / DATE / UNKNOWN
    lo: datetime | None = None
    hi: datetime | None = None
    origin: str | None = None
    partial: bool = False
    leftover_hint: bool = False
    source_text: str = ""
    notes: list[str] = field(default_factory=list)


def _day(seg: str, today: date) -> tuple[date | None, str | None]:
    if "그저께" in seg or "그제" in seg:
        return today - timedelta(days=2), "그저께"
    if "어제" in seg:
        return today - timedelta(days=1), "어제"
    if "오늘" in seg:
        return today, "오늘"
    m = re.search(r"(\d+)\s*일\s*전", seg)
    if m:
        return today - timedelta(days=int(m.group(1))), f"{m.group(1)}일 전"
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", seg)
    if m:
        try:
            d = date(today.year, int(m.group(1)), int(m.group(2)))
            return (d if d <= today else date(today.year - 1, d.month, d.day)), f"{d.month}월 {d.day}일"
        except ValueError:
            return None, None
    m = re.search(r"(?<!\d)(\d{1,2})\s*일(?!\s*전)", seg)
    if m:
        try:
            d = today.replace(day=int(m.group(1)))
            return (d if d <= today else None), f"{d.day}일"
        except ValueError:
            return None, None
    return None, None


def _clock(seg: str) -> tuple[int, int] | None:
    m = re.search(r"(오전|오후|아침|저녁|밤)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분|\s*반)?", seg)
    if not m:
        return None
    h = int(m.group(2))
    mi = int(m.group(3)) if m.group(3) else (30 if "반" in m.group(0) else 0)
    if m.group(1) in ("오후", "저녁", "밤") and h < 12:
        h += 12
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


def _foods(seg: str) -> list[str]:
    out = []
    for m in re.finditer(VERB, seg):
        before = seg[: m.start()].strip()
        before = re.split(r"(?:고|서|며|니까|는데)\s+", before)[-1] if re.search(r"(고|서)\s", before) else before
        words = re.split(r"\s+", before)
        chunk = []
        for w in reversed(words):
            core = w.strip(",.")
            if not core:
                continue
            if core in SKIP:
                continue
            if core in STOP or any(k in core for k in ("아침", "점심", "저녁", "간식", "야식", "어제", "오늘", "그저께", "그제", "새벽"))\
                    or re.fullmatch(r"\d+\s*(시|분|일|월).*", core) or core in ("오전", "오후"):
                break
            chunk.insert(0, core)
            if PARTICLE.search(core) and len(chunk) > 0 and not core.endswith(("과", "와", "랑", "하고")):
                pass
        text = " ".join(chunk)
        for piece in re.split(r"\s*(?:,|와\s|과\s|랑\s|이랑\s|하고\s|및\s)\s*", text):
            name = PARTICLE.sub("", piece.strip()).strip()
            name = PARTICLE.sub("", name).strip()
            if name and name not in STOP and name not in FOODLESS and len(name) <= 20:
                out.append(name)
    return list(dict.fromkeys(out))


def parse(text: str, now: datetime, tz: ZoneInfo) -> tuple[list[Draft], list[str]]:
    """문장 → 초안 목록, 해석 못 한 조각. 날짜는 앞 조각의 날짜를 이어받는다(예: '어제 점심 …, 저녁에는 …')."""
    local_now = now.astimezone(tz)
    today = local_now.date()
    segs = [s.strip() for s in re.split(r"[.!?\n]|(?<=고)\s(?=(?:오늘|어제|그저께|그제|아침|점심|저녁|야식|밤|간식))|,\s*(?=(?:오늘|어제|그저께|아침|점심|저녁|야식))", text) if s and s.strip()]
    drafts, unparsed = [], []
    last_day: tuple[date | None, str | None] = (None, None)
    for seg in segs:
        verbs = list(re.finditer(VERB, seg))
        if not verbs:
            unparsed.append(seg)
            continue
        prev, slot_inherit, clock_inherit = 0, None, None
        found = False
        for vm in verbs:
            clause = seg[prev: vm.end()]
            prev = vm.end()
            d, dl = _day(clause, today)
            if d is None:
                d, dl = last_day
            else:
                last_day = (d, dl)
            slot = next((k for k in ("새벽", "아침", "점심", "저녁", "야식", "밤") if k in clause), None) or slot_inherit
            clock = _clock(clause) or (clock_inherit if not slot or slot == slot_inherit else None)
            slot_inherit, clock_inherit = slot, clock
            snack = "간식" in clause
            foods = _foods(clause)
            leftover = bool(re.search(r"남은|남긴|다시|데워|만들어\s*둔", clause))
            if not foods and leftover and drafts:  # '남은 거 … 먹었어' → 앞에서 말한 음식의 남은 것
                foods = [drafts[-1].name]
            if not foods:
                continue
            found = True
            origin = ("DELIVERY" if re.search(r"배달|시켜", clause) else "EAT_OUT" if re.search(r"사\s*먹|외식|식당|사\s*왔", clause)
                      else "SNACK" if snack else None)
            partial = bool(re.search(r"절반|반\s*(?:만|정도|쯤)?\s*먹|조금\s*먹|남기고|남겼", clause))
            for name in foods:
                dr = Draft(name=name, source_text=clause.strip(), origin="LEFTOVER" if leftover else origin, partial=partial,
                           leftover_hint=leftover or bool(re.search(r"만든|해\s*먹", clause)),
                           slot=slot or ("간식" if snack else None))
                if d is not None:
                    dr.day, dr.day_label = d.isoformat(), dl
                    if clock:
                        t = datetime.combine(d, time(*clock), tz)
                        dr.precision, dr.lo, dr.hi = "EXACT", t, t
                    elif slot:
                        a, b = SLOTS[slot]
                        lo = datetime.combine(d, time(a), tz)
                        hi = datetime.combine(d, time(23, 59), tz) if b == 24 else datetime.combine(d, time(b), tz)
                        dr.precision, dr.lo, dr.hi = "RANGE", lo, hi
                    else:
                        dr.precision, dr.lo, dr.hi = "DATE", datetime.combine(d, time(0), tz), datetime.combine(d, time(23, 59), tz)
                    if dr.lo and dr.lo > local_now:
                        dr.notes.append("아직 오지 않은 시간이에요 — 날짜·때를 확인해 주세요")
                        dr.precision, dr.lo, dr.hi = "UNKNOWN", None, None
                    elif dr.hi and dr.hi > local_now:
                        dr.hi = local_now
                else:
                    dr.notes.append("날짜를 말하지 않아 시각은 '모름'으로 둬요")
                if partial:
                    dr.notes.append("일부만 먹었다고 이해했어요")
                if dr.leftover_hint:
                    dr.notes.append("직접 만든 음식·남은 음식일 수 있어요 — 기존 조리 기록과 연결할지 골라 주세요")
                drafts.append(dr)
        if not found:
            unparsed.append(seg)
    return drafts, unparsed

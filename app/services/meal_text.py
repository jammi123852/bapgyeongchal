"""한 문장 식사 기록 → 확인용 초안 (M1.4 개정, 규칙 기반, 외부 AI·유료 API 없음). 저장하지 않는다.

처리 위치: 앱이 문장을 우리 백엔드(POST /meal-facts/parse)로 보내고, 서버의 이 규칙 코드가 초안을 만든다.
스마트폰 안에서 오프라인으로 처리하지 않는다. 외부 생성형 AI 로 보내지 않는다. 원문은 로그에 남기지 않는다.

M1.4 에서 고친 구조적 문제(M1.3 보존본: app/services/meal_text_m13.py)
- 부정·계획·조건·불확실 표현: 절(clause)마다 섭취 상태를 정한다. EATEN(먹음) 만 저장 초안, 나머지는
  NOT_EATEN(안 먹음) / PLANNED(먹을 예정) / UNCERTAIN(먹었는지 불확실)로 보여 주고 저장하지 않는다.
  부정의 범위는 그 절의 음식만(예: '치킨은 안 먹고 김밥 먹었어' → 치킨 NOT_EATEN, 김밥 EATEN).
- 시각: 오전 12시 = 0시(자정), 오후·낮 12시 = 정오, '밤 12시' = 다음 날 0시. 오전·오후를 말하지 않은 1~12시는 끼니 단어로만
  정하고, 끼니도 없으면 '오전·오후 확인 필요'(시각을 확정하지 않음). 'N시쯤'은 앞뒤 1시간 구간(정확한 시각 아님).
- 시각·날짜 표현('12시 반', '11월 27일')은 음식 이름에서 먼저 지운다.
- 연도 없는 날짜가 아직 오지 않은 날이면 이전 연도로 바꾸지 않고 '연도 확인 필요'로 둔다. '며칠 전'·'지난번'은 날짜 모름.
- 동사가 빠진 나열('점심엔 짜장면, 저녁엔 탕수육 먹었어'), 음식이 빠진 반복('어제 아침에도 먹었어'), '먹고 남은 X' 를 처리.
말하지 않은 음식·시각·재료·보관 방법은 만들지 않는다. 음식 이름 없이 '점심 먹었어'만 있으면 해석 보류.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SLOTS = {"새벽": (0, 5), "아침": (5, 10), "점심": (11, 14), "낮": (11, 17), "저녁": (17, 21), "야식": (21, 24), "밤": (21, 24)}
SLOT_WORDS = ("새벽", "아침", "점심", "저녁", "야식", "간식", "밤", "낮")
EAT = re.compile(r"(먹|마시|마셨|마신|마실|마셔|마심|드셨|드시)")
WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
NUM_WORD = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}

STATUS_LABEL = {"EATEN": "먹음", "NOT_EATEN": "먹지 않음", "PLANNED": "먹을 예정(아직 안 먹음)", "UNCERTAIN": "먹었는지 확실하지 않음"}

# 절의 섭취 상태 (위에서부터 먼저 맞는 것)
PLAN_RE = re.compile(r"(먹|마시|마실)\S*\s*(?:거야|거예요|거임|게|래|예정|생각)|먹을\s*거|먹을까|먹기로|마시기로|"
                     r"먹으려고(?!\s*했)|마시려고(?!\s*했)|먹고\s*싶|마시고\s*싶|먹자|먹으러")
ATTEMPT_RE = re.compile(r"먹으려다|마시려다|먹으려고\s*했|마시려고\s*했")
NEAR_RE = re.compile(r"뻔")
BELIEF_RE = re.compile(r"줄\s*알았")
NOT_RE = re.compile(r"(?:^|\s)(?:안|못)\s*(?:먹|마|드)|(?:먹|마시)지\s*(?:않|못|말)|빼고|버렸|버림|버리|아무것도|안\s*먹|아니었|아니더라|아니야|아니던|아닌\s*것")
UNC_RE = re.compile(r"먹었는지|마셨는지|(?:먹었|마셨)을\s*(?:수|거|걸)|(?:먹은|먹었던|마신|마셨던)\s*(?:것|거)\s*같|먹은\s*듯|"
                    r"(?:먹었|마셨)나\b|먹었나|마셨나|(?:먹었|마셨)다면|(?:먹으|마시)면|기억\s*(?:이\s*)?안|모르겠|아마|수도\s*있|"
                    r"것\s*같기도|확실하지|기억이\s*안")
PAST_RE = re.compile(r"먹었|먹음|먹엇|마셨|마심|드셨|먹은|마신")
FUTURE_DAY_RE = re.compile(r"내일|모레|이따|이따가|나중에|다음\s*주|오늘\s*밤에\s*\S*\s*먹기로")
# 시각·날짜를 모른다는 말(먹었는지 불확실하다는 뜻이 아님) — 상태 판정 전에 지운다
TIME_UNKNOWN_RE = re.compile(r"(?:몇\s*시인지는?|시간은?|시각은?|날짜는?|언젠지|언제인지|언제였는지)\s*(?:잘\s*)?(?:기억\s*(?:이\s*)?안\s*나는데|"
                             r"모르겠는데|모르는데|모르지만|기억\s*안\s*나지만|기억\s*안\s*나고)")
UNKNOWN_DAY_RE = re.compile(r"며칠\s*전|얼마\s*전|지난번|저번에|예전에|엊그제|언젠지|언제인지|날짜는?\s*기억|주말에")

QTY_UNIT = r"(?:잔|개|줄|그릇|조각|봉지|캔|병|인분|접시|공기|입|번|마리|컵|팩|알|쪽|숟가락|스푼|덩이)"
QTY_RE = re.compile(rf"^(?:한|두|세|네|다섯|여섯|하나|둘|셋|넷|\d+)?{QTY_UNIT}?(?:도|만|씩|을|를|은|는|과|와|랑|이랑|하고)?$")
NUM_ONLY = re.compile(r"^(?:한|두|세|네|다섯|여섯|하나|둘|셋|넷|\d+)(?:도|만|씩)?$")
STOP = {"나", "저", "제가", "내가", "나는", "저는", "그리고", "또", "또는", "그거", "그것", "그게", "거", "것", "게", "건", "같이", "혼자",
        "집에서", "회사", "근처에서", "밖에서", "배달로", "배달", "시켜", "사", "만든", "만들어", "만들어서", "둔", "끓인", "끓여", "끓여서",
        "남은", "남긴", "남은거", "남은건", "데운", "데워", "데워서", "다시", "해서", "해", "있던", "냉장고에", "냉장고에서", "냉동실에",
        "뭐", "뭘", "무엇", "뭔가", "아까", "방금", "조금", "좀", "다", "둘", "모두", "전부", "많이", "대충", "그냥", "사실", "사실은", "아마",
        "반만", "절반", "절반만", "조금만", "반쯤", "반", "안", "못", "또는", "혹시", "가볍게", "간단히", "급하게", "늦게", "일찍", "나머지",
        "같은", "오랜만에", "처음으로", "주문해서", "사서", "사온", "시킨", "산", "식당에서", "편의점에서", "회사에서", "학교에서", "친구랑",
        "친구와", "음식", "음식은", "음식도", "아닌", "같기도", "같아", "같은데", "해", "배달해서", "시켜서", "포장해서", "아니었어", "아니었네", "아니더라", "아니야", "가족이랑", "가족과", "같이서", "저녁으로", "점심으로", "아침으로", "간식으로", "야식으로", "후식으로", "디저트로"}
PROTECT = ("포도", "자두", "떡볶이", "볶이", "말이", "오이", "참외", "바나나", "토마토", "카레", "고구마", "감자", "가지", "녹차", "홍차", "보리차")
PARTICLES = ("이었는데", "였는데", "이었", "였", "이랑", "하고", "에서", "으로", "까지", "부터", "에는", "에도", "이나", "을", "를", "은", "는",
             "도", "만", "랑", "로", "엔", "에")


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
    # M1.4
    status: str = "EATEN"  # EATEN / NOT_EATEN / PLANNED / UNCERTAIN — EATEN 만 저장 초안
    needs: list[str] = field(default_factory=list)  # DAY(날짜 모름) / YEAR(연도 확인) / AMPM(오전·오후 확인) / TIME(시각 확인)
    group: int = 0  # 같은 식사(같은 절의 때)로 말한 음식끼리 같은 번호 — 자동으로 하나로 합치지 않는다
    approx: bool = False  # 'N시쯤' 같은 대략 시각
    made_day: str | None = None  # '어제 만든' 처럼 조리·구매 날짜로 말한 날(먹은 날 아님)


# M1.5: 시각으로 바꿀 수 없는 때 표현 — 음식 이름에서 지우고 시각은 확정하지 않는다
VAGUE_TIME_RE = re.compile(r"해\s*(?:가\s*)?질\s*(?:무렵|녘|때)(?:에)?|해질녘(?:에)?|해\s*뜰\s*(?:무렵|녘)(?:에)?|저녁\s*무렵(?:에)?|새벽녘(?:에)?|"
                           r"오후\s*늦게|늦은\s*오후(?:에)?|이른\s*아침(?:에)?|오전\s*중(?:에)?|오후\s*중(?:에)?")


@dataclass
class Held:
    text: str
    reason: str


@dataclass
class _Clause:
    text: str
    status: str = "EATEN"
    foods: list[str] = field(default_factory=list)
    day: date | None = None
    day_label: str | None = None
    day_flag: str | None = None  # None / YEAR / UNKNOWN / FUTURE
    day_said: bool = False
    clock: tuple[int, int, int] | None = None  # (시, 분, 날짜 이동)
    clock_flag: str | None = None  # AMPM
    approx: bool = False
    slots: list[str] = field(default_factory=list)
    count: int = 1
    has_verb: bool = False
    repeat_marker: bool = False
    made_day: date | None = None
    leftover: bool = False
    vague_time: str | None = None


# ───────────────────────── 날짜 ─────────────────────────

def _norm(text: str) -> str:
    t = re.sub(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?!\d)", r"\1월 \2일", text)
    t = t.replace("정오", "낮 12시").replace("자정", "밤 12시")
    t = re.sub(r"(\d)\s*시\s*(\d)", r"\1시 \2", t)
    return re.sub(r"\s+", " ", t).strip()


def _strip_made_day(c: str, today: date) -> tuple[str, date | None]:
    """'그저께 만든 김치찌개' → 조리 날짜(먹은 날 아님)를 떼어 낸다."""
    m = re.search(r"(오늘|어제|그저께|그제|이틀\s*전|사흘\s*전|\d+\s*일\s*전)\s*(?:에\s*)?(?=(만든|만들어|끓인|산|사\s*온|시킨|남긴|해\s*둔|해\s*놓은))", c)
    if not m:
        return c, None
    d, _, _ = _day(m.group(1), today)
    return c[: m.start()] + " " + c[m.end():], d


def _day(c: str, today: date) -> tuple[date | None, str | None, str | None]:
    """(날짜, 표시, 플래그). 플래그: YEAR(연도 확인 필요) / UNKNOWN(날짜 모름) / FUTURE(아직 오지 않은 날)."""
    m = re.search(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", c)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None, None, "UNKNOWN"
        return (d, f"{d.year}년 {d.month}월 {d.day}일", "FUTURE" if d > today else None)
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", c)
    if m:
        try:
            d = date(today.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None, None, "UNKNOWN"
        if d > today:  # 이전 연도로 자동으로 바꾸지 않는다
            return None, f"{d.month}월 {d.day}일(연도 확인 필요)", "YEAR"
        return d, f"{d.month}월 {d.day}일", None
    if UNKNOWN_DAY_RE.search(c):
        return None, "날짜 모름", "UNKNOWN"
    if re.search(r"그저께|그제|이틀\s*전", c):
        return today - timedelta(days=2), "그저께", None
    if re.search(r"사흘\s*전", c):
        return today - timedelta(days=3), "사흘 전", None
    if re.search(r"나흘\s*전", c):
        return today - timedelta(days=4), "나흘 전", None
    if re.search(r"일주일\s*전", c):
        return today - timedelta(days=7), "일주일 전", None
    m = re.search(r"(\d+)\s*일\s*전", c)
    if m:
        return today - timedelta(days=int(m.group(1))), f"{m.group(1)}일 전", None
    if "어제" in c:
        return today - timedelta(days=1), "어제", None
    if re.search(r"오늘|아까|방금|조금\s*전", c):
        return today, "오늘", None
    m = re.search(r"(지난\s*주|저번\s*주|이번\s*주)?\s*([월화수목금토일])요일", c)
    if m:
        wd = WEEKDAYS[m.group(2)]
        this_monday = today - timedelta(days=today.weekday())
        if m.group(1) and re.match(r"(지난|저번)", m.group(1)):
            d = this_monday - timedelta(days=7) + timedelta(days=wd)
            return d, f"지난주 {m.group(2)}요일({d.month}/{d.day})", None
        d = this_monday + timedelta(days=wd)
        if m.group(1):
            return (None, f"이번 주 {m.group(2)}요일", "FUTURE") if d > today else (d, f"이번 주 {m.group(2)}요일({d.month}/{d.day})", None)
        if d > today:
            d -= timedelta(days=7)
        return d, f"{m.group(2)}요일({d.month}/{d.day})", None
    m = re.search(r"(?<!\d)(\d{1,2})\s*일(?!\s*전)(?!\s*\d)", c)
    if m:
        try:
            d = today.replace(day=int(m.group(1)))
        except ValueError:
            return None, None, "UNKNOWN"
        if d > today:
            return None, f"{d.day}일(어느 달인지 확인 필요)", "YEAR"
        return d, f"{d.month}월 {d.day}일", None
    return None, None, None


def _day_spans(c: str) -> str:
    """음식 이름에서 날짜 표현을 지운다."""
    pats = [r"\d{4}\s*년", r"\d{1,2}\s*월\s*\d{1,2}\s*일(?:에|에는|엔)?", r"(?<!\d)\d{1,2}\s*일(?:\s*전)?(?:에|에는|엔)?",
            r"(?:지난\s*주|저번\s*주|이번\s*주)\s*[월화수목금토일]요일(?:에|에는|엔)?", r"[월화수목금토일]요일(?:에|에는|엔)?",
            r"(?:오늘|어제|그저께|그제|엊그제|이틀|사흘|나흘|일주일|며칠|얼마)(?:\s*전)?(?:에|에는|엔|은|는|도)?",
            r"지난번(?:에)?", r"저번에", r"예전에", r"주말(?:에|에는)?", r"내일(?:은|도)?", r"모레", r"이따(?:가)?", r"나중에", r"다음\s*주(?:에)?",
            r"아까", r"방금", r"조금\s*전(?:에)?"]
    for p in pats:
        c = re.sub(p, " ", c)
    return c


# ───────────────────────── 시각 ─────────────────────────
CLOCK_RE = re.compile(r"(오전|오후|아침|낮|점심|저녁|밤|새벽)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분|\s*(반))?\s*(쯤|경|정도|무렵|즈음)?")


def _clock(c: str, slots: list[str]) -> tuple[tuple[int, int, int] | None, str | None, bool, str]:
    """(시, 분, 날짜 이동), 플래그(AMPM), 대략 여부, 시각 표현을 지운 문장."""
    m = CLOCK_RE.search(c)
    if not m:
        return None, None, False, c
    q, h, mi = m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else (30 if m.group(4) else 0)
    approx = bool(m.group(5)) or bool(re.match(r"\s*(쯤|경|정도|무렵)", c[m.end():]))
    rest = c[: m.start()] + " " + re.sub(r"^\s*(쯤|경|정도|무렵|즈음)?\s*(?:에|에는|엔)?", " ", c[m.end():])
    if q and q not in ("오전", "오후") and q in SLOT_WORDS:
        rest = rest  # 끼니 단어는 아래에서 따로 지운다
    if not (0 <= h <= 24 and 0 <= mi < 60):
        return None, None, False, rest
    shift = 0
    hint = q or next((s for s in slots if s in ("아침", "점심", "저녁", "야식", "밤", "새벽", "낮")), None)
    if h >= 13 or h == 0:
        pass  # 24시간 표기
    elif hint == "오전":
        h = 0 if h == 12 else h
    elif hint == "오후":
        h = 12 if h == 12 else h + 12
    elif hint == "낮" or hint == "점심":
        h = h if h >= 11 else h + 12  # 낮 12시 = 정오, 낮 1시 = 13시
    elif hint in ("저녁", "야식"):
        if h == 12:
            h, shift = 0, 1
        elif h < 12 and h >= 5:
            h += 12
        elif h < 5:
            shift = 1
    elif hint == "밤":
        if h == 12:
            h, shift = 0, 1  # 밤 12시 = 다음 날 0시
        elif h >= 6:
            h += 12
        else:
            shift = 1  # 밤 1~5시 = 다음 날 새벽
    elif hint == "새벽":
        h = 0 if h == 12 else h
    elif hint == "아침":
        if h == 12:
            return None, "AMPM", approx, rest
    else:
        return (h, mi, 0), "AMPM", approx, rest  # 오전·오후 모름 — 시각 확정 안 함
    if h == 24:
        h, shift = 0, shift + 1
    return (h, mi, shift), None, approx, rest


# ───────────────────────── 음식 이름 ─────────────────────────

def _strip_particle(w: str) -> str:
    if any(w == p or w.endswith(p) for p in PROTECT):
        return w
    for p in PARTICLES:
        if w.endswith(p) and len(w) - len(p) >= 1:
            return w[: -len(p)]  # (M1.5) 떼고 남은 이름이 보호 단어로 끝나는 것은 괜찮다 — '떡볶이만' → '떡볶이'
    if w.endswith("가") and len(w) >= 3 and not w.endswith(("가지",)):
        last = w[-2]
        if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 0:  # 받침 없는 글자 뒤 주격 '가'
            return w[:-1]
    return w


def _is_slot_token(w: str) -> bool:
    for s in SLOT_WORDS:
        if w.startswith(s):
            rest = w[len(s):]
            if rest in ("", "에", "엔", "에는", "에도", "은", "는", "도", "으로", "로", "이랑", "랑", "하고", "과", "와", "때", "때는", "부터",
                        "까지", "식사", "밥", "엔가", "쯤"):
                return True
    return False


def _foods_from(region: str) -> list[str]:
    toks = [t for t in re.split(r"\s+", region.strip()) if t]
    pieces: list[list[str]] = [[]]
    for i, t in enumerate(toks):
        t = t.strip(".!?~")
        if not t:
            continue
        more = i < len(toks) - 1
        conn = None
        if t.endswith(","):
            t, conn = t[:-1], ","
        elif more:
            for c in ("이랑", "하고", "랑", "와", "과"):
                if t.endswith(c) and len(t) > len(c):
                    base = t[: -len(c)]
                    if c in ("와", "과") and any(t.endswith(p) for p in PROTECT):
                        break
                    t, conn = base, c
                    break
        if t == "및":
            pieces.append([])
            continue
        if t and not (t in STOP or _is_slot_token(t) or QTY_RE.match(t) or NUM_ONLY.match(t) or t.endswith("에서")
                      or re.fullmatch(r"\d+.*", t)):
            pieces[-1].append(t)
        if conn:
            pieces.append([])
    out = []
    for p in pieces:
        if not p:
            continue
        p[-1] = _strip_particle(p[-1])
        p = [_strip_particle(x) if j == 0 and len(p) > 1 and x.endswith(("은", "는")) else x for j, x in enumerate(p)]
        name = " ".join(x for x in p if x and x not in STOP).strip()
        name = _strip_particle(name) if " " not in name else name
        if name and name not in STOP and len(name) <= 20 and not re.fullmatch(r"[ㄱ-ㅎㅏ-ㅣ]+", name):
            out.append(name)
    return list(dict.fromkeys(out))


def _region(c: str, status: str) -> str:
    """음식 이름을 찾을 부분: 먹다·마시다(또는 빼고·버렸) 앞까지. 동사가 없으면 절 전체(동사 생략 나열)."""
    m = re.search(r"먹은\s*(?:게|건|거는|것은)\s*(\S+?)(?:이었|였|일|인)", c)
    if m:
        return m.group(1)
    cut = None
    for rx in (r"\S*(?:먹|마시|마셨|마신|마실|마셔|마심|드셨|드시)\S*", r"빼고", r"\S*버렸\S*|\S*버림|\S*버리"):
        mm = re.search(rx, c)
        if mm and (cut is None or mm.start() < cut):
            cut = mm.start()
    region = c if cut is None else c[:cut]
    region = re.sub(r"(?:^|\s)(?:안|못)\s*$", " ", region)
    return region


# ───────────────────────── 절 ─────────────────────────

def _clauses(sentence: str) -> list[str]:
    toks = sentence.split(" ")
    out, cur = [], []
    for i, t in enumerate(toks):
        cur.append(t)
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        joined = " ".join(cur)
        if t == "그리고":
            cur.pop()
            if cur:
                out.append(" ".join(cur))
            cur = []
            continue
        if not nxt:
            continue
        if t.endswith(",") and (re.match(r"(오늘|어제|그저께|그제|아침|점심|저녁|야식|밤|간식|새벽|낮|내일|\d)", nxt)):
            out.append(joined.rstrip(","))
            cur = []
        elif t.endswith("빼고"):
            out.append(joined)
            cur = []
        elif EAT.search(joined) and re.search(r"(고|는데|지만|다가|며|서)$", t) and not nxt.startswith(("싶", "있", "말", "했", "하")) and not t.endswith("려고") \
                and not re.fullmatch(r"\S*(데워서|끓여서|사서|시켜서|해서|만들어서)", t):
            out.append(joined)
            cur = []
    if cur:
        out.append(" ".join(cur))
    return [c.strip() for c in out if c.strip()]


def _status(c: str) -> str:
    if PLAN_RE.search(c):
        return "PLANNED"
    if ATTEMPT_RE.search(c):
        return "ATTEMPT"
    if NEAR_RE.search(c):
        return "NOT_EATEN"
    if BELIEF_RE.search(c):
        return "BELIEF"
    if NOT_RE.search(c):
        return "NOT_EATEN"
    if UNC_RE.search(c):
        return "UNCERTAIN"
    if re.search(r"(먹고|마시고|먹으며|먹다가)\s*$", c) and not PAST_RE.search(c):
        return "CONN"
    return "EATEN"


def _analyze(c: str, today: date) -> _Clause:
    cl = _Clause(text=c)
    c2, made = _strip_made_day(c, today)
    cl.made_day = made
    cl.leftover = bool(made) or bool(re.search(r"남은|남긴|남겨|나머지|데워|다시|만들어\s*둔|냉장고에\s*있던|또\s*먹|또\s*마", c))
    c2 = TIME_UNKNOWN_RE.sub(" ", c2)
    vm = VAGUE_TIME_RE.search(c2)
    if vm:
        cl.vague_time = vm.group(0).strip()
        c2 = c2[: vm.start()] + " " + c2[vm.end():]
    d, dl, flag = _day(c2, today)
    cl.day, cl.day_label, cl.day_flag = d, dl, flag
    cl.day_said = d is not None or flag is not None
    cl.status = _status(c2)
    if FUTURE_DAY_RE.search(c2) or flag == "FUTURE":
        if cl.status in ("EATEN", "CONN"):
            cl.status = "PLANNED"
    if flag == "UNKNOWN" and "주말" in c2 and cl.status not in ("EATEN", "CONN"):
        cl.day_label = None
    cl.has_verb = bool(EAT.search(c2)) or bool(re.search(r"빼고|버렸|버림|아니었|아니더라|아니야", c2))
    cl.slots = [s for s in ("새벽", "아침", "점심", "저녁", "야식", "간식", "밤", "낮")
                if re.search(rf"(?:^|\s){s}(?:에|엔|에는|에도|은|는|도|으로|로|이랑|랑|하고|과|와|때|\s|,|$)", c2)]
    if "밤" in cl.slots and "야식" in cl.slots:
        cl.slots.remove("밤")
    clk, cflag, approx, rest = _clock(c2, cl.slots)
    cl.clock, cl.clock_flag, cl.approx = clk, cflag, approx
    m = re.search(r"(한|두|세|네|다섯|\d)\s*번", rest)
    if m and EAT.search(rest):
        cl.count = min(5, NUM_WORD.get(m.group(1), int(m.group(1)) if m.group(1).isdigit() else 1))
        rest = rest[: m.start()] + " " + rest[m.end():]
    cl.repeat_marker = bool(re.search(r"(?:아침|점심|저녁|야식|밤|간식|새벽|낮)(?:에도|도)|\s또\s|^또\s|다시|나머지|남은\s*거|그거", c2))
    rest = _day_spans(rest)
    rest = re.sub(r"(?:지금|그때|그날)\s", " ", rest)
    region = _region(rest, cl.status) if cl.has_verb else rest
    cl.foods = _foods_from(region)
    if re.search(r"아무것도", c2):
        cl.foods = []
    return cl


def parse(text: str, now: datetime, tz: ZoneInfo) -> tuple[list[Draft], list[str]]:
    drafts, held = parse_full(text, now, tz)
    return drafts, [h.text for h in held]


def parse_full(text: str, now: datetime, tz: ZoneInfo) -> tuple[list[Draft], list[Held]]:
    """문장 → 초안 목록(상태 포함), 해석 보류 목록(원문 조각 + 이유)."""
    local_now = now.astimezone(tz)
    today = local_now.date()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s*|\n", _norm(text)) if s and s.strip(" .!?")]
    drafts: list[Draft] = []
    held: list[Held] = []
    last_day: tuple[date | None, str | None, str | None] = (None, None, None)
    group = 0
    prev_cl: _Clause | None = None
    prev_drafts: list[Draft] = []
    for sent in sentences:
        raw_clauses = _clauses(sent.strip(" .!?"))
        cls = [_analyze(c, today) for c in raw_clauses]
        # 동사 없는 나열 절·'먹고' 연결 절은 뒤 절의 상태를 따른다
        for i in range(len(cls) - 1, -1, -1):
            nxt = cls[i + 1].status if i + 1 < len(cls) else None
            if (not cls[i].has_verb and cls[i].foods) or cls[i].status == "CONN":
                cls[i].status = nxt if nxt in ("EATEN", "PLANNED", "UNCERTAIN") else "EATEN"
                if not cls[i].has_verb and nxt is None and not EAT.search(sent):
                    cls[i].status = "NONE"
        if not any(EAT.search(c.text) or re.search(r"빼고|버렸|버림", c.text) for c in cls):
            # 먹는 말이 없는 문장: 앞 문장 음식에 대한 불확실·부정 덧붙임('잘 모르겠어', '안 먹었더라')만 반영
            if prev_drafts and UNC_RE.search(sent):
                for dr in prev_drafts:
                    if dr.status == "EATEN":
                        _set_status(dr, "UNCERTAIN", "뒤에서 확실하지 않다고 하셨어요")
            else:
                held.append(Held(sent, "먹은 음식에 대한 말을 찾지 못했어요"))
            continue
        sent_drafts: list[Draft] = []
        for i, cl in enumerate(cls):
            # 날짜 이어받기
            if cl.day_said:
                last_day = (cl.day, cl.day_label, cl.day_flag)
            day, dl, dflag = (cl.day, cl.day_label, cl.day_flag) if cl.day_said else last_day
            foods = list(cl.foods)
            note_inherit = None
            if not foods and cl.has_verb:
                nxt = cls[i + 1] if i + 1 < len(cls) else None
                if nxt and nxt.foods and re.match(r"\s*(남은|남긴)", _day_spans(nxt.text)):
                    foods, note_inherit = list(nxt.foods), "뒤에 말한 남은 음식을 처음에도 먹었다고 이해했어요"
                elif cl.status in ("NOT_EATEN", "UNCERTAIN") and prev_cl is not None and prev_cl.status in ("ATTEMPT", "BELIEF", "UNCERTAIN", "NOT_EATEN"):
                    for dr in (d for d in sent_drafts + prev_drafts if d.source_text == prev_cl.text):
                        _set_status(dr, cl.status, "뒤에서 " + ("먹지 않았다고" if cl.status == "NOT_EATEN" else "확실하지 않다고") + " 하셨어요")
                    prev_cl = cl
                    continue
                elif cl.repeat_marker and cl.status == "EATEN" and (sent_drafts or prev_drafts):
                    src = [d for d in (sent_drafts or prev_drafts) if d.status == "EATEN"]
                    foods = list(dict.fromkeys(d.name for d in src[-3:]))
                    note_inherit = "앞에서 말한 음식을 다시 먹었다고 이해했어요 — 맞는지 확인해 주세요"
            # '…먹고 남긴 떡볶이'로 문장이 끝나면 남긴 음식을 말한 것이지 다시 먹었다는 말이 아니다
            if foods and not cl.has_verb and i == len(cls) - 1 and i > 0 and re.match(r"\s*(남은|남긴)", _day_spans(cl.text)):
                held.append(Held(cl.text, "남긴 음식이라고만 하셨어요 — 다시 먹었다면 따로 적어 주세요"))
                prev_cl = cl
                continue
            if not foods:
                if cl.has_verb and not re.search(r"아무것도", cl.text):
                    held.append(Held(cl.text, "음식 이름이 없어요 — 무엇을 드셨는지 적어 주세요" if cl.status == "EATEN"
                                     else "어떤 음식인지 알 수 없어요"))
                prev_cl = cl
                continue
            status = {"ATTEMPT": "UNCERTAIN", "BELIEF": "UNCERTAIN", "CONN": "EATEN", "NONE": "UNCERTAIN"}.get(cl.status, cl.status)
            # 같은 글 앞에서 '먹었다'고 한 음식을 뒤 절에서 '안 먹었다'고 고친 경우 → 앞 초안을 고친다(새로 만들지 않음)
            if status in ("NOT_EATEN", "UNCERTAIN"):
                corrected = [d for d in drafts + sent_drafts if d.status == "EATEN" and d.name in foods]
                for d in corrected:
                    _set_status(d, status, "뒤에서 " + ("먹지 않았다고" if status == "NOT_EATEN" else "확실하지 않다고") + " 고쳐 말하셨어요")
                foods = [f for f in foods if f not in {d.name for d in corrected}]
                if not foods:
                    prev_cl = cl
                    continue
            # 끼니 이어받기: 날짜·끼니·시각 모두 안 말한 절만 앞 절의 끼니를 쓴다
            slots = cl.slots
            clock, cflag, approx = cl.clock, cl.clock_flag, cl.approx
            if not slots and clock is None and not cl.day_said and i > 0 and prev_cl is cls[i - 1]:
                slots, clock, cflag, approx = prev_cl.slots, prev_cl.clock, prev_cl.clock_flag, prev_cl.approx
            meal_slots = [s for s in slots if s not in ("간식",)]
            per = meal_slots if len(meal_slots) >= 2 and clock is None else [meal_slots[0] if meal_slots else None]
            group += 1
            for k, slot in enumerate(per):
                if len(per) > 1:
                    group += 1 if k else 0
                for rep in range(cl.count):
                    for name in foods:
                        dr = _make(name, cl, status, day, dl, dflag, slot, "간식" in slots, clock, cflag, approx, tz, local_now)
                        dr.group = group
                        if note_inherit:
                            dr.notes.append(note_inherit)
                        if cl.count > 1:
                            dr.notes.append(f"같은 음식을 {cl.count}번 드셨다고 이해했어요 — 각각 때를 골라 주세요")
                        sent_drafts.append(dr)
                    if cl.count > 1:
                        group += 1
            prev_cl = cl
        drafts.extend(sent_drafts)
        prev_drafts = sent_drafts or prev_drafts
    return drafts, held


def _set_status(dr: Draft, st: str, note: str) -> None:
    dr.status = st
    if note not in dr.notes:
        dr.notes.append(note)
    if st != "EATEN":
        dr.notes.append(f"'{STATUS_LABEL[st]}'(으)로 이해해 저장하지 않아요. 실제로 드셨다면 '먹었어요'로 바꿔 주세요")


def _make(name: str, cl: _Clause, status: str, day: date | None, dl: str | None, dflag: str | None, slot: str | None,
          snack: bool, clock, cflag, approx: bool, tz: ZoneInfo, local_now: datetime) -> Draft:
    c = cl.text
    origin = ("DELIVERY" if re.search(r"배달|시켜|시킨", c) else "EAT_OUT" if re.search(r"사\s*먹|외식|식당|사\s*왔", c)
              else "SNACK" if snack else None)
    partial = bool(re.search(r"절반|반\s*(?:만|정도|쯤)\s*먹|조금\s*먹|남기고|남겼", c))
    dr = Draft(name=name, source_text=c, origin="LEFTOVER" if cl.leftover else origin, partial=partial,
               leftover_hint=cl.leftover or bool(re.search(r"만든|해\s*먹|끓여", c)),
               slot=slot or ("간식" if snack else None), status=status, approx=approx,
               made_day=cl.made_day.isoformat() if cl.made_day else None)
    if status != "EATEN":
        dr.notes.append(f"'{STATUS_LABEL[status]}'(으)로 이해해 저장하지 않아요. 실제로 드셨다면 '먹었어요'로 바꿔 주세요")
    if dflag == "YEAR":
        dr.needs.append("YEAR")
        dr.day_label = dl
        dr.notes.append(f"{dl} — 아직 오지 않은 날이라 어느 해인지 골라 주세요(자동으로 작년으로 바꾸지 않아요)")
    elif dflag == "UNKNOWN":
        dr.needs.append("DAY")
        dr.day_label = "날짜 모름"
        dr.notes.append("날짜를 정확히 말하지 않아 날짜·시각은 '모름'으로 둬요")
    elif dflag == "FUTURE" and status == "EATEN":
        dr.needs.append("DAY")
        dr.notes.append("아직 오지 않은 날이에요 — 날짜를 확인해 주세요")
    if cl.vague_time:
        dr.notes.append(f"'{cl.vague_time}'은(는) 정확한 시각으로 바꾸지 않았어요 — 필요하면 때를 골라 주세요")
    if cl.made_day:
        dr.notes.append(f"{cl.made_day.month}/{cl.made_day.day} 에 만들거나 산 음식이라고 하셨어요(먹은 날과 따로 봐요)")
    if day is not None and dflag is None:
        dr.day, dr.day_label = day.isoformat(), dl
        if clock and cflag != "AMPM":
            h, mi, shift = clock
            t = datetime.combine(day + timedelta(days=shift), time(h, mi), tz)
            if approx:
                dr.precision, dr.lo, dr.hi = "RANGE", t - timedelta(hours=1), t + timedelta(hours=1)
                dr.notes.append(f"{t.strftime('%H:%M')}쯤 — 앞뒤 1시간 범위로 두었어요(정확한 시각 아님)")
            else:
                dr.precision, dr.lo, dr.hi = "EXACT", t, t
            if shift:
                dr.day = (day + timedelta(days=shift)).isoformat()
                dr.notes.append(f"밤 시각이라 {dr.day[5:].replace('-', '/')} {t.strftime('%H:%M')} 로 이해했어요 — 날짜를 확인해 주세요")
        elif clock and cflag == "AMPM":
            dr.needs.append("AMPM")
            h, mi, _ = clock
            dr.notes.append(f"{h}시{f' {mi}분' if mi else ''} — 오전인지 오후인지 골라 주세요(시각을 정하지 않았어요)")
            dr.precision, dr.lo, dr.hi = "DATE", datetime.combine(day, time(0), tz), datetime.combine(day, time(23, 59), tz)
        elif slot and slot in SLOTS:
            a, b = SLOTS[slot]
            dr.precision = "RANGE"
            dr.lo = datetime.combine(day, time(a), tz)
            dr.hi = datetime.combine(day, time(23, 59), tz) if b == 24 else datetime.combine(day, time(b), tz)
        else:
            dr.precision, dr.lo, dr.hi = "DATE", datetime.combine(day, time(0), tz), datetime.combine(day, time(23, 59), tz)
        if dr.lo and dr.lo > local_now:
            if status == "EATEN":
                dr.notes.append("아직 오지 않은 시간이에요 — 날짜·때를 확인해 주세요")
                dr.needs.append("TIME")
            dr.precision, dr.lo, dr.hi = "UNKNOWN", None, None
        elif dr.hi and dr.hi > local_now:
            dr.hi = local_now
    elif day is None and dflag is None and status == "EATEN":
        dr.needs.append("DAY")
        if clock:
            h, mi, _ = clock
            dr.notes.append(f"{h}시{f' {mi}분' if mi else ''}{'(오전·오후 확인 필요)' if cflag == 'AMPM' else ''} 라고 하셨지만 날짜를 말하지 않아 "
                            "시각은 '모름'으로 둬요 — 날짜를 골라 주세요")
        else:
            dr.notes.append("날짜를 말하지 않아 시각은 '모름'으로 둬요")
    if status != "EATEN":
        dr.precision, dr.lo, dr.hi = ("UNKNOWN", None, None) if dr.precision == "EXACT" and status == "PLANNED" else (dr.precision, dr.lo, dr.hi)
    if partial:
        dr.notes.append("일부만 먹었다고 이해했어요")
    if dr.leftover_hint and status == "EATEN":
        dr.notes.append("직접 만든 음식·남은 음식일 수 있어요 — 기존 조리 기록과 연결할지 골라 주세요")
    return dr

"""M6 — 식품별 보관 관리: 국내 식재료 ↔ FoodKeeper 매핑, 보관 구간(이력) 계산, 관리 상태 A~G, 처리 행동 추천.

원칙(지시 11~16절):
- 보관 장소(상온·냉장·냉동)는 실제 식품 온도가 아니다. 실제 온도는 사용자가 잰 값만 쓰고, 일반 냉장고 온도·날씨로 대신하지 않는다.
- 이력이 바뀌어도 앞 구간을 지우지 않는다. 냉동·재가열이 앞의 실온 방치 기록을 없애지 않는다.
- 연속 실온 시간과 누적 실온 시간을 따로 둔다. 공식 원문(2시간)은 '연속'으로 비교하고 누적은 '확인 필요'로만 둔다.
- 소비기한(제품 표시)·안전 권고 기간·냉동 품질 기간을 서로 다른 정보로 둔다. 냉동 기간은 안전 기간으로 쓰지 않는다.
- 시각을 모르면 최소~최대 경과 범위로 비교하고, 기준을 넘었는지 확실하지 않으면 '판단할 수 없음'.
- 안전함·오염 없음·확률·오염률을 만들지 않는다. 막대는 '권장 기간 대비 경과'일 뿐 균 증식량이 아니다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parent.parent / "data"
LOC_KO = {"ROOM": "상온", "FRIDGE": "냉장", "FREEZER": "냉동", "FRIDGE_THAW": "냉장 해동 중", "OTHER": "기타", "UNKNOWN": "보관 위치 모름"}
CAT = {"A": "기록상 권장 조건과 비교 가능", "B": "권장 보관 기간 임박", "C": "권장 기간·소비기한 지남", "D": "공식 권고에서 벗어난 보관 기록",
       "E": "보관 정보가 부족해 판단할 수 없음", "F": "공식 회수 정보 확인 필요", "G": "적용할 공식 기준이 부족함",
       "H": "상온 보관 권장 기간 지남(안전 판정 아님)"}
PRIORITY = ["F", "D", "C", "E", "B", "H", "G", "A"]
HOURS = {"Days": 24, "Weeks": 24 * 7, "Months": 24 * 30, "Years": 24 * 365}  # 월=30일·년=365일로 환산(FoodKeeper 원문은 단위만 줌)
ROOM_LIMIT_H = 2.0


@lru_cache(maxsize=1)
def fk() -> dict:
    d = json.loads((DATA / "foodkeeper_v128.json").read_text(encoding="utf-8"))
    return {"source": d["source"], "by_id": {p["id"]: p for p in d["products"]}}


@lru_cache(maxsize=1)
def guidance() -> dict:
    # M6.1: v2 = v1 원문 + FSIS·FoodSafety.gov 보관본(고온 1시간·냉장 기간 의미·상온 보관 식품)·식약처 손보구가세 (scripts/m61/build_storage_v2.py)
    return json.loads((DATA / "storage_guidance_v2.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def smap() -> dict:
    return json.loads((DATA / "storage_map_v2.json").read_text(encoding="utf-8"))


GENERIC_LEFTOVER = {"id": "GENERIC_LEFTOVER", "names": [], "state": "COMPOSITE", "level": "CONDITIONAL", "level_label": "조건부 대응(일반 남은 음식 지침)",
                    "foodkeeper_ids": [173, 174], "guidance": ["COOKED_NO_ROOM", "LEFTOVER_DAYS", "REHEAT_TOXIN"], "perishable_2h": True, "composite": True}
KIND_TO_ENTRY = {"SOUP": "SOUP_STEW", "NAMUL": "SIDE_DISH", "STIR_FRY": "SIDE_DISH", "BRAISED": "SIDE_DISH", "FRIED": "SIDE_DISH", "KIMCHI": "KIMCHI"}


RAW_STATES = ("RAW_MEAT", "RAW_SEAFOOD", "EGG", "PRODUCE", "DRY")
# M6.1: 이름에 들어 있는 원재료 이름만 보고 원재료 기준을 쓰지 않도록, 복합 음식·조리 표지어를 먼저 본다.
COOKED_PREFIX = ("삶은", "구운", "익힌", "데친", "볶은", "튀긴", "찐", "조리된", "조리한", "남은")
COOKED_SUFFIX = ("구이", "볶음", "조림", "찜", "튀김", "무침", "스테이크", "까스", "커틀릿", "강정", "너겟")
COOKED_BY_RAW = {"RAW_CHICKEN_WHOLE": "COOKED_POULTRY", "RAW_CHICKEN_BREAST": "COOKED_POULTRY", "RAW_CHICKEN_PARTS": "COOKED_POULTRY",
                 "GROUND_CHICKEN": "COOKED_POULTRY", "GROUND_PORK": "COOKED_MEAT", "GROUND_BEEF": "COOKED_MEAT", "PORK_CUTS": "COOKED_MEAT",
                 "BEEF_CUTS": "COOKED_MEAT", "RAW_FISH": "COOKED_FISH", "SHRIMP": "SIDE_DISH", "SHELLFISH": "SIDE_DISH", "OYSTER_SHUCKED": "SIDE_DISH",
                 "EGG_SHELL": "EGG_DISH", "LEAFY": "COOKED_VEG", "CABBAGE": "COOKED_VEG", "CARROT": "COOKED_VEG", "ONION": "COOKED_VEG",
                 "POTATO": "COOKED_VEG", "RICE_DRY": "COOKED_RICE"}


SOUP_TAIL = ("국", "탕")
NOT_SOUP = ("설탕", "사탕", "흑설탕", "황설탕", "백설탕", "중국", "알사탕", "막대사탕")


def _entry(eid: str) -> dict:
    return next(x for x in smap()["entries"] if x["id"] == eid)


# FINAL-2: 밀봉된 즉석밥(무균 포장 제품)은 개봉 전에는 상온 보관 제품으로 본다(포장 표시 보관 방법이 우선). 뜯었거나 데운 뒤·남은 밥은 조리한 밥 기준.
PACKAGED_RICE_NAMES = ("즉석밥", "햇반")
PACKAGED_RICE = {"id": "PACKAGED_RICE_SEALED", "names": [], "state": "CANNED", "level": "NONE",
                 "level_label": "조건부 대응(밀봉 즉석밥 — 포장에 적힌 보관 방법이 우선, 뜯은 뒤에는 조리한 밥 기준)",
                 "foodkeeper_ids": [], "guidance": ["SHELF_STABLE"], "perishable_2h": False, "composite": False}


# QA-02: 복합 음식 이름 끝말(음식 종류). '김치라면'처럼 재료 이름(김치) 뒤에 음식 종류(라면)가 붙으면 재료 기준을 쓰지 않는다.
# 값이 None 인 끝말은 대응하는 공식 식품군 항목이 없는 음식(라면·죽·국수 등) — 조리 기록이 있으면 남은 음식 일반 지침, 없으면 매핑하지 않음(판단 보류).
DISH_HEADS = {"볶음밥": "FRIED_RICE", "비빔밥": "FRIED_RICE", "덮밥": "FRIED_RICE", "주먹밥": "KIMBAP", "김밥": "KIMBAP", "도시락": None,
              "샌드위치": "SANDWICH", "햄버거": "SANDWICH", "버거": "SANDWICH", "토스트": "SANDWICH", "스파게티": "COOKED_PASTA", "파스타": "COOKED_PASTA",
              "카레": "CURRY", "찌개": "SOUP_STEW", "전골": "SOUP_STEW", "피자": "PIZZA", "라면": None, "국수": None, "우동": None, "수프": None,
              "스튜": None, "리조또": None, "죽": None, "전": "SIDE_DISH", "국": "SOUP_STEW", "탕": "SOUP_STEW", "밥": "COOKED_RICE",
              # QA-02 2차(평가 1회 뒤 추가 — 사후 수정으로 표시): 빵·과자·분식 끝말
              "빵": None, "케이크": None, "떡볶이": None, "라멘": None, "푸딩": None, "스무디": None,
              # QA-03: 만든 샐러드(다른 식품 + 샐러드). 공식 식품군 중 맞는 항목이 없어 조리 기록이면 일반 지침, 아니면 판단 보류
              "샐러드": None}
# 음식 이름 별칭(나물)이 들어 있지만 그 자체가 생재료인 이름 — 국·탕 끝말 예외(NOT_SOUP)와 같은 방식
NOT_DISH_ALIAS = {"콩나물": "나물", "숙주": "나물"}
COOKED_OK_STATES = ("COOKED", "COMPOSITE")


def _other_food_in(prefix: str, entry_id: str) -> bool:
    """QA-03: 앞부분에 다른 매핑 항목의 별칭(두 글자 이상)이 있는가 — '감자 샐러드'의 '감자'(감자 항목) ≠ '샐러드'(봉지 샐러드 채소 항목)."""
    for e in smap()["entries"]:
        if e["id"] == entry_id:
            continue
        for a in e["names"]:
            al = "".join(a.split())
            if len(al) >= 2 and al in prefix:
                return True
    return False


# QA-04: 음식 종류 끝말 별칭('샐러드') 앞에 붙어도 같은 식품인 꾸밈말(산지·재배·포장·크기). 이 밖의 앞말이 있으면 그 재료로 만든 음식으로 본다
# ('과일 샐러드'·'콘 샐러드'처럼 앞말이 매핑 표에 없는 경우도 — QA-03 은 앞말이 다른 항목 별칭일 때만 잡았다).
SAME_FOOD_PREFIX = ("유기농", "무농약", "친환경", "국산", "수입", "봉지", "모둠", "믹스", "미니", "대용량", "신선", "세척", "손질", "햇")


def _prefix_same_food(prefix: str, entry_id: str) -> bool:
    t = prefix
    for a in sorted(("".join(x.split()) for x in _entry(entry_id)["names"]), key=len, reverse=True):
        t = t.replace(a, "")
    for w in sorted(SAME_FOOD_PREFIX, key=len, reverse=True):
        t = t.replace(w, "")
    return _UNIT_RE.sub("", t) == ""


def _dish_head(nm: str, alias: str, entry_id: str | None = None) -> str | None:
    """이름 끝의 음식 종류 끝말이 재료 별칭 바깥에 있으면 그 끝말. 별칭이 끝말까지 덮으면(예: '마른 국수'·'냉동볶음밥') None.
    QA-03: 별칭이 음식 종류 끝말 그 자체(예: 봉지 채소 항목의 '샐러드')이고 앞에 다른 식품 별칭이 있으면 그 식품으로 만든 음식으로 본다
    ('감자 샐러드' → 만든 샐러드, '어린잎 샐러드'는 같은 항목 별칭이라 그대로)."""
    if nm in NOT_SOUP:
        return None
    for h in sorted(DISH_HEADS, key=len, reverse=True):
        if len(nm) > len(h) and nm.endswith(h):
            if nm.endswith(alias) and len(alias) >= len(h):
                if alias == h and entry_id and (_other_food_in(nm[: -len(h)], entry_id) or not _prefix_same_food(nm[: -len(h)], entry_id)):
                    return h
                return None
            return h
    return None


# QA-04: 한국어 음식 이름은 끝말이 음식의 정체다. 원재료·제품 별칭이 이름 중간에 있고 그 뒤에 다른 말이 붙으면
# ('양파링'·'감자칩'·'사과즙'·'김치 부침개'·'계란 노른자') 그 재료의 보관 기준을 쓰지 않는다(판단 보류, 조리 기록이면 남은 음식 일반 지침).
# 뒤에 붙어도 같은 식품인 말(부위·손질·용도·단위)만 아래 목록으로 허용한다. 이름 하나하나의 예외가 아니라 '뒷말의 종류'로 가른다.
KEEP_TAIL_WORDS = ("다리살", "가슴살", "우둔살", "살코기", "등심", "안심", "목살", "양지", "사태", "필레", "살",
                   "다진것", "다짐", "채친것", "채썬것", "갈은것", "간것", "썬것", "깐것", "작은것", "큰것", "손질", "세척", "슬라이스",
                   "반마리", "한마리", "마리", "통", "채소", "야채", "믹스", "모둠", "잎", "줄기", "뿌리",
                   "목심", "다짐육", "돈육", "우육", "계육", "포", "소량", "약간", "조금", "적당량")
# 손질 모양 표현('양파작게자른것'·'실파송송썬것'·'등심얇게썬것') — '…것'으로 끝나는 썰기·다지기 표현은 같은 원재료
_PREP_RE = re.compile(r"^[가-힣]{0,4}(썬|자른|다진|간|채친|저민|깍둑썬|으깬)것$")
_UNIT_RE = re.compile(r"\d+(\.\d+)?(kg|g|ml|l|L|개입|개|구|망|봉지|봉|팩|입|마리|근|단|포기|알|줄|모|병|캔|인분|p|P)?")


def _tail_keeps_identity(tail: str, entry: dict) -> bool:
    """별칭 뒤에 붙은 말이 같은 식품을 가리키는가(부위·손질·용도·단위·같은 항목 별칭만으로 이루어짐)."""
    t = re.sub(r"\(.*?\)|\[.*?\]", "", tail)
    t = _UNIT_RE.sub("", t)
    # 같은 항목 별칭, 또는 같은 식품 종류(state) 항목의 별칭('브리 치즈'의 '치즈')은 같은 식품을 더 자세히 부른 것
    same = [x for en in smap()["entries"] if en["id"] == entry["id"] or (en["state"] == entry["state"] and not en.get("composite")) for x in en["names"]]
    for a in sorted(("".join(x.split()) for x in same), key=len, reverse=True):
        t = t.replace(a, "")
    changed = True
    while t and changed:
        changed = False
        if t.endswith("용"):  # 구이용·찌개용·국거리용 — 쓰임새 표시, 원재료 그대로
            t, changed = t[:-1], True
            continue
        for w in sorted(KEEP_TAIL_WORDS, key=len, reverse=True):
            if t.startswith(w):
                t, changed = t[len(w):], True
                break
    return t == "" or bool(_PREP_RE.match(t))


# FINAL-QA: 보관 매핑 표에 항목이 없지만 음식 이름 앞에 와서 '다른 식품'임을 알려 주는 말(매핑 표 별칭은 아래 함수가 따로 본다).
# 한 글자라도 식품 이름인 외래어('콘' = 옥수수 알갱이)만 둔다 — 상표·꾸밈말은 넣지 않는다.
OTHER_FOOD_WORDS = ("콘", "옥수수", "고구마", "단호박")
# 이 규칙은 원재료·단순 제품(생고기·해산물·계란·채소과일·유제품·두부)에만 쓴다. 김치(배추김치·고구마 김치 = 김치 종류)·만두·소시지(속 재료 = 제품 종류)·
# 이미 조리 음식 항목(계란찜·채소볶음·현미밥)은 앞말 재료가 있어도 그 항목 기준이 맞다(1차 전체 이름 감사에서 확인한 퇴보).
MIXED_PREFIX_STATES = ("RAW_MEAT", "RAW_SEAFOOD", "EGG", "PRODUCE", "DAIRY", "TOFU")


def _other_food_prefix(prefix: str, entry: dict) -> bool:
    """이름 끝 별칭 앞말에 같은 항목·같은 종류(state) 별칭을 빼고도 다른 식품 이름(매핑 표의 두 글자 이상 별칭 또는 OTHER_FOOD_WORDS)이 남는가."""
    t = re.sub(r"\(.*?\)|\[.*?\]", "", prefix)
    same = [x for en in smap()["entries"] if en["id"] == entry["id"] or (en["state"] == entry["state"] and not en.get("composite")) for x in en["names"]]
    for a in sorted(("".join(x.split()) for x in same), key=len, reverse=True):
        t = t.replace(a, "")
    if not t:
        return False
    if any(w in t for w in OTHER_FOOD_WORDS):
        return True
    return _other_food_in(t, entry["id"])


STERILIZED_PACK = {"id": "STERILIZED_SEALED", "names": [], "state": "CANNED", "level": "NONE",
                   "level_label": "조건부 대응(멸균 포장 제품 — 포장에 적힌 보관 방법이 우선, 개봉 뒤에는 냉장 식품 기준)",
                   "foodkeeper_ids": [], "guidance": ["SHELF_STABLE"], "perishable_2h": False, "composite": False}


def match_explain(name: str, food_kind: str | None = None, cooked: bool = False, opened: bool = False) -> tuple[dict | None, str]:
    """match_food 와 같은 결과 + 적용 근거 구분(QA-02 감사용).
    근거: EXACT(별칭 전체 일치) · ALIAS_IN_NAME(이름 안 별칭) · COMPOSITE(복합 음식 별칭 우선) · DISH_HEAD(음식 종류 끝말로 식품군)
    · COOKED_MARKER(조리 표지어) · KIND(사용자가 고른 종류) · GENERIC_LEFTOVER(조리 기록 → 남은 음식 일반 지침) · PACKAGED · NONE(공식 기준 없음)."""
    nm = "".join((name or "").split())
    if not cooked and not opened and any(k in nm for k in PACKAGED_RICE_NAMES):
        return dict(PACKAGED_RICE), "PACKAGED"
    # QA-03: '멸균'(멸균우유·멸균 두유 등) 미개봉 제품은 상온 보관 가능한 포장 제품 — 포장 표시가 우선, 개봉 뒤에는 일반 항목(우유 등) 기준
    if not cooked and not opened and "멸균" in nm:
        return dict(STERILIZED_PACK), "PACKAGED"
    hits = []
    for e in smap()["entries"]:
        for a in e["names"]:
            al = "".join(a.split())
            ok = (nm == al) if len(al) == 1 else (al in nm)
            if ok and NOT_DISH_ALIAS.get(nm) == al:
                ok = False
            if not ok and len(al) == 1 and e.get("composite") and al in SOUP_TAIL and nm.endswith(al) and nm not in NOT_SOUP:
                hits.append((99, e, al))  # 계란국·콩나물국·갈비탕 — 끝말이 국·탕이면 국물 음식이 우선(설탕·사탕은 제외)
                continue
            if ok:
                hits.append((len(al), e, al))
    best = max(hits, key=lambda x: x[0]) if hits else None
    # QA-02: 길이가 같고 식품 종류(state)가 다르면 이름 끝 별칭을 우선(한국어 복합 명사는 끝말이 음식 종류: '김치만두' → 만두, 김치 아님).
    # 같은 종류끼리는 예전 순서 그대로('브리 치즈' → 연성 치즈. 평가 1차에서 끝 우선을 모든 경우에 적용해 일반 치즈 180일로 바뀐 퇴보를 고침)
    if best:
        tie = [h for h in hits if h[0] == best[0] and nm.endswith(h[2]) and h[1]["state"] != best[1]["state"]]
        if tie and not nm.endswith(best[2]):
            best = tie[0]
    # FINAL-4: 더 긴 별칭 안에 들어 있는 복합 음식 별칭은 우선하지 않는다('참치 통조림' 안의 '조림' ≠ 반찬 조림)
    comp = [h for h in hits if h[1].get("composite") and not (best and h[2] in "".join(best[2].split()) and h[2] != best[2])]
    if best and not best[1].get("composite") and comp:
        best = max(comp, key=lambda x: x[0])
    elif best and best[1].get("composite"):
        # QA-02(사후): 복합 음식 별칭이 여럿이면 이름 끝(음식 종류)을 우선 — '소불고기 덮밥' → 덮밥(밥 재가열 지침), 불고기 아님
        tail = [h for h in comp if h[0] == 99 or nm.endswith(h[2])]
        if tail and not (best[0] == 99 or nm.endswith(best[2])):
            best = max(tail, key=lambda x: x[0])
    e = best[1] if best else None
    basis = "NONE" if e is None else ("COMPOSITE" if e.get("composite") else "EXACT" if nm == best[2] else "ALIAS_IN_NAME")
    # QA-02(사후): '냉동'으로 시작하는 조리·복합 음식 이름(조리 기록 없음)은 냉동 제품 — '냉동 김치볶음밥' ≠ 남은 볶음밥 4일
    if not cooked and nm.startswith("냉동") and e is not None and e["state"] in COOKED_OK_STATES:
        return dict(_entry("FROZEN_PRODUCT")), "FROZEN_MARKER"
    if e is not None and e["state"] in RAW_STATES and not cooked:
        marked = any(nm.startswith(p) or p in nm[:4] for p in COOKED_PREFIX) or any(nm.endswith(sfx) or sfx in nm for sfx in COOKED_SUFFIX)
        if marked and e["id"] in COOKED_BY_RAW:
            c = dict(_entry(COOKED_BY_RAW[e["id"]]))
            c.update({"level": "CONDITIONAL", "level_label": "조건부 대응(조리 표지어로 조리 식품 기준)", "derived_from": e["id"]})
            return c, "COOKED_MARKER"
    # QA-02: 재료 별칭이 이름 안에만 있고 이름 끝이 다른 음식 종류(라면·전·만두 아님 등)면 재료 기준을 쓰지 않는다.
    if e is not None and not e.get("composite"):
        h = _dish_head(nm, best[2], e["id"])
        if h:
            tgt = DISH_HEADS[h]
            if tgt:
                c = dict(_entry(tgt))
                c.update({"level": "CONDITIONAL", "level_label": f"조건부 대응(음식 이름 끝말 '{h}'로 식품군 기준)", "derived_from": e["id"], "dish_head": h})
                return c, "DISH_HEAD"
            if cooked:
                return GENERIC_LEFTOVER, "GENERIC_LEFTOVER"
            return None, "NONE"
    # QA-04: 원재료·제품 별칭 뒤에 같은 식품이 아닌 말이 붙으면(양파링·감자칩·사과즙·김치 부침개) 그 재료 기준을 쓰지 않는다.
    if e is not None and not e.get("composite") and basis == "ALIAS_IN_NAME":
        i = nm.rfind(best[2])
        tail = nm[i + len(best[2]):] if i >= 0 else ""
        if tail and not _tail_keeps_identity(tail, e):
            if food_kind not in KIND_TO_ENTRY:
                return (GENERIC_LEFTOVER, "GENERIC_LEFTOVER") if cooked else (None, "PRODUCT_TAIL")
            e = None
    # FINAL-QA: 원재료·제품 별칭이 이름 끝에 있어도 그 앞말에 '다른 식품' 이름이 있으면('콘치즈'·'감자치즈'·'계란두부'·'참치감자')
    # 두 식품을 합친 음식으로 보고 끝말 재료의 보관 기준을 쓰지 않는다(판단 보류, 조리 기록이면 남은 음식 일반 지침).
    # 상표·인증·꾸밈말('서울우유'·'무항생제 계란'·'크림치즈')은 식품 이름이 아니라서 그대로 둔다. 이름별 예외가 아니라 '앞말이 식품인가'로 가른다.
    if e is not None and not e.get("composite") and basis == "ALIAS_IN_NAME" and food_kind not in KIND_TO_ENTRY and e["state"] in MIXED_PREFIX_STATES:
        i = nm.rfind(best[2])
        if i > 0 and nm.endswith(best[2]) and _other_food_prefix(nm[:i], e):
            return (GENERIC_LEFTOVER, "GENERIC_LEFTOVER") if cooked else (None, "MIXED_PREFIX")
    if food_kind in KIND_TO_ENTRY:
        k = _entry(KIND_TO_ENTRY[food_kind])
        # 사용자가 고른 종류(구조화된 정보)가 이름 속 재료보다 우선. 단 종류 항목이 복합 음식일 때만(김치 종류 = 김치 항목은 그대로)
        if e is None or (not e.get("composite") and k.get("composite")):
            e, basis = k, "KIND"
    # QA-02: 조리 기록(남은 음식·요리)이면 조리·복합 음식 항목만 쓴다. 발효·유제품·냉동 제품·통조림·가공육 등 원래 제품 기준(예: 김치 180~360일)은
    # 조리 후 남은 음식에 적용하지 않는다(예전에는 생식품만 걸렀다).
    if cooked and (e is None or e["state"] not in COOKED_OK_STATES):
        return GENERIC_LEFTOVER, "GENERIC_LEFTOVER"
    return e, basis


PERISHABLE_INGREDIENT_STATES = ("RAW_MEAT", "RAW_SEAFOOD", "EGG", "DAIRY", "TOFU", "RTE")


def perishable_ingredient_in(name: str) -> bool:
    """QA-04: 보관 기준을 보류한 이름(예: '닭가슴살말이'·'두부스테이크') 안에 냉장이 필요한 원재료·제품 별칭(두 글자 이상)이 있는가.
    기간은 만들지 않고, 위치를 모를 때 '확인 필요'로 두는 데만 쓴다(뒷말 규칙으로 기준을 보류해도 냉장 필요 신호는 잃지 않게)."""
    nm = "".join((name or "").split())
    for e in smap()["entries"]:
        if e["state"] in PERISHABLE_INGREDIENT_STATES or (e.get("perishable_2h") and not e.get("composite")):
            if any(len(al) >= 2 and al in nm for al in ("".join(a.split()) for a in e["names"])):
                return True
    return False


def match_food(name: str, food_kind: str | None = None, cooked: bool = False, opened: bool = False) -> dict | None:
    """냉장고 이름 → 매핑 항목. 긴 별칭부터 비교, 한 글자 별칭은 이름 전체가 같을 때만. 조리 음식인데 생식품 항목이 걸리면 일반 남은 음식 지침.
    M6.1: 걸린 항목 가운데 복합 음식 항목이 있으면 그것이 우선(닭가슴살 샌드위치 ≠ 생닭 가슴살). 생식품 항목만 걸렸는데 이름에 조리 표지어가 있으면
    조리 식품 항목으로 바꾸고 '조건부'로 표시(derived_from).
    QA-02: 조리 기록이면 조리·복합 음식 항목만, 이름 끝 음식 종류가 재료 별칭 밖이면 재료 기준 대신 식품군(또는 기준 없음), 같은 길이면 끝 별칭 우선.
    상세 규칙·근거 구분은 match_explain."""
    return match_explain(name, food_kind, cooked, opened)[0]


def _rng(c: dict | None) -> tuple[float | None, float | None, str | None]:
    if not c:
        return None, None, None
    m = c.get("metric")
    if m in HOURS and (c.get("min") is not None or c.get("max") is not None):
        mn = c.get("min") if c.get("min") is not None else c.get("max")
        mx = c.get("max") if c.get("max") is not None else c.get("min")
        return float(mn) * HOURS[m], float(mx) * HOURS[m], m
    return None, None, m  # Not Recommended / Package use-by date / When Ripe / Indefinitely


def fk_range(entry: dict, cond_keys: list[str]) -> dict:
    """매핑된 FoodKeeper 품목들의 해당 조건 범위. 품목이 여럿이면 가장 짧은 최소~가장 긴 최대(상위 식품군 범위)로 묶고 그렇다고 표시."""
    rows = []
    # 가장 앞선(조건에 가장 맞는) 키를 가진 품목만 쓴다 — 개봉 후 기준이 있는 품목과 구매 기준만 있는 품목을 섞지 않는다
    avail = [k for k in cond_keys if any(k in (fk()["by_id"].get(pid) or {}).get("conditions", {}) for pid in entry.get("foodkeeper_ids", []))]
    cond_keys = avail[:1]
    for pid in entry.get("foodkeeper_ids", []):
        p = fk()["by_id"].get(pid)
        if not p:
            continue
        for k in cond_keys:
            if k in p["conditions"]:
                mn, mx, metric = _rng(p["conditions"][k])
                rows.append({"id": pid, "name": f"{p['name']}" + (f" ({p['subtitle']})" if p.get("subtitle") else ""), "cond": k,
                             "min_h": mn, "max_h": mx, "metric": metric, "raw": p["conditions"][k]})
                break
    num = [r for r in rows if r["min_h"] is not None]
    special = sorted({r["metric"] for r in rows if r["min_h"] is None and r["metric"]})
    return {"rows": rows, "min_h": min((r["min_h"] for r in num), default=None), "max_h": max((r["max_h"] for r in num), default=None),
            "special": special, "multi": len({r["id"] for r in rows}) > 1}


# ───────────────────────── 보관 구간 ─────────────────────────

HOT_C = 32.2  # FSIS 'above 90 °F'. 사용자가 직접 잰 주변 온도에만 쓴다(장소·날씨로 대신하지 않음)
HOT_LIMIT_H = 1.0


@dataclass
class Change:
    location: str
    lo: datetime | None  # 실제 바뀐 때 범위(모르면 lo=None)
    hi: datetime | None
    basis: str  # USER_GIVEN / CONFIRMED_NOW / PRESSED / UNKNOWN / REGISTERED
    source: str = "storage_event"
    temp_c: float | None = None
    hot: str | None = None  # M6.1: '특별히 더운 곳이었나요'(선택 질문) 답 YES/NO/DK. 온도 값이 아니다


@dataclass
class Seg:
    location: str
    start_lo: datetime | None
    start_hi: datetime | None
    end_lo: datetime | None
    end_hi: datetime | None
    basis: str
    temp_c: float | None = None
    hot: str | None = None

    def dur(self) -> tuple[float, float | None]:
        """(최소 시간, 최대 시간). 시작을 전혀 모르면 최대는 None."""
        if self.start_hi is None or self.end_lo is None:
            mn = 0.0
        else:
            mn = max(0.0, (self.end_lo - self.start_hi).total_seconds() / 3600)
        mx = None if self.start_lo is None or self.end_hi is None else max(0.0, (self.end_hi - self.start_lo).total_seconds() / 3600)
        return mn, mx

    def key(self) -> str:
        """보관 구간 식별자(위치 + 시작 시각). 구간별 질문 답을 이 구간에만 붙인다."""
        t = self.start_hi or self.start_lo
        return f"{self.location}@{t.astimezone(UTC).isoformat(timespec='seconds') if t else 'unknown'}"

    def after(self, t_lo: datetime | None, t_hi: datetime | None) -> tuple[float, float | None]:
        """이 구간 가운데 시각 t(∈[t_lo, t_hi]) 이후 부분의 (최소, 최대) 시간. 개봉·해동 완료 뒤 기간 계산용."""
        if t_lo is None and t_hi is None:
            return 0.0, self.dur()[1]  # 기준 시각을 모르면 최소 0(임의로 정하지 않음)
        if self.start_hi is None or self.end_lo is None:
            mn = 0.0
        else:
            st = max(self.start_hi, t_hi) if t_hi else self.start_hi
            mn = max(0.0, (self.end_lo - st).total_seconds() / 3600)
        if self.start_lo is None or self.end_hi is None or t_lo is None:
            mx = None if (self.start_lo is None or self.end_hi is None) else max(0.0, (self.end_hi - self.start_lo).total_seconds() / 3600)
        else:
            mx = max(0.0, (self.end_hi - max(self.start_lo, t_lo)).total_seconds() / 3600)
        return mn, mx


def segments(changes: list[Change], now: datetime, end: datetime | None = None) -> list[Seg]:
    """위치 변경을 순서대로 구간으로. 앞 구간을 지우지 않는다. end = 다 쓴·버린·조리한 때(있으면)."""
    cs = sorted(changes, key=lambda c: (c.hi or c.lo or datetime.min.replace(tzinfo=UTC)))
    out: list[Seg] = []
    for i, c in enumerate(cs):
        nxt = cs[i + 1] if i + 1 < len(cs) else None
        e_lo, e_hi = (nxt.lo, nxt.hi) if nxt else ((end, end) if end else (now, now))
        if nxt and nxt.lo is None:  # 다음 변경이 '누른 시각 이전'만 알면, 이 구간 끝은 이 변경 이후~누른 시각
            e_lo = c.hi or c.lo
        out.append(Seg(c.location, c.lo, c.hi, e_lo, e_hi, c.basis, c.temp_c, c.hot))
    return out


def cut_changes(changes: list[Change], cutoff: datetime) -> tuple[list[Change], list[Change]]:
    """M6.1 분석 기준 시점(실제 섭취·조리에 사용한 때) 이전에 확실히 일어난 변경과, 기준 시점 앞뒤가 불확실한 변경을 나눈다.
    기준 시점 뒤의 변경은 버린다(미래 정보 누출 방지)."""
    before: list[Change] = []
    unsure: list[Change] = []
    for c in changes:
        if c.hi is not None and c.hi <= cutoff:
            before.append(c)
        elif c.lo is not None and c.lo > cutoff:
            continue
        else:
            unsure.append(c)  # 때 모름 · 범위가 기준 시점을 걸침
    return before, unsure


def segments_until(changes: list[Change], cutoff: datetime) -> tuple[list[Seg], int]:
    """기준 시점까지 잘라 낸 보관 구간 + 앞뒤가 불확실해 뺀 변경 수."""
    before, unsure = cut_changes(changes, cutoff)
    return segments(before, cutoff, end=cutoff), len(unsure)


# ───────────────────────── 관리 상태 ─────────────────────────

@dataclass
class Finding:
    code: str
    cat: str
    text: str
    rules: list[str] = field(default_factory=list)


def _fmt_h(h: float | None) -> str:
    if h is None:
        return "모름"
    if h < 48:
        return f"{h:.0f}시간" if h >= 1 else f"{h * 60:.0f}분"
    return f"{h / 24:.1f}일".replace(".0일", "일")


def _sum(parts: list[tuple[float, float | None]]) -> tuple[float, float | None]:
    return sum(p[0] for p in parts), (None if any(p[1] is None for p in parts) else sum(p[1] for p in parts))


HOT_ASK = {"id": "HOT_ENV", "text": "그때 차 안·야외·난방기 옆처럼 특별히 더운 곳이었나요?", "optional": True,
           "options": [["YES", "네"], ["NO", "아니요"], ["DK", "모르겠어요"]],
           "why": "공식 권고는 32.2℃(90°F)가 넘는 곳에서 1시간 기준을 따로 둬요. 온도를 잴 필요는 없어요."}


def evaluate(entry: dict | None, segs: list[Seg], *, now: datetime, anchor: tuple[datetime | None, datetime | None, str],
             opened: bool = False, expiry: date | None = None, recall_level: str | None = None, cooked: bool = False,
             tz: ZoneInfo = ZoneInfo("Asia/Seoul"), opened_at: tuple[datetime | None, datetime | None] | None = None,
             thaw_done: tuple[datetime | None, datetime | None] | None = None, unsure_changes: int = 0) -> dict:
    """anchor = (시작 가장 이른 때, 가장 늦은 때, 근거 설명) — 구매·조리·해동 완료 등 FoodKeeper 기간의 시작.
    M6.1: opened_at = 개봉 시각 범위(개봉 후 기간은 이때부터), thaw_done = 해동 완료 시각 범위(해동 후 기간은 이때부터),
    unsure_changes = 분석 기준 시점 앞뒤가 불확실해 뺀 보관 변경 수."""
    F: list[Finding] = []
    bars: list[dict] = []
    asks: list[dict] = []
    # M6.3: 첫 구간 시작을 모르면(등록 전) 구매·조리 시작(anchor) 이후라는 것만 쓴다 — 최대 경과를 '모름'으로 두지 않음
    if segs and segs[0].start_lo is None and anchor[0] is not None and (segs[0].start_hi is None or anchor[0] <= segs[0].start_hi):
        s0 = segs[0]
        segs = [Seg(s0.location, anchor[0], s0.start_hi, s0.end_lo, s0.end_hi, s0.basis, s0.temp_c, s0.hot)] + list(segs[1:])
    if recall_level in ("A", "B"):
        F.append(Finding("RECALL", "F", "공식 회수·판매중지 공고와 같은 제품일 수 있어요. 공고 원문을 확인해 주세요.", ["RECALL_THROW"]))
    if expiry is not None and expiry < now.astimezone(tz).date():
        F.append(Finding("LABEL_EXPIRED", "C", f"제품에 표시된 소비기한({expiry.isoformat()})이 지났어요.", []))
    if not segs or all(s.location == "UNKNOWN" for s in segs):
        F.append(Finding("NO_LOCATION", "E", "보관 위치 기록이 없어 공식 권고와 비교할 수 없어요.", []))
    if unsure_changes:
        F.append(Finding("STORAGE_ORDER_UNCERTAIN", "E", f"보관 기록 {unsure_changes}건은 먹은 때보다 앞인지 뒤인지 확실하지 않아 비교에서 뺐어요.", []))
    perish = bool(entry and entry.get("perishable_2h"))
    room = [(s, *s.dur()) for s in segs if s.location == "ROOM"]
    for s, mn, mx in room:
        if not perish:
            continue
        if s.temp_c is not None and s.temp_c > HOT_C:  # 직접 잰 주변 온도만
            if mn >= HOT_LIMIT_H:
                F.append(Finding("ROOM_HOT_OVER_1H", "D", f"직접 잰 주변 온도 {s.temp_c:g}℃(32.2℃ 초과)에서 {_fmt_h(mn)} 이상 둔 기록이 있어요"
                                 "(공식 권고: 90°F 넘는 곳에서는 1시간을 넘기지 않기).", ["HOT_1H"]))
            elif mx is None or mx >= HOT_LIMIT_H:
                F.append(Finding("ROOM_HOT_MAYBE_OVER_1H", "E", f"직접 잰 주변 온도 {s.temp_c:g}℃에서 둔 시간이 {_fmt_h(mn)}~{_fmt_h(mx)}로 1시간을 넘었는지 확실하지 않아요.",
                                 ["HOT_1H"]))
            continue
        if mn >= ROOM_LIMIT_H:
            F.append(Finding("ROOM_OVER_2H", "D", f"상온에 이어서 {_fmt_h(mn)} 이상 둔 기록이 있어요(공식 권고: 2시간 넘게 두지 않기).", ["COOKED_NO_ROOM", "HOT_1H"]))
        elif mx is None or mx >= ROOM_LIMIT_H:
            F.append(Finding("ROOM_MAYBE_OVER_2H", "E", f"상온에 둔 시간이 {_fmt_h(mn)}~{_fmt_h(mx)}로 2시간을 넘었는지 확실하지 않아요.", ["COOKED_NO_ROOM"]))
        if mn < ROOM_LIMIT_H and (mx is None or mx >= HOT_LIMIT_H):
            if s.hot == "YES":
                F.append(Finding("HOT_ENV_UNCERTAIN", "E", "특별히 더운 곳이었다고 답했어요. 실제 온도를 몰라 32.2℃(90°F) 넘는 곳의 1시간 기준에 해당하는지 확정하지 않아요.",
                                 ["HOT_1H"]))
            elif s.hot is None:
                asks.append({**HOT_ASK, "segment": s.key()})
    if perish and room and all(mx is not None and mx < ROOM_LIMIT_H and (s.temp_c is None or s.temp_c <= HOT_C) for s, _, mx in room) \
            and not any(s.hot == "YES" for s, _, _ in room):
        F.append(Finding("ROOM_UNDER_2H", "A", f"상온에 둔 시간이 매번 2시간 미만으로 기록됐어요(가장 길게 {_fmt_h(max(mx for _, _, mx in room))}).", ["COOKED_NO_ROOM"]))
    if perish and room:
        tot_min = sum(mn for _, mn, _ in room)
        if tot_min >= ROOM_LIMIT_H and not any(f.code in ("ROOM_OVER_2H", "ROOM_HOT_OVER_1H") for f in F):
            F.append(Finding("ROOM_CUMULATIVE", "E", f"상온에 둔 시간을 모두 더하면 {_fmt_h(tot_min)} 이상이에요. 공식 원문은 누적 기준을 따로 정하지 않아 확인이 필요해요.",
                             ["COOKED_NO_ROOM"]))
    for i, s in enumerate(segs):
        if s.location == "ROOM" and i > 0 and segs[i - 1].location == "FREEZER" and not cooked:
            F.append(Finding("THAW_ON_COUNTER", "D", "냉동실에서 꺼내 상온에 둔 기록이 있어요(공식 권고: 상온 해동 금지).", ["THAW_SAFE", "MFDS_TEMPS"]))
        if s.temp_c is not None and s.location in ("FRIDGE", "FRIDGE_THAW") and s.temp_c > 5:
            F.append(Finding("FRIDGE_TEMP_HIGH", "D", f"직접 잰 냉장 온도 {s.temp_c:g}℃가 권고(5℃ 이하)보다 높아요. 이 온도에 얼마나 있었는지는 기록이 없어요.",
                             ["TEMPS", "MFDS_TEMPS", "DANGER_ZONE"]))
    thawed = any(s.location == "FREEZER" for s in segs) and segs and segs[-1].location in ("FRIDGE", "FRIDGE_THAW", "ROOM")
    cur = segs[-1].location if segs else "UNKNOWN"
    fr = None
    if entry is None:
        F.append(Finding("NO_RULE", "G", "이 식품에 맞는 공식 보관 기준을 찾지 못했어요. 제품 포장의 보관 방법과 소비기한을 따라 주세요.", []))
    elif entry["id"] == "PACKAGED_RICE_SEALED":
        # FINAL-2: 밀봉 즉석밥 — 공식 상온 기간 자료가 없어 기간 비교는 하지 않고 포장 표시를 따르도록 안내(상온 2시간 규칙 적용 안 함)
        F.append(Finding("NO_RULE", "G", "밀봉된 즉석밥은 제품 포장에 적힌 보관 방법·소비기한을 따라 주세요. 뜯었거나 데운 뒤에는 조리한 밥처럼 바로 먹거나 냉장 보관해요.", []))
    else:
        if cooked or entry["state"] in ("COOKED", "COMPOSITE"):
            keys = ["FRIDGE_AFTER_THAWING"] if thawed else ["FRIDGE", "DOP_FRIDGE"]
        else:
            # 해동했으면 해동 후 기준만(없으면 구매 기준으로 대신하지 않고 '기준 부족')
            keys = ["FRIDGE_AFTER_THAWING"] if thawed else (["FRIDGE_AFTER_OPENING"] if opened else []) + ["DOP_FRIDGE", "FRIDGE"]
        fr = fk_range(entry, keys)
        cond = fr["rows"][0]["cond"] if fr["rows"] else None
        fridge = [s for s in segs if s.location in ("FRIDGE", "FRIDGE_THAW")]
        if thawed:  # 해동 뒤 기간은 마지막 냉동 구간 이후 냉장만
            last_fz = max(i for i, s in enumerate(segs) if s.location == "FREEZER")
            fridge = [s for s in segs[last_fz + 1:] if s.location in ("FRIDGE", "FRIDGE_THAW")]
        if thawed and thaw_done:  # 해동 완료 시각부터(냉장 해동 중인 시간은 빼고)
            e_min, e_max = _sum([s.after(*thaw_done) for s in fridge])
            basis = "해동 완료 시각부터"
        elif thawed:  # 완료 시각 미기록 → 최소는 냉장(해동 중 제외), 최대는 해동 시작부터
            e_min = sum(s.dur()[0] for s in fridge if s.location == "FRIDGE")
            e_max = _sum([s.dur() for s in fridge])[1]
            basis = "해동 완료 시각 미기록(해동 시작~완료 사이 범위)"
        elif cond == "FRIDGE_AFTER_OPENING":  # 개봉 후 기간은 개봉 시각부터(구매 시각부터 세지 않음)
            e_min, e_max = _sum([s.after(*(opened_at or (None, None))) for s in fridge])
            basis = "개봉 시각부터" if opened_at else "개봉 시각 미기록(최소 0)"
        else:
            e_min, e_max = _sum([s.dur() for s in fridge])
            basis = anchor[2] or "보관 시작부터"
        if anchor[0] is None and fridge and fridge[0].start_lo is None and not (thawed and thaw_done) and cond != "FRIDGE_AFTER_OPENING":
            e_max = None
        if fridge and fr["min_h"] is not None:
            bars.append({"kind": "FRIDGE", "label": "냉장 보관 경과 / FoodKeeper 권장 기간", "elapsed_min_h": round(e_min, 1),
                         "elapsed_max_h": None if e_max is None else round(e_max, 1), "range_min_h": fr["min_h"], "range_max_h": fr["max_h"],
                         "meaning": "권장 기간 대비 경과일 뿐 균 증식량·오염 정도가 아니에요", "condition": cond, "start_basis": basis})
            if e_min > fr["max_h"]:
                F.append(Finding("FRIDGE_EXCEEDED", "C", f"냉장 {_fmt_h(e_min)} 이상 — FoodKeeper 권장 {_fmt_h(fr['min_h'])}~{_fmt_h(fr['max_h'])}을 넘었어요.",
                                 ["FRIDGE_LIMIT_MEANING"]))
            elif e_max is not None and e_max <= fr["min_h"]:
                F.append(Finding("FRIDGE_OK_RANGE", "A", f"냉장 {_fmt_h(e_max)} 이하 — FoodKeeper 권장 {_fmt_h(fr['min_h'])}~{_fmt_h(fr['max_h'])} 안이에요.", []))
            elif e_min >= fr["min_h"]:
                F.append(Finding("FRIDGE_IMMINENT", "B", f"냉장 {_fmt_h(e_min)} — FoodKeeper 권장 {_fmt_h(fr['min_h'])}~{_fmt_h(fr['max_h'])}의 끝에 가까워요.", []))
            elif expiry is not None and not cooked and entry["state"] not in ("COOKED", "COMPOSITE"):
                # FINAL-4: 산 제품을 오늘 냉장으로 등록했는데 구매 시각만 모르는 경우 — 냉장 위치는 맞고, 냉장 전 시간만 모른다.
                # 포장 표시 소비기한이 우선(공식 안내)이라 '판단 불가(E)'로 두지 않고 포장 기준(G)으로 본다. 조리·복합 음식은 기존 E 그대로.
                F.append(Finding("FRIDGE_START_UNKNOWN_LABEL", "G", f"냉장 {_fmt_h(e_min)} 이상 — 산 뒤 냉장 전 시간을 몰라 권장 기간 대신 포장 소비기한을 따라 주세요.", []))
            else:
                F.append(Finding("FRIDGE_UNCERTAIN", "E", f"냉장 {_fmt_h(e_min)}~{_fmt_h(e_max)} — 시작 시각이 불확실해 권장 기간과 비교를 확정하지 못했어요.", []))
        elif fridge and fr["special"]:
            if "Package use-by date" in fr["special"]:
                F.append(Finding("PACKAGE_DATE", "A" if expiry else "E", "이 식품은 제품 포장의 소비기한을 따르는 것이 권고예요." + ("" if expiry else " 소비기한이 기록되지 않았어요."), []))
            if "Not Recommended" in fr["special"]:
                F.append(Finding("FRIDGE_NOT_RECOMMENDED", "G", "FoodKeeper 는 이 조건의 냉장 보관을 권하지 않아요(Not Recommended).", []))
        elif fridge and thawed and not fr["rows"]:
            F.append(Finding("NO_THAW_RULE", "G", "해동한 뒤의 냉장 보관 기간은 공식 자료(FoodKeeper)에 이 식품 기준이 없어요. 해동 후에는 빨리 조리해 주세요.", ["THAW_SAFE"]))
        elif fridge and not fr["rows"] and not entry.get("guidance"):
            F.append(Finding("NO_RULE", "G", "이 조건에 맞는 공식 보관 기간이 없어요.", []))
        # 상온 보관 식품(쌀·건면·통조림 등): 상온 권장 기간과 비교 — 원문이 안전·품질을 구분하지 않아 '버리세요'로 쓰지 않음
        if not perish and any(s.location == "ROOM" for s in segs):
            pk = (["PANTRY_AFTER_OPENING"] if opened else []) + ["DOP_PANTRY", "PANTRY"]
            pr = fk_range(entry, pk)
            pcond = pr["rows"][0]["cond"] if pr["rows"] else None
            if pr["min_h"] is not None:
                if pcond == "PANTRY_AFTER_OPENING" and opened_at and opened_at[1] is not None:
                    # 개봉 시각부터 지금까지(상온 보관 식품 — 보관 위치를 기록하기 전 기간도 포함, M6.1 브라우저 검증에서 발견)
                    p_min = max(0.0, (now - opened_at[1]).total_seconds() / 3600)
                    p_max = None if opened_at[0] is None else max(0.0, (now - opened_at[0]).total_seconds() / 3600)
                    pbasis = "개봉 시각부터"
                elif pcond == "PANTRY_AFTER_OPENING":
                    p_min, p_max = _sum([s.after(None, None) for s in segs if s.location == "ROOM"])
                    pbasis = "개봉 시각 미기록(최소 0)"
                elif anchor[1] is not None:  # DOP = 구매일부터
                    p_min = max(0.0, (now - anchor[1]).total_seconds() / 3600)
                    p_max = None if anchor[0] is None else max(0.0, (now - anchor[0]).total_seconds() / 3600)
                    pbasis = anchor[2]
                else:
                    p_min, p_max = _sum([s.dur() for s in segs if s.location == "ROOM"])
                    pbasis = "상온 보관 시작부터"
                bars.append({"kind": "PANTRY", "label": "상온 보관 경과 / 상온 보관 권장 기간", "elapsed_min_h": round(p_min, 1),
                             "elapsed_max_h": None if p_max is None else round(p_max, 1), "range_min_h": pr["min_h"], "range_max_h": pr["max_h"],
                             "meaning": "권장 기간 대비 경과예요. 원문은 이 기간이 안전 기준인지 품질 기준인지 따로 적지 않아요", "condition": pcond,
                             "start_basis": pbasis})
                if p_min > pr["max_h"]:
                    F.append(Finding("PANTRY_EXCEEDED", "H", f"상온 {_fmt_h(p_min)} 이상 — 상온 보관 권장 {_fmt_h(pr['min_h'])}~{_fmt_h(pr['max_h'])}을 넘었어요"
                                     "(안전 판정 아님, 제품 표시 기한이 우선).", ["SHELF_STABLE"]))
                elif p_max is not None and p_max <= pr["max_h"]:
                    F.append(Finding("PANTRY_OK_RANGE", "A", f"상온 {_fmt_h(p_max)} 이하 — 상온 보관 권장 기간 안이에요.", ["SHELF_STABLE"]))
                elif expiry is not None and not cooked and entry["state"] not in ("COOKED", "COMPOSITE"):
                    # FINAL-4: 상온 보관 제품의 구매 시각만 모름 → 포장 소비기한 기준(G)
                    F.append(Finding("PANTRY_START_UNKNOWN_LABEL", "G", f"상온 {_fmt_h(p_min)} 이상 — 산 뒤 시간을 몰라 포장 소비기한을 따라 주세요.", ["SHELF_STABLE"]))
                else:
                    F.append(Finding("PANTRY_UNCERTAIN", "E", f"상온 {_fmt_h(p_min)}~{_fmt_h(p_max)} — 시작 시각이 불확실해 상온 권장 기간과 비교를 확정하지 못했어요.",
                                     ["SHELF_STABLE"]))
        # 남은 음식 3~4일(CDC) — 조리 후 경과(냉동 구간 제외)
        if (cooked or entry["state"] in ("COMPOSITE", "COOKED")) and "LEFTOVER_DAYS" in entry.get("guidance", []) and anchor[1] is not None:
            nf = [s for s in segs if s.location != "FREEZER"]
            c_min = sum(s.dur()[0] for s in nf)
            if c_min > 4 * 24:
                F.append(Finding("LEFTOVER_OVER_4D", "C", f"조리 후 냉동하지 않은 기간이 {_fmt_h(c_min)} 이상이에요(CDC: 남은 음식은 3~4일 안에 먹고 그 뒤엔 버리기).",
                                 ["LEFTOVER_DAYS", "LEFTOVER_FSIS"]))
        # 냉동: 품질 기간만
        fz = [s for s in segs if s.location == "FREEZER"]
        if fz:
            q = fk_range(entry, ["DOP_FREEZER", "FREEZER"])
            z_min = sum(s.dur()[0] for s in fz)
            if q["min_h"] is not None:
                bars.append({"kind": "FREEZER_QUALITY", "label": "냉동 보관 경과 / 품질 유지 권장 기간", "elapsed_min_h": round(z_min, 1), "elapsed_max_h": None,
                             "range_min_h": q["min_h"], "range_max_h": q["max_h"], "meaning": "냉동 기간은 품질 기준이에요. 안전 소비기한이 아니에요"})
                F.append(Finding("FREEZER_QUALITY", "A", ("냉동 품질 유지 권장 기간 안이에요" if z_min <= q["max_h"] else "냉동 품질 유지 권장 기간을 넘었어요(맛·식감이 떨어질 수 있음)")
                                 + " — 냉동 기간은 안전 소비기한이 아니에요.", ["FREEZER_QUALITY", "FRIDGE_LIMIT_MEANING"]))
    cats = {f.cat for f in F}
    overall = next(c for c in PRIORITY if c in cats) if cats else ("E" if entry else "G")
    acts, policy = actions(entry, F, cur, cooked, with_policy=True, pending_ask=bool(asks))
    if policy["top_tier"] is not None and policy["top_tier"] <= 2:
        asks = []  # 이미 폐기·섭취 금지 조건이면 더 묻지 않는다
    return {"overall": overall, "overall_label": CAT[overall], "findings": [f.__dict__ for f in F], "bars": bars,
            "current_location": cur, "current_location_label": LOC_KO.get(cur, cur), "thawed": thawed,
            "foodkeeper": fr, "actions": acts, "policy": policy, "asks": asks, "general_info": policy.pop("general_info", [])}


# ───────────────────────── 처리 행동 ─────────────────────────

BLOCK_AFTER_DISCARD = {"REHEAT", "FREEZE", "USE_SOON", "COOK_THOROUGH"}
# M6.1 공통 정책 계층: 1 회수·명백한 섭취 금지 → 2 공식 폐기 권고 → 3 안전 정보 부족·상충 확인 → 4 보관 개선 → 5 조리·해동·재가열 → 6 품질·우선 사용
TIER = {"RECALL_CHECK": 1, "DO_NOT_EAT": 1, "DISCARD": 2, "DO_NOT_EAT_SUGGESTED": 2, "CHECK_INFO": 3, "CHECK_TEMP": 3, "CHECK_HOT": 3,
        "MOVE_FRIDGE": 4, "THAW_FRIDGE": 4, "SEPARATE": 4, "PORTION_COOL": 4, "COOK_THOROUGH": 5, "REHEAT": 5, "EAT_NOW": 5,
        "USE_SOON": 6, "FREEZE": 6, "QUALITY_CHECK": 6}
# 안전 관련 보관 정보가 불확실·상충 → 조리·재가열·냉동·우선 섭취 안내를 내지 않는다(정상 보관으로 확정하지 않음)
SAFETY_UNRESOLVED = {"ROOM_MAYBE_OVER_2H", "ROOM_HOT_MAYBE_OVER_1H", "HOT_ENV_UNCERTAIN", "FRIDGE_TEMP_HIGH", "ROOM_CUMULATIVE",
                     "STORAGE_ORDER_UNCERTAIN"}
TIER_KO = {1: "회수·섭취 금지", 2: "공식 폐기 권고", 3: "안전 정보 확인", 4: "보관 방법 개선", 5: "조리·해동·재가열", 6: "품질·우선 사용"}


GENERAL_OK = {"COOK_THOROUGH", "REHEAT", "THAW_FRIDGE", "PORTION_COOL", "SEPARATE", "EAT_NOW", "MOVE_FRIDGE", "FREEZE"}
KEEP_OR_EAT = {"COOK_THOROUGH", "REHEAT", "EAT_NOW", "USE_SOON", "FREEZE", "MOVE_FRIDGE", "THAW_FRIDGE", "QUALITY_CHECK"}
TEMP_TIME_UNSURE = {"ROOM_MAYBE_OVER_2H", "ROOM_HOT_MAYBE_OVER_1H", "HOT_ENV_UNCERTAIN", "ROOM_CUMULATIVE", "HOT_ENV_PENDING", "FRIDGE_TEMP_HIGH"}


def apply_policy(A: list[dict], codes: set[str], unresolved: set[str] | None = None) -> tuple[list[dict], dict]:
    """서버 행동 결정의 마지막 단계. 화면에서 숨기는 것이 아니라 여기서 빼고, 뺀 이유를 남긴다.
    M6.3: 세 가지를 나눈다 — ① 현재 식품에 대한 권장 행동(actions) ② 일반 조리·보관 지식(general_info, 이 식품의 섭취 권고 아님)
    ③ 확인되지 않은 안전 관련 정보(unresolved). 안전 정보가 확인되지 않으면 ①에서 먹기·데우기·보관 연장(냉동·냉장 이동 포함)을 뺀다."""
    for a in A:
        a["tier"] = TIER.get(a["code"], 6)
    top = min((a["tier"] for a in A), default=None)
    blocked: list[dict] = []
    keep: list[dict] = []
    general: list[dict] = []
    unres = sorted(unresolved if unresolved is not None else codes & SAFETY_UNRESOLVED)
    tt = set(unres) & TEMP_TIME_UNSURE
    for a in A:
        if top is not None and top <= 2 and a["tier"] > 2:
            blocked.append({"code": a["code"], "reason": "공식 회수·폐기·섭취 금지 조건이 있어 다른 행동을 안내하지 않아요"})
        elif unres and (a["tier"] >= 5 or (a["code"] == "MOVE_FRIDGE" and tt)):
            blocked.append({"code": a["code"], "reason": "안전 관련 보관 정보가 확인되지 않아 이 식품의 섭취·재가열·보관 연장을 안내하지 않아요(" + ", ".join(unres) + ")"})
            if a["code"] in GENERAL_OK:
                general.append({"code": a["code"], "text": a["text"], "rules": a["rules"],
                                 "note": "일반적인 조리·보관 방법이에요. 이 식품을 먹거나 보관해도 된다는 뜻이 아니에요."})
        else:
            keep.append(a)
    keep.sort(key=lambda a: a["tier"])
    return keep, {"top_tier": top, "top_label": TIER_KO.get(top) if top else None, "blocked": blocked, "unresolved": unres,
                  "general_info": general}


def policy_violations(acts: list[dict]) -> list[str]:
    """서로 모순되는 행동이 함께 나왔는지(결함 주입·시험용 독립 검사)."""
    cs = {a["code"] for a in acts}
    bad = []
    if cs & {"RECALL_CHECK", "DO_NOT_EAT", "DISCARD", "DO_NOT_EAT_SUGGESTED"} and cs & KEEP_OR_EAT:
        bad.append("폐기·섭취 금지와 섭취·보관 연장 안내가 함께 나옴")
    if cs & {"CHECK_INFO", "CHECK_TEMP", "CHECK_HOT"} and cs & {"COOK_THOROUGH", "REHEAT", "EAT_NOW", "USE_SOON", "FREEZE"}:
        bad.append("안전 정보 확인 안내와 섭취·보관 연장 안내가 함께 나옴")
    return bad


def actions(entry: dict | None, F: list[Finding], cur: str, cooked: bool, with_policy: bool = False, pending_ask: bool = False):
    """우선순위: 회수 → 공식 폐기·섭취 금지 조건 → 정보 확인 → 보관 위치 이동 → 조리·재가열 → 품질·우선 사용.
    폐기·섭취 금지 조건이면 재가열·냉동·기간 연장 안내를 내지 않는다(M6.1: 회수·직접 잰 온도 이상·고온 1시간도 같은 정책 계층으로)."""
    codes = {f.code for f in F}
    # M6.3: 정보 부족(E 등급) 전체 + 직접 잰 냉장 온도 이상 + 고온 여부 미응답(선택 질문 대기)을 '안전 정보 미확인'으로 본다
    unresolved = {f.code for f in F if f.cat == "E"} | (codes & SAFETY_UNRESOLVED) | ({"HOT_ENV_PENDING"} if pending_ask else set())
    A: list[dict] = []

    def add(code, text, rules=(), limits="", need=()):
        A.append({"code": code, "text": text, "rules": list(rules), "limits": limits, "need": list(need)})

    def done():
        keep, pol = apply_policy(A, codes, unresolved)
        return (keep, pol) if with_policy else keep
    if "RECALL" in codes:
        add("RECALL_CHECK", "회수 공고 원문을 확인하고, 확인 전에는 먹지 마세요. 회수 대상이면 버리고 보관했던 곳을 닦아 주세요.", ["RECALL_THROW"],
            "바코드·제조사·기한이 공고와 같은지 직접 확인이 필요해요.")
    if "LEFTOVER_OVER_4D" in codes:
        add("DISCARD", "버리는 것을 권해요(남은 음식 3~4일 권고를 넘음).", ["LEFTOVER_DAYS", "LEFTOVER_FSIS"], "미국 CDC·FSIS 일반 권고 — 국내 원문에서 남은 음식 일수는 확인하지 못했어요.")
    if "LABEL_EXPIRED" in codes:
        add("DO_NOT_EAT", "소비기한이 지난 식품은 먹지 마세요.", [], "제품 표시 기준")
    if "ROOM_HOT_OVER_1H" in codes:
        add("DISCARD", "버리는 것을 권해요(공식 권고: 90°F 넘는 곳에 1시간 넘게 둔 부패하기 쉬운 식품은 버리기).", ["HOT_1H", "REHEAT_TOXIN"],
            "직접 잰 주변 온도 기준이에요. 이 식품에 실제로 균·독소가 있는지는 알 수 없어요.")
    if codes & {"ROOM_OVER_2H", "THAW_ON_COUNTER"}:
        add("DO_NOT_EAT_SUGGESTED", "먹지 않는 것을 권해요. 다시 데워도 이미 생긴 독소는 없어지지 않을 수 있어요.", ["COOKED_NO_ROOM", "HOT_1H", "REHEAT_TOXIN"],
            "공식 문장은 '2시간 넘게 두지 말 것·넘기면 버리기'이며, 이 식품에 실제로 균·독소가 있는지는 알 수 없어요.")
    if "FRIDGE_EXCEEDED" in codes:
        add("DO_NOT_EAT_SUGGESTED", "권장 보관 기간을 넘었어요. 먹지 않는 것을 권해요.", ["FRIDGE_LIMIT_MEANING"], "FoodKeeper(미국) 일반 권고 — 제품 표시 소비기한이 있으면 그것이 우선이에요.")
    # (M6 의 '폐기면 바로 반환'을 M6.1 에서 공통 정책 계층으로 옮김 — 후보 행동을 다 만든 뒤 apply_policy 가 빼고 뺀 이유를 남긴다)
    if "FRIDGE_TEMP_HIGH" in codes:
        add("CHECK_TEMP", "냉장고를 5℃ 이하로 맞춰 주세요. 이 식품은 온도 기록이 부족해 먹어도 되는지 알 수 없어요.",
            ["MFDS_TEMPS", "TEMPS", "DANGER_ZONE"], "공식 권고: 위험 온도 구간에 2시간 넘게 두지 않기.", ["이 온도였던 시간"])
    if codes & {"HOT_ENV_UNCERTAIN", "ROOM_HOT_MAYBE_OVER_1H"}:
        add("CHECK_HOT", "더운 곳에 둔 시간을 확인해 주세요. 32.2℃(90°F)가 넘는 곳에 1시간 넘게 두었다면 공식 권고상 버리는 대상이에요.", ["HOT_1H"],
            "실제 온도를 모르면 이 기준에 해당하는지 앱이 확정하지 않아요.", ["더운 곳에 둔 시간"])
    if unresolved - {"HOT_ENV_PENDING", "FRIDGE_TEMP_HIGH", "HOT_ENV_UNCERTAIN", "ROOM_HOT_MAYBE_OVER_1H"}:
        add("CHECK_INFO", "보관 위치·옮긴 시각을 확인해 기록하면 더 정확히 비교할 수 있어요.", [], "모르는 시각은 비워 두세요(지어내지 않아요).", ["보관 위치", "옮긴 시각"])
    if entry is None:
        return done()
    st = entry["state"]
    perish = entry.get("perishable_2h")
    if cur == "ROOM" and perish:
        add("MOVE_FRIDGE", "냉장고(5℃ 이하)로 옮겨 주세요.", ["COOKED_NO_ROOM", "TEMPS", "MFDS_TEMPS"])
    if cur == "FREEZER":
        add("THAW_FRIDGE", "해동은 냉장실·찬물·전자레인지로 하고 상온에 두지 마세요.", ["THAW_SAFE", "MFDS_TEMPS"])
    if st in ("RAW_MEAT", "RAW_SEAFOOD"):
        if "RAW_POULTRY_STORE" in entry["guidance"]:
            add("SEPARATE", "물기가 떨어지지 않게 밀폐 용기에 담아 냉장고 아래 칸에 두세요.", ["RAW_POULTRY_STORE", "SEPARATE_RAW"])
        else:
            add("SEPARATE", "육즙이 다른 식품에 닿지 않게 밀폐해 따로 두세요.", ["SEPARATE_RAW"])
        cook_rules = [g for g in entry["guidance"] if g in ("POULTRY_COOK", "GROUND_MEAT_COOK", "SEAFOOD_HEAT")]
        if cook_rules:
            add("COOK_THOROUGH", "속까지 완전히 익혀 드세요.", cook_rules, "실제 내부 온도는 온도계로만 확인할 수 있어요.")
    if "PORTION_COOL" in entry["guidance"] and (cooked or st == "COMPOSITE"):
        add("PORTION_COOL", "많이 만든 음식은 작은 용기에 나눠 빨리 식힌 뒤 냉장해 주세요.", ["PORTION_COOL"])
    if "KIMBAP_EAT_NOW" in entry["guidance"]:
        add("EAT_NOW", "김밥 같은 음식은 조리 후 바로 드시는 것이 권고예요.", ["KIMBAP_EAT_NOW"])
    if (cooked or st in ("COMPOSITE", "COOKED")) and cur in ("FRIDGE", "FREEZER", "FRIDGE_THAW") and not entry.get("cold_dish"):
        add("REHEAT", "적절히 보관한 남은 음식은 속까지 충분히 다시 데워 드세요(식약처 75℃ 이상).", ["REHEAT_TOXIN", "REHEAT_165"],
            "'데워 먹었어요'는 실제 속 온도가 75℃에 닿았다는 뜻이 아니에요. 보관이 부적절했던 음식은 데워도 해결되지 않을 수 있어요.")
    if "FRIDGE_IMMINENT" in codes:
        add("USE_SOON", "먼저 사용할 계획을 세워 주세요.")
        if not entry.get("composite") or entry["foodkeeper_ids"]:
            add("FREEZE", "곧 쓰지 않을 거면 냉동을 고려해 주세요(냉동 기간은 품질 기준).", ["FREEZER_QUALITY"])
    if "PANTRY_EXCEEDED" in codes:
        add("QUALITY_CHECK", "상온 보관 권장 기간을 넘었어요. 제품에 표시된 소비기한·보관 방법을 먼저 확인해 주세요.", ["SHELF_STABLE"],
            "원문은 이 기간이 안전 기준인지 품질 기준인지 따로 적지 않아 '버리세요'로 안내하지 않아요.")
    return done()


def rule_quotes(ids: list[str]) -> list[dict]:
    g = guidance()
    out = []
    for i in dict.fromkeys(ids):
        r = g["rules"].get(i)
        if not r:
            continue
        out.append({"id": i, "topic": r["topic"], "kind": r["kind"],
                    "quotes": [{**q, **{k: g["sources"][q["src"]][k] for k in ("org", "title", "date", "url", "country")}} for q in r["quotes"]]})
    return out


def day_bounds(d: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    a = datetime.combine(d, time(0, 0), tz)
    return a.astimezone(UTC), (a + timedelta(days=1) - timedelta(seconds=1)).astimezone(UTC)

"""레시피 분류 태그 (앱 상단 칩, 배달앱 카테고리처럼 골라서 요리 추천을 좁힌다).

근거: 식약처 COOKRCP01 의 요리 종류(RCP_PAT2: 반찬·국&찌개·밥·일품·후식·기타),
조리법(RCP_WAY2: 끓이기·볶기·찌기·굽기·튀기기·기타), 요리 이름의 끝말(조림·탕·무침 …).
한 요리에 여러 태그가 붙을 수 있다 (예: '두부조림' → 조림, '김치찌개' → 국·탕·찌개).
"""

from __future__ import annotations

import re

# 앱에 보이는 순서. '쉬운 요리'는 이름·종류·조리법 기반이 아니라 재료 수·조리 단계 수로 계산한다
# (app/services/recipes.py EASY_STYLE·is_easy, 2026-10-03). recipe_tags() 가 채우는 다른 칩과 달리
# recipes.tags 컬럼에는 저장되지 않고 조회 시점에 계산한다.
EASY_STYLE = "쉬운 요리"
STYLES = (
    "국·탕·찌개", "조림", "볶음", "무침·나물", "구이", "찜", "전·튀김", "밥·죽", "면",
    "샐러드", "김치·절임", "후식", "빵·샌드위치", EASY_STYLE,
)

_NAME_RULES: dict[str, re.Pattern[str]] = {
    # '국수'·'탕수육'·'국물'·'태국'·'전복' 같은 오탐을 뺀다
    "국·탕·찌개": re.compile(r"(?<![탕태])국(?!수|물|화)|탕(?!수|평)|찌개|전골|수프|스프|해장|스튜"),
    "조림": re.compile(r"조림"),
    "볶음": re.compile(r"볶음(?!밥)|잡채"),
    # '콩나물 수제비'·'돌나물 샐러드' 처럼 재료 이름 속 '나물' 은 빼고, 요리 이름 끝의 '나물' 만
    # 생채·냉채·초회: 날것·데친 재료를 양념에 무친 요리 (2026-09-30 분류 없음 162개 확인 후 추가)
    "무침·나물": re.compile(r"무침|겉절이|나물$|생채|냉채|초회"),
    "구이": re.compile(r"구이|스테이크|그라탕|그라탱"),
    "찜": re.compile(r"찜"),
    "전·튀김": re.compile(r"전$|전\s|부침|튀김|까스|가스(?!파)|커틀릿|크로켓|강정|탕수|가라아게|유린기"),
    "밥·죽": re.compile(r"밥|죽(?!순)|리조또|리소토|덮밥|주먹밥|김밥|솥밥"),
    "면": re.compile(r"면(?!역)|국수|파스타|스파게티|우동|라면|쫄면|냉면|소바|수제비|라비올리"),
    "샐러드": re.compile(r"샐러드"),
    # 이름 끝이 김치·절임류인 것만 ('김치찌개'·'김치볶음밥'·'묵은지말이' 는 아니다). 끝의 '(어린이용)' 같은 괄호는 무시
    "김치·절임": re.compile(r"(김치|깍두기|동치미|소박이|섞박지|장아찌|피클|절임)(\s*\(.*\))?$"),
    # 분류 없는 요리 중 빵·베이글·샌드위치류 (2026-10-02, 분류 없음 89개 확인 후 추가).
    # '빵가루'(튀김옷 재료로 쓰인 경우, 예: 생선에 입히는 빵가루)는 빵 요리가 아니라 제외한다.
    "빵·샌드위치": re.compile(r"빵(?!가루)|베이글|바게트|바케트|브레드|스콘|소보로|깜빠뉴|샌드위치"),
}

_METHOD_RULES = {"볶기": "볶음", "찌기": "찜", "튀기기": "전·튀김"}
_TYPE_RULES = {"국&찌개": "국·탕·찌개", "밥": "밥·죽", "후식": "후식"}


def recipe_tags(name: str, recipe_type: str | None, method: str | None) -> list[str]:
    tags = {style for style, pattern in _NAME_RULES.items() if pattern.search(name)}
    if recipe_type in _TYPE_RULES:
        tags.add(_TYPE_RULES[recipe_type])
    # 조리법은 이름으로 분류가 안 될 때만 쓴다 ('치킨샐러드 샌드위치'(굽기) 가 구이가 되지 않게)
    if not tags:
        if method in _METHOD_RULES:
            tags.add(_METHOD_RULES[method])
        # 굽기는 과자·빵도 많아서 반찬·일품일 때만 '구이'
        if method == "굽기" and recipe_type in ("반찬", "일품"):
            tags.add("구이")
    return [s for s in STYLES if s in tags]

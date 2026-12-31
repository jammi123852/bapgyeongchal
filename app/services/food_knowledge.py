"""밥경찰 고정 지식표 (이름 단어 규칙 + 고정 안내 문구). 모델·외부 API 없음.

문구 원칙 (validation-report 9절):
- '원인이다 / 상했다 / 먹어도 된다' 같은 판정 금지. '~할 수 있어요', '확인해 보세요' 수준.
- 의학적 진단이 아님. 병원 안내는 위험 신호 중심.
"""

from __future__ import annotations

from app.core.enums import SymptomType

# 알레르기: 식약처 알레르기 유발물질 표시 대상 (식품 등의 표시기준). 코드 → (표시 이름, 이름에 들어 있으면 해당하는 단어)
ALLERGENS: dict[str, tuple[str, tuple[str, ...]]] = {
    "EGG": ("알류(계란 등)", ("계란", "달걀", "메추리알", "마요네즈", "카스텔라")),
    "MILK": ("우유", ("우유", "치즈", "요거트", "요구르트", "요플레", "크림", "버터", "라떼", "아이스크림", "연유")),
    "BUCKWHEAT": ("메밀", ("메밀", "막국수", "모밀")),
    "PEANUT": ("땅콩", ("땅콩",)),
    "SOY": ("대두", ("두부", "콩", "두유", "된장", "간장", "청국장", "유부")),
    "WHEAT": ("밀", ("밀가루", "빵", "면", "국수", "라면", "파스타", "스파게티", "만두", "부침개", "튀김", "케이크", "수제비", "우동")),
    "MACKEREL": ("고등어", ("고등어",)),
    "CRAB": ("게", ("게", "꽃게", "게맛살")),
    "SHRIMP": ("새우", ("새우",)),
    "PORK": ("돼지고기", ("돼지", "삼겹", "목살", "제육", "족발", "보쌈", "햄", "베이컨", "소시지")),
    "PEACH": ("복숭아", ("복숭아",)),
    "TOMATO": ("토마토", ("토마토", "케첩")),
    "WALNUT": ("호두", ("호두",)),
    "CHICKEN": ("닭고기", ("닭", "치킨")),
    "BEEF": ("쇠고기", ("소고기", "쇠고기", "불고기", "육회", "차돌")),
    "SQUID": ("오징어", ("오징어",)),
    "SHELLFISH": ("조개류(굴·전복·홍합 등)", ("조개", "굴", "전복", "홍합", "바지락", "가리비", "꼬막")),
    "PINE_NUT": ("잣", ("잣",)),
    "SULFITE": ("아황산류", ("와인", "건과일")),
}

# 위장 자극 특징 (이름 단어 + 사용자가 체크한 특징)
IRRITANTS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "SPICY": ("매운 음식", ("매운", "불닭", "떡볶이", "마라", "짬뽕", "고추", "닭발", "낙지볶음", "김치찌개", "육개장"),
              "매운 음식은 위장을 자극해 복통·속쓰림·설사가 생길 수 있어요"),
    "OILY": ("기름진 음식", ("튀김", "치킨", "삼겹", "곱창", "부침개", "까스", "피자", "버거", "족발", "막창"),
             "기름진 음식은 소화가 느려 복통·설사가 생길 수 있어요"),
}

# 증상 → 함께 살펴볼 음식 특징 (원인 판정 아님, 우선 확인 순서용)
SYMPTOM_MATCH: dict[SymptomType, tuple[str, ...]] = {
    SymptomType.DIARRHEA: ("유제품", "계란", "고기", "조리해 둔 음식", "해산물·날것", "기름진 음식", "매운 음식"),
    SymptomType.VOMITING: ("해산물·날것", "계란", "조리해 둔 음식"),
    SymptomType.NAUSEA: ("해산물·날것", "기름진 음식", "조리해 둔 음식"),
    SymptomType.STOMACH_PAIN: ("매운 음식", "기름진 음식", "고기", "유제품"),
    SymptomType.HEARTBURN: ("매운 음식", "기름진 음식"),
    SymptomType.RASH: ("해산물·날것", "계란", "유제품"),
}
SYMPTOM_LABEL = {
    SymptomType.STOMACH_PAIN: "복통", SymptomType.DIARRHEA: "설사", SymptomType.VOMITING: "구토",
    SymptomType.NAUSEA: "메스꺼움", SymptomType.RASH: "두드러기", SymptomType.HEARTBURN: "속쓰림",
    SymptomType.FEVER: "발열", SymptomType.OTHER: "기타",
}

# 식중독 관련 알아두기 (가능성 설명, 확정 아님)
FOOD_SAFETY_NOTES: dict[str, str] = {
    "계란": "계란·닭고기는 덜 익으면 살모넬라 같은 세균이 문제가 될 수 있어요",
    "고기": "고기를 덜 익히면 캠필로박터·살모넬라 같은 세균이 문제가 될 수 있어요",
    "해산물·날것": "날 해산물은 여름철 비브리오나 노로바이러스가 문제가 될 수 있어요",
    "조리해 둔 음식": "조리한 밥·반찬을 상온에 오래 두면 세균이 늘어날 수 있어요",
}


def allergens_in(text: str) -> list[str]:
    compact = text.replace(" ", "")
    return [code for code, (_, words) in ALLERGENS.items() if any(w in compact for w in words)]


def irritants_in(text: str) -> list[str]:
    compact = text.replace(" ", "")
    return [code for code, (_, words, _) in IRRITANTS.items() if any(w in compact for w in words)]


def care_plan(day: int, severity: int) -> list[str]:
    """증상 시작 후 며칠째인지에 따른 일반 행동 안내 (진단 아님). day = 1, 2, 3 …"""
    steps = ["물이나 이온음료를 조금씩 자주 마셔 수분을 보충하세요"]
    if day <= 1:
        steps += ["맵고 기름진 음식, 술, 카페인은 오늘 피하는 편이 좋아요",
                  # EXP-RECOVERY-02: NIDDK(식중독·바이러스성 위장관염 식사) — 제한식·금식을 권하지 않고, 식욕이 돌아오면 평소 식사로.
                  # 이전 문구('죽·바나나·흰밥처럼 부담이 적은 음식부터')는 모든 사람에게 제한식을 권하는 것처럼 읽혀 바꿈.
                  "먹을 수 있으면 드시고 싶은 음식을 조금씩 드세요. 죽 같은 부드러운 음식도 한 방법이고, 식욕이 돌아오면 평소 식사로 돌아가도 돼요"]
    elif day == 2:
        steps += ["증상이 나아지고 있는지 확인하세요",
                  "설사·구토가 계속되면 탈수에 주의하고, 나아지지 않으면 병원 상담을 받아 보세요"]
    else:
        steps += ["3일이 지나도 증상이 계속되면 음식 문제로만 보지 말고 병원 진료를 받아 보세요"]
    if severity >= 3:
        steps.insert(0, "증상이 심하면 날짜와 상관없이 병원에 가 보세요")
    return steps

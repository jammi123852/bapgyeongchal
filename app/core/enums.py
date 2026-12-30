"""도메인 enum 정의.

중요 원칙 (docs/mvp-v0_1-freeze.md 기준):

- InventoryStatus 는 **식품의 상태**다.
- UserActionType 은 그 상태를 바꾸게 만든 **사용자의 행동**이다.
- 두 개념을 하나의 enum 으로 합치지 않는다.
  예) EXPIRED(상태) vs MARKED_EXPIRED(행동)
"""

from enum import Enum


class InventoryStatus(str, Enum):
    """InventoryItem 의 현재 상태."""

    ACTIVE = "ACTIVE"
    CONSUMED = "CONSUMED"
    DISCARDED = "DISCARDED"
    EXPIRED = "EXPIRED"


class StorageType(str, Enum):
    """보관 위치."""

    FRIDGE = "FRIDGE"
    FREEZER = "FREEZER"
    PANTRY = "PANTRY"


class UserActionType(str, Enum):
    """사용자가 기록한 one-tap action.

    MARKED_EXPIRED 는 '기한이 지난 것으로 표시했다'는 행동이며,
    그 결과로 InventoryStatus.EXPIRED 가 된다.
    """

    CONSUMED = "CONSUMED"
    PARTIALLY_CONSUMED = "PARTIALLY_CONSUMED"
    DISCARDED = "DISCARDED"
    MARKED_EXPIRED = "MARKED_EXPIRED"


class Actor(str, Enum):
    """행동/이벤트의 주체.

    SYSTEM 은 아직 생성되지 않지만(배치 없음), 나중에 자동 판정을 도입할 때
    사용자 기록과 섞이면 학습 라벨이 오염되므로 처음부터 컬럼을 분리해 둔다.
    """

    USER = "USER"
    SYSTEM = "SYSTEM"


class ExpirySource(str, Enum):
    """소비기한 값의 출처. OCR 값도 사용자가 확인한 뒤에만 저장된다.

    OCR 정확도와 사용자 수정률을 나중에 측정하기 위해 구분해 둔다.
    """

    MANUAL = "MANUAL"
    OCR = "OCR"


class InventoryEventType(str, Enum):
    """InventoryItem 변경 이력 유형."""

    CREATED = "CREATED"
    EXPIRY_CHANGED = "EXPIRY_CHANGED"
    OPENED_DATE_CHANGED = "OPENED_DATE_CHANGED"
    STORAGE_CHANGED = "STORAGE_CHANGED"
    QUANTITY_CHANGED = "QUANTITY_CHANGED"
    STATUS_CHANGED = "STATUS_CHANGED"
    DELETED = "DELETED"
    RESTORED = "RESTORED"


class ProductSource(str, Enum):
    """Product 정보의 출처.

    Step 1 에서는 외부 API 를 호출하지 않는다. 값 정의만 둔다.
    """

    MANUAL = "MANUAL"
    C005 = "C005"
    I2570 = "I2570"
    HACCP = "HACCP"
    OFF = "OFF"


class RecipeSource(str, Enum):
    """레시피 출처.

    FOODSAFETY: 식품안전나라 조리식품 레시피 (COOKRCP01, 공공데이터)
    YOUTUBE: 유튜브 영상. 영상 설명란·올린 사람 댓글에서 뽑은 재료 이름과 영상 ID 만 저장한다
             (설명란·댓글 원문은 저장하지 않는다).
    OWN: 밥경찰 자체 제작 레시피 (data/own_recipes/*.json, scripts/import_recipes_own.py).
    """

    FOODSAFETY = "FOODSAFETY"
    YOUTUBE = "YOUTUBE"
    OWN = "OWN"


class RecipeEventType(str, Enum):
    """요리 추천 카드에서 사용자가 한 행동 (노출 이후).

    EXPANDED: 카드를 눌러 재료·조리 순서를 펼침
    YOUTUBE_OPENED: '유튜브 영상 보기' 를 누름 (무엇을 봤는지는 모른다, 누른 사실만)
    '이 요리 했어요' 는 user_actions.recipe_recommendation_id 로 남긴다.
    """

    EXPANDED = "EXPANDED"
    YOUTUBE_OPENED = "YOUTUBE_OPENED"


class SymptomType(str, Enum):
    """식후 불편감 종류 (고정 목록, 자유 입력은 받지 않는다 — 민감정보 최소 수집)."""

    STOMACH_PAIN = "STOMACH_PAIN"  # 복통
    DIARRHEA = "DIARRHEA"  # 설사
    VOMITING = "VOMITING"  # 구토
    NAUSEA = "NAUSEA"  # 메스꺼움
    RASH = "RASH"  # 두드러기·가려움
    HEARTBURN = "HEARTBURN"  # 속쓰림 (2026-10-02 밥경찰 기능)
    FEVER = "FEVER"  # 발열
    BLOODY_STOOL = "BLOODY_STOOL"  # 혈변 (2026-11-27 M1, 공식 자료 증상·위험 신호)
    BLOATING = "BLOATING"  # 복부팽만 (2026-11-27 M1, 사용자 기록용 — 공식 원인 증상표에는 없음)
    OTHER = "OTHER"  # 기타


class FoodKind(str, Enum):
    """이름만으로 무엇인지 알기 어려운 음식(예: '엄마 반찬')의 종류. 사용자가 고른다 (2026-10-02)."""

    KIMCHI = "KIMCHI"  # 김치·절임
    NAMUL = "NAMUL"  # 나물·무침
    STIR_FRY = "STIR_FRY"  # 볶음
    BRAISED = "BRAISED"  # 조림
    SOUP = "SOUP"  # 국·찌개
    FRIED = "FRIED"  # 전·튀김
    OTHER = "OTHER"  # 기타


class DiningType(str, Enum):
    """먹은 음식 기록: 직접 조리 / 외식·배달 / 모름 (밥경찰 Food Feature Log)."""

    DIRECT_COOK = "DIRECT_COOK"
    DINING_OUT = "DINING_OUT"
    UNKNOWN = "UNKNOWN"


class MealFeature(str, Enum):
    """먹은 음식의 특징 (사용자가 체크, 선택 입력)."""

    SPICY = "SPICY"  # 매움
    OILY = "OILY"  # 기름짐
    UNDERCOOKED = "UNDERCOOKED"  # 덜 익은 것 같았음
    LONG_STORED = "LONG_STORED"  # 오래 보관했던 음식
    DOUBTFUL = "DOUBTFUL"  # 상했는지 애매했음
    RAW = "RAW"  # 날것 (회·육회 등)


class TradeType(str, Enum):
    """이웃 나눔 게시물 종류 (이웃냉장고 기능 병합, 2026-11-24)."""

    SHARE = "SHARE"  # 무료 나눔
    TRADE = "TRADE"  # 물물교환
    FREE_MEAL = "FREE_MEAL"  # 한끼 나눔 (만든 음식)


class SharePostStatus(str, Enum):
    """나눔 게시물 상태. 소비기한이 지난 ACTIVE·RESERVED 는 응답에서 EXPIRED 로 본다(행은 그대로)."""

    ACTIVE = "ACTIVE"
    RESERVED = "RESERVED"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    DELETED = "DELETED"


class MeetStatus(str, Enum):
    """채팅방 거래 약속: 한쪽이 제안 → 상대가 수락."""

    PROPOSED = "PROPOSED"
    ACCEPTED = "ACCEPTED"

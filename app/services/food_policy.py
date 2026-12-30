"""FINAL-3 공통 식품 판단 정책: 먼저 먹을 것·레시피 재료·알림·이웃 나눔이 같은 기준을 쓴다.

기준은 M6~M6.3 의 식품별 공식 보관 정책(app/api/routes/m6_storage.item_status, storage_m6)을 그대로 재사용한다.
- 모든 식품에 '개봉 후 3일' 같은 일괄 기간을 적용하지 않는다(그 규칙은 eat_first baseline1 연구 기준선으로만 남아 있다).
- 개봉·해동·위치·경과 시간은 식품별 공식 권장 기간(FoodKeeper 등)과 비교한 결과로만 반영된다.
- 공식 기준이 없는 식품에는 기간을 만들어 넣지 않는다(포장 표시 소비기한만 쓴다).

판단 상태(표시 등급이며 식중독 확률이 아니다)
  RECALL     공식 회수 정보 확인 필요(F)            → 먹기·조리·나눔 권하지 않음
  EXPIRED    표시 소비기한 지남                     → 먹기·조리·나눔 권하지 않음
  DISCARD    공식 권장 기간·소비기한 지남(C)        → 먹기·조리·나눔 권하지 않음
  VIOLATION  공식 권고에서 벗어난 보관 기록(D)      → 먹기·조리·나눔 권하지 않음
  UNKNOWN    안전 관련 보관 정보 부족(E: 실온 2시간 초과 여부 불확실·잰 온도 불확실 등) → 정상 식품처럼 권하지 않음, '확인 필요'로 따로
  LABEL      보관 위치 기록만 없음(E 중 NO_LOCATION 만) → 포장 표시 소비기한으로만 판단(공식 안내: 제품 포장의 보관 방법·소비기한 우선)
  PRIORITY   권장 기간 임박(B)                      → 먼저 사용 대상
  QUALITY    상온 품질 권장 기간 지남(H, 안전 판정 아님) → 막지 않되 우선 사용에도 올리지 않음
  NORMAL     기록상 권장 범위 안(A) · 공식 기준 없음(G, 포장 표시 우선)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import InventoryItem, User

BLOCKED = {"RECALL", "EXPIRED", "DISCARD", "VIOLATION"}
LOCATION_ONLY = {"NO_LOCATION"}
STATUS_BY_CAT = {"F": "RECALL", "C": "DISCARD", "D": "VIOLATION", "E": "UNKNOWN", "B": "PRIORITY", "H": "QUALITY", "A": "NORMAL", "G": "NORMAL"}
# 안전·보관 기간 막대만 기한으로 쓴다(냉동 품질 유지 기간은 품질 기준이라 기한으로 쓰지 않음)
DEADLINE_BARS = {"FRIDGE", "PANTRY", "ROOM", "FRIDGE_THAW", "THAW"}


COLD_STATES = {"RAW_MEAT", "RAW_SEAFOOD", "DAIRY", "TOFU", "EGG", "COOKED", "COMPOSITE", "RTE", "FROZEN_PRODUCT"}


def needs_cold(item: InventoryItem) -> bool:
    """공식 보관 지식(storage_map)상 냉장·냉동 보관이 필요한 식품인가. 매핑이 없으면 모른다(False — 기간·조건을 만들지 않음).
    FINAL-4(15:0x): 매핑이 없어도 이름에 조리 표시어(조리한·남은·익힌 등)가 있거나 '밥'으로 끝나면(예: '조리한 밥'·'쌀밥')
    조리 음식으로 보고 True(= 위치를 모르면 '확인 필요', 폐기 권고 없음). 사전에 없는 모든 식품을 막으면 위치를 고르지 않은
    일반 식품까지 추천에서 빠져 입력 부담이 늘어나므로(위치는 화면에서 선택 항목) 넓히지 않는다."""
    from app.services import storage_m6 as S

    e = S.match_food(item.custom_name, item.food_kind.value if item.food_kind else None, opened=item.opened_date is not None)
    if not e:
        nm = "".join((item.custom_name or "").split())
        return (any(nm.startswith(p) or p in nm[:4] for p in S.COOKED_PREFIX) or (len(nm) >= 2 and nm.endswith("밥"))
                or S.perishable_ingredient_in(nm))  # QA-04: 기준을 보류한 이름 속 냉장 필요 재료(닭·두부·우유 등)
    return bool(e.get("perishable_2h")) or e.get("state") in COLD_STATES


@dataclass(frozen=True)
class Assessment:
    status: str
    overall: str | None
    deadline: date | None  # 이 날까지 쓰면 좋은 날: min(표시 소비기한, 공식 권장 기간 끝). 모르면 None
    deadline_basis: str | None  # EXPIRY / POLICY / None

    @property
    def blocked(self) -> bool:
        return self.status in BLOCKED

    @property
    def needs_check(self) -> bool:
        return self.status == "UNKNOWN"


def assess(db: Session, user: User, item: InventoryItem, now: datetime | None = None, pre=None) -> Assessment:
    from app.api.routes.m6_storage import item_status

    now = now or datetime.now(UTC)
    today = now.astimezone(ZoneInfo(user.timezone or "Asia/Seoul")).date()
    try:
        r = item_status(db, user, item, now=now, pre=pre)
        overall = r["overall"]
        bars = r["bars"]
        e_codes = {f["code"] for f in r["findings"] if f["cat"] == "E"}
    except Exception:  # noqa: BLE001 — 보관 계산 실패는 정보 부족과 같게 본다
        overall, bars, e_codes = "E", [], set()
    status = STATUS_BY_CAT.get(overall, "UNKNOWN")
    # 안전 관련 불확실 기록(E 근거) 없이 위치만 없거나, 비교할 기간 자료가 없어 E 로 나온 경우 → 포장 표시 기준
    if overall == "E" and e_codes <= LOCATION_ONLY:
        status = "LABEL"
        # FINAL-4: 냉장이 필요한 식품(공식 보관 지식상 2시간 규칙 대상·생고기·생선·유제품·두부·계란·조리 음식)의 위치를 모르면
        # 냉장했다고 가정하지 않는다 → '확인 필요'(먹기·조리·나눔 추천에서 뺌, 폐기 권고는 아님). 상온 보관 가능 식품(쌀·건면·통조림·밀봉 즉석밥 등)은 그대로 포장 표시 기준.
        if "NO_LOCATION" in e_codes and needs_cold(item):
            status = "UNKNOWN"
    if item.expiry_date is not None and item.expiry_date < today:
        status = "EXPIRED"
    policy_end = None
    for b in bars:
        if b.get("kind") in DEADLINE_BARS and b.get("range_max_h") is not None:
            # 상태 판정(item_status)과 같은 기준: 확실히 지난 시간(elapsed_min)으로 남은 기간을 센다. 이미 지났으면 오늘로(지남 판정은 상태가 한다)
            left_h = b["range_max_h"] - (b.get("elapsed_min_h") or 0)
            end = max(today, (now + timedelta(hours=left_h)).astimezone(ZoneInfo(user.timezone or "Asia/Seoul")).date())
            policy_end = end if policy_end is None else min(policy_end, end)
    cands = [(d, k) for d, k in ((item.expiry_date, "EXPIRY"), (policy_end, "POLICY")) if d is not None]
    deadline, basis = min(cands) if cands else (None, None)
    return Assessment(status, overall, deadline, basis)


def assess_many(db: Session, user: User, items: list[InventoryItem], now: datetime | None = None) -> dict:
    from app.api.routes.m6_storage import Prefetch

    pre = Prefetch(db, user, items) if items else None  # QA-02: 식품마다 기록을 따로 읽지 않고 한 번에(결과는 같음)
    return {it.id: assess(db, user, it, now, pre) for it in items}

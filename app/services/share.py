"""이웃 나눔 규칙 (원작 이웃냉장고의 동작을 밥경찰 규칙에 맞춰 옮김).

- 거리: 하버사인. 동네 단위라 PostGIS 없이 서버에서 계산한다.
- 보는 사람 좌표가 있으면 반경 안 게시물 + 좌표 없는 같은 동네 게시물, 없으면 같은 동네 이름 게시물만.
- 기한: 보는 사람 현지 날짜 기준. 지난 게시물은 목록에서 빠지고 상세에서는 EXPIRED 로 보인다(행은 바꾸지 않는다 — 조회에 부작용 없음).
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.enums import SharePostStatus
from app.models import SharePost, User

EARTH_RADIUS_KM = 6371.0088
COORD_DECIMALS = 3  # 약 100m
OPEN_STATUSES = (SharePostStatus.ACTIVE, SharePostStatus.RESERVED)


def round_coord(value: float | None) -> float | None:
    return None if value is None else round(value, COORD_DECIMALS)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def shown_distance(km: float) -> float:
    """0.1km 단위 반올림, 최소 0.1 (같은 건물도 '0km' 로 보이지 않게, 정확한 위치를 드러내지 않게)."""
    return max(0.1, round(km, 1))


def local_today(user: User, now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone)).date()


def effective_status(post: SharePost, today: date) -> SharePostStatus:
    if post.status in OPEN_STATUSES and post.expiry_date < today:
        return SharePostStatus.EXPIRED
    return post.status


def profile_ready(user: User) -> bool:
    return bool(user.nickname and user.neighborhood_name)


def distance_between(viewer: User, post: SharePost) -> float | None:
    if None in (viewer.home_latitude, viewer.home_longitude, post.latitude, post.longitude):
        return None
    return haversine_km(viewer.home_latitude, viewer.home_longitude, post.latitude, post.longitude)  # type: ignore[arg-type]


# 거래 후기 (원작 이웃냉장고와 같은 목록·같은 점수)
RATING_LABEL = {2: "최고예요", 1: "좋아요", -1: "별로예요"}
POSITIVE_PRAISES = ("시간 약속을 잘 지켜요", "친절하고 매너가 좋아요", "응답이 빨라요", "상품 상태가 설명과 같아요",
                    "나눔이 정성스러워요")
NEGATIVE_PRAISES = ("약속 시간을 안 지켜요", "불친절해요", "응답이 느려요", "상품 상태가 설명과 달라요")
MANNER_START = 36.5
MANNER_STEP = {2: 0.2, 1: 0.1, -1: -0.3}


def manner_temperature(ratings: list[int]) -> float:
    """36.5도에서 시작, 최고예요 +0.2 / 좋아요 +0.1 / 별로예요 -0.3, 0~99 사이."""
    value = MANNER_START + sum(MANNER_STEP[r] for r in ratings)
    return round(min(99.0, max(0.0, value)), 1)


# 탄소 절감 추정 계수 (kgCO2e / 버리지 않은 음식 1kg). 원작 이웃냉장고 코드의 값과 근거 표기를 그대로 따름:
# "FAO(2013) Food Wastage Footprint 의 식품 폐기 1kg 당 온실가스 추정(전 지구 평균, 근사치)". 원문 대조는 하지 않았다.
CARBON_KG_PER_KG = 2.5


def allowed_praises(rating: int) -> tuple[str, ...]:
    return POSITIVE_PRAISES if rating > 0 else NEGATIVE_PRAISES


def same_demo_scope(a: User, b: User) -> bool:
    """FINAL-1: 데모 세션끼리만 서로 보인다. 일반 계정(None)은 일반 계정끼리, 데모 계정은 같은 데모 세션끼리."""
    return a.demo_session_id == b.demo_session_id


def visible_to(viewer: User, post: SharePost, km: float | None) -> bool:
    """목록에 보일 게시물인가 (반경·동네 조건만; 상태·기한은 따로 거른다)."""
    if km is not None:
        return km <= viewer.search_radius_km
    return post.neighborhood_name == viewer.neighborhood_name

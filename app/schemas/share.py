"""이웃 나눔 요청·응답 (app/api/routes/share.py)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.core.enums import MeetStatus, SharePostStatus, TradeType

RADIUS_CHOICES = (1, 3, 5)


def _strip(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


class ShareProfile(BaseModel):
    user_id: uuid.UUID
    nickname: str | None
    neighborhood_name: str | None
    has_location: bool  # 좌표가 있으면 거리로, 없으면 같은 동네 이름으로만 찾는다
    search_radius_km: int
    ready: bool  # 닉네임·동네가 있어 나눔·채팅을 할 수 있는가
    notify_reviews: bool = True  # 새 후기 배지 받기


class ShareProfileUpdate(BaseModel):
    nickname: str = Field(min_length=2, max_length=20)
    neighborhood_name: str = Field(min_length=1, max_length=40)
    # 기기 위치(선택). 둘 다 있어야 쓴다. 저장할 때 약 100m 단위로 반올림한다
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    clear_location: bool = False  # true 면 저장된 좌표를 지운다
    search_radius_km: int = 3
    notify_reviews: bool = True

    @field_validator("nickname", "neighborhood_name")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = _strip(value)
        if cleaned is None:
            raise ValueError("빈 값은 쓸 수 없어요.")
        return cleaned

    @field_validator("search_radius_km")
    @classmethod
    def _radius(cls, value: int) -> int:
        if value not in RADIUS_CHOICES:
            raise ValueError("검색 반경은 1·3·5km 중 하나예요.")
        return value


class SharePostCreate(BaseModel):
    inventory_item_id: uuid.UUID | None = None  # 냉장고 음식에서 바로 올릴 때
    item_name: str | None = Field(default=None, max_length=60)  # 비우면 냉장고 음식 이름
    expiry_date: date | None = None  # 비우면 냉장고 음식 기한
    trade_type: TradeType = TradeType.SHARE
    description: str | None = Field(default=None, max_length=500)
    place_name: str | None = Field(default=None, max_length=80)
    weight_grams: int | None = Field(default=None, ge=1, le=100_000)  # 선택: 탄소 절감 추정용
    allergens: list[str] = Field(default_factory=list, max_length=19)  # 식약처 알레르기 코드 (EGG, MILK …)
    # 이번 나눔만 다른 곳에서 만날 때 '지금 위치' (없으면 내 동네 위치). 약 100m 단위로 저장
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("item_name", "description", "place_name")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return _strip(value)


class SharePostStatusUpdate(BaseModel):
    status: SharePostStatus
    # 나눔 완료일 때 받은 사람이 있는 채팅방 (후기 대상). 없으면 채팅 밖에서 나눈 것으로 본다
    completed_room_id: uuid.UUID | None = None


class SharePostOut(BaseModel):
    id: uuid.UUID
    item_name: str
    description: str | None
    expiry_date: date
    days_left: int  # 올린 사람이 아니라 보는 사람 날짜 기준
    trade_type: TradeType
    status: SharePostStatus  # 기한이 지난 ACTIVE·RESERVED 는 EXPIRED 로 보인다
    neighborhood_name: str
    place_name: str | None
    distance_km: float | None  # 둘 다 좌표가 있을 때만 (0.1km 단위, 최소 0.1). 좌표는 내보내지 않는다
    nickname: str
    is_mine: bool
    from_fridge: bool
    created_at: datetime
    owner_id: uuid.UUID  # 이웃 프로필 보기용 (좌표·이메일은 없음)
    liked: bool = False
    like_count: int = 0
    photo_url: str | None = None  # 서버 주소 뒤에 붙이는 경로 (/share/photos/...)
    weight_grams: int | None = None
    allergens: list[str] = Field(default_factory=list)  # 표시 이름 (예: '대두')
    # 보는 사람이 고른 알레르기와 겹치는 것 (게시물 알레르기 표시 + 음식 이름 단어). 내 게시물이면 빈 목록
    allergen_warning: list[str] = Field(default_factory=list)


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    seq: int
    body: str
    is_mine: bool
    sent_at: datetime
    read: bool


class ChatRoomOut(BaseModel):
    id: uuid.UUID
    post: SharePostOut
    other_nickname: str
    other_user_id: uuid.UUID
    i_am_owner: bool
    meet_at: datetime | None
    meet_place: str | None
    meet_status: MeetStatus | None
    meet_proposed_by_me: bool
    last_message: ChatMessageOut | None
    unread_count: int


class ChatMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=1000)

    @field_validator("body")
    @classmethod
    def _clean(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("메시지를 입력해 주세요.")
        return value


class AppointmentRequest(BaseModel):
    meet_at: datetime
    meet_place: str = Field(min_length=1, max_length=80)

    @field_validator("meet_place")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = _strip(value)
        if cleaned is None:
            raise ValueError("만날 장소를 입력해 주세요.")
        return cleaned


class ReviewCreate(BaseModel):
    post_id: uuid.UUID
    rating: int  # 2 최고예요 / 1 좋아요 / -1 별로예요
    praises: list[str] = Field(default_factory=list, max_length=5)


class PendingReviewOut(BaseModel):
    post_id: uuid.UUID
    item_name: str
    partner_nickname: str
    i_was_owner: bool


class ReceivedReviewOut(BaseModel):
    rating: int
    rating_label: str
    praises: list[str]
    item_name: str
    reviewer_nickname: str
    created_at: datetime
    is_new: bool


class PraiseCount(BaseModel):
    praise: str
    count: int


class NeighborProfileOut(BaseModel):
    user_id: uuid.UUID
    nickname: str
    neighborhood_name: str | None
    manner_temperature: float
    review_count: int
    completed_count: int  # 나눔 완료한 게시물
    active_count: int  # 지금 나눔 중·예약 중
    praises: list[PraiseCount]  # 좋은 평가에서 받은 칭찬, 많은 순
    is_me: bool
    chat_partner_count: int = 0  # 메시지를 주고받은 이웃 수
    shared_kg: float = 0.0  # 무게를 적은 나눔 완료 게시물의 합
    carbon_saved_kg: float = 0.0  # 추정치 (services/share.CARBON_KG_PER_KG)


class ShareBadges(BaseModel):
    unread_chats: int
    pending_reviews: int
    new_reviews: int
    total: int


class ReviewOptions(BaseModel):
    ratings: dict[int, str]
    positive: list[str]
    negative: list[str]


class LabelReadOut(BaseModel):
    """포장지 사진 → 나눔 자동 입력값 (규칙 기반, 사용자가 확인한 뒤 올린다)."""

    item_name: str | None
    expiry_date: date | None
    weight_text: str | None
    weight_grams: int | None
    allergens: list[str]  # 식약처 코드
    allergen_labels: list[str]
    allergen_label_found: bool  # false 면 '알레르기 없음'이 아니라 '확인 못 함'

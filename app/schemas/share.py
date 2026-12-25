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
    nickname: str | None
    neighborhood_name: str | None
    has_location: bool  # 좌표가 있으면 거리로, 없으면 같은 동네 이름으로만 찾는다
    search_radius_km: int
    ready: bool  # 닉네임·동네가 있어 나눔·채팅을 할 수 있는가


class ShareProfileUpdate(BaseModel):
    nickname: str = Field(min_length=2, max_length=20)
    neighborhood_name: str = Field(min_length=1, max_length=40)
    # 기기 위치(선택). 둘 다 있어야 쓴다. 저장할 때 약 100m 단위로 반올림한다
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    clear_location: bool = False  # true 면 저장된 좌표를 지운다
    search_radius_km: int = 3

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

    @field_validator("item_name", "description", "place_name")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return _strip(value)


class SharePostStatusUpdate(BaseModel):
    status: SharePostStatus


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

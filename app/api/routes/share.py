"""이웃 나눔 라우트: 나눔 프로필 / 게시물 / 1:1 채팅·거래 약속.

친구 프로젝트 이웃냉장고(https://github.com/minu2246/NeighborFridge)의 핵심 기능을 옮겼다 (2026-11-24).
앱은 채팅을 몇 초마다 다시 불러온다(폴링). 조회(GET)는 아무것도 바꾸지 않고, 읽음 표시는 POST .../read 로 한다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import InventoryStatus, MeetStatus, SharePostStatus, TradeType
from app.db.session import get_db
from app.models import ChatMessage, ChatRoom, InventoryItem, SharePost, User
from app.schemas.share import (
    AppointmentRequest,
    ChatMessageCreate,
    ChatMessageOut,
    ChatRoomOut,
    SharePostCreate,
    SharePostOut,
    SharePostStatusUpdate,
    ShareProfile,
    ShareProfileUpdate,
)
from app.services.share import (
    OPEN_STATUSES,
    distance_between,
    effective_status,
    local_today,
    profile_ready,
    round_coord,
    shown_distance,
    visible_to,
)

router = APIRouter(prefix="/share", tags=["share"])

NOT_READY = "먼저 닉네임과 동네를 정해 주세요."
MESSAGES_MAX = 200


def _not_found(what: str = "게시물") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what}을 찾을 수 없어요.")


def _require_ready(user: User) -> None:
    if not profile_ready(user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOT_READY)


def _profile(user: User) -> ShareProfile:
    return ShareProfile(
        nickname=user.nickname,
        neighborhood_name=user.neighborhood_name,
        has_location=user.home_latitude is not None and user.home_longitude is not None,
        search_radius_km=user.search_radius_km,
        ready=profile_ready(user),
    )


def _post_out(db: Session, viewer: User, post: SharePost, owner: User | None = None) -> SharePostOut:
    owner = owner or db.get(User, post.user_id)
    today = local_today(viewer)
    km = distance_between(viewer, post)
    return SharePostOut(
        id=post.id,
        item_name=post.item_name,
        description=post.description,
        expiry_date=post.expiry_date,
        days_left=(post.expiry_date - today).days,
        trade_type=post.trade_type,
        status=effective_status(post, today),
        neighborhood_name=post.neighborhood_name,
        place_name=post.place_name,
        distance_km=None if km is None else shown_distance(km),
        nickname=(owner.nickname if owner and owner.nickname else "이웃"),
        is_mine=post.user_id == viewer.id,
        from_fridge=post.inventory_item_id is not None,
        created_at=post.created_at,
    )


def _get_post(db: Session, viewer: User, post_id: uuid.UUID) -> SharePost:
    post = db.get(SharePost, post_id)
    if post is None or (post.status == SharePostStatus.DELETED and post.user_id != viewer.id):
        raise _not_found()
    return post


# --- 프로필 ---

@router.get("/me", response_model=ShareProfile)
def get_profile(user: User = Depends(get_current_user)) -> ShareProfile:
    return _profile(user)


@router.put("/me", response_model=ShareProfile)
def update_profile(
    body: ShareProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ShareProfile:
    user.nickname = body.nickname
    user.neighborhood_name = body.neighborhood_name
    user.search_radius_km = body.search_radius_km
    if body.clear_location:
        user.home_latitude = user.home_longitude = None
    elif body.latitude is not None and body.longitude is not None:
        user.home_latitude, user.home_longitude = round_coord(body.latitude), round_coord(body.longitude)
    db.commit()
    return _profile(user)


# --- 게시물 ---

@router.post("/posts", response_model=SharePostOut, status_code=status.HTTP_201_CREATED)
def create_post(
    body: SharePostCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> SharePostOut:
    _require_ready(user)
    item_name, expiry = body.item_name, body.expiry_date
    if body.inventory_item_id is not None:
        item = db.get(InventoryItem, body.inventory_item_id)
        if item is None or item.user_id != user.id or item.is_deleted or item.status != InventoryStatus.ACTIVE:
            raise _not_found("냉장고 음식")
        item_name = item_name or item.custom_name[:60]
        expiry = expiry or item.expiry_date
    if not item_name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="음식 이름을 입력해 주세요.")
    if expiry is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="소비기한을 입력해 주세요.")
    if expiry < local_today(user):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="소비기한이 지난 음식은 나눌 수 없어요.")
    post = SharePost(
        user_id=user.id, inventory_item_id=body.inventory_item_id, item_name=item_name, description=body.description,
        expiry_date=expiry, trade_type=body.trade_type, neighborhood_name=user.neighborhood_name,  # type: ignore[arg-type]
        latitude=user.home_latitude, longitude=user.home_longitude, place_name=body.place_name,
    )
    db.add(post)
    db.flush()
    db.refresh(post)
    db.commit()
    return _post_out(db, user, post, user)


@router.get("/posts", response_model=list[SharePostOut])
def list_posts(
    sort: str = Query(default="distance", description="distance 가까운 순 / expiry 기한 임박 순"),
    trade_type: TradeType | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SharePostOut]:
    """동네 나눔 목록 (내 게시물 제외). 기한이 지났거나 끝난 게시물은 빠진다."""
    if sort not in ("distance", "expiry"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 정렬입니다.")
    _require_ready(user)
    today = local_today(user)
    query = sa.select(SharePost, User).join(User, User.id == SharePost.user_id).where(
        SharePost.status.in_(OPEN_STATUSES),
        SharePost.expiry_date >= today,
        SharePost.user_id != user.id,
        User.deleted_at.is_(None),
    )
    if trade_type is not None:
        query = query.where(SharePost.trade_type == trade_type)
    rows = []
    for post, owner in db.execute(query):
        km = distance_between(user, post)
        if visible_to(user, post, km):
            rows.append((km, post, owner))
    if sort == "expiry":
        rows.sort(key=lambda r: (r[1].expiry_date, r[0] if r[0] is not None else 1e9, r[1].created_at))
    else:
        rows.sort(key=lambda r: (r[0] if r[0] is not None else 1e9, r[1].expiry_date, r[1].created_at))
    return [_post_out(db, user, post, owner) for _, post, owner in rows]


@router.get("/posts/mine", response_model=list[SharePostOut])
def my_posts(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SharePostOut]:
    posts = db.scalars(sa.select(SharePost).where(
        SharePost.user_id == user.id, SharePost.status != SharePostStatus.DELETED,
    ).order_by(SharePost.created_at.desc()))
    return [_post_out(db, user, post, user) for post in posts]


@router.get("/posts/{post_id}", response_model=SharePostOut)
def get_post(post_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> SharePostOut:
    return _post_out(db, user, _get_post(db, user, post_id))


@router.patch("/posts/{post_id}", response_model=SharePostOut)
def update_post_status(
    post_id: uuid.UUID, body: SharePostStatusUpdate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> SharePostOut:
    """올린 사람만: 나눔 중 ↔ 예약 중 → 나눔 완료 / 내리기(DELETED). 기한이 지난 게시물은 다시 열 수 없다."""
    post = _get_post(db, user, post_id)
    if post.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="내가 올린 게시물만 바꿀 수 있어요.")
    if body.status == SharePostStatus.EXPIRED:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기한 지남은 자동으로 정해져요.")
    current = effective_status(post, local_today(user))
    if current in (SharePostStatus.EXPIRED, SharePostStatus.COMPLETED, SharePostStatus.DELETED) \
            and body.status in OPEN_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="끝난 게시물은 다시 열 수 없어요.")
    post.status = body.status
    db.commit()
    db.refresh(post)
    return _post_out(db, user, post, user)


# --- 채팅 ---

def _room_for(db: Session, user: User, room_id: uuid.UUID) -> ChatRoom:
    room = db.get(ChatRoom, room_id)
    if room is None or user.id not in (room.owner_id, room.requester_id):
        raise _not_found("채팅방")
    return room


def _message_out(message: ChatMessage, viewer: User) -> ChatMessageOut:
    return ChatMessageOut(id=message.id, seq=message.seq, body=message.body, is_mine=message.sender_id == viewer.id,
                          sent_at=message.sent_at, read=message.read_at is not None)


def _room_out(db: Session, user: User, room: ChatRoom) -> ChatRoomOut:
    post = db.get(SharePost, room.post_id)
    other = db.get(User, room.requester_id if room.owner_id == user.id else room.owner_id)
    last = db.scalar(sa.select(ChatMessage).where(ChatMessage.room_id == room.id).order_by(ChatMessage.seq.desc()).limit(1))
    unread = db.scalar(sa.select(sa.func.count()).select_from(ChatMessage).where(
        ChatMessage.room_id == room.id, ChatMessage.sender_id != user.id, ChatMessage.read_at.is_(None),
    )) or 0
    return ChatRoomOut(
        id=room.id,
        post=_post_out(db, user, post),  # type: ignore[arg-type]
        other_nickname=(other.nickname if other and other.nickname else "이웃"),
        i_am_owner=room.owner_id == user.id,
        meet_at=room.meet_at,
        meet_place=room.meet_place,
        meet_status=room.meet_status,
        meet_proposed_by_me=room.meet_proposed_by == user.id,
        last_message=_message_out(last, user) if last else None,
        unread_count=unread,
    )


def _add_message(db: Session, room: ChatRoom, sender: User, body: str) -> ChatMessage:
    message = ChatMessage(room_id=room.id, sender_id=sender.id, body=body)
    db.add(message)
    db.flush()
    db.refresh(message)
    return message


@router.post("/posts/{post_id}/chat", response_model=ChatRoomOut)
def open_chat(
    post_id: uuid.UUID, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ChatRoomOut:
    """게시물 작성자와의 채팅방을 연다(이미 있으면 그 방). 새로 만들면 201."""
    _require_ready(user)
    post = _get_post(db, user, post_id)
    if post.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="내 게시물에는 채팅을 열 수 없어요.")
    room = db.scalar(sa.select(ChatRoom).where(ChatRoom.post_id == post.id, ChatRoom.requester_id == user.id))
    if room is None:
        if effective_status(post, local_today(user)) not in OPEN_STATUSES:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="끝났거나 기한이 지난 나눔이에요.")
        room = ChatRoom(post_id=post.id, owner_id=post.user_id, requester_id=user.id)
        db.add(room)
        db.flush()
        db.refresh(room)
        db.commit()
        response.status_code = status.HTTP_201_CREATED
    return _room_out(db, user, room)


@router.get("/chats", response_model=list[ChatRoomOut])
def list_chats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ChatRoomOut]:
    rooms = db.scalars(sa.select(ChatRoom).where(sa.or_(ChatRoom.owner_id == user.id, ChatRoom.requester_id == user.id)))
    out = [_room_out(db, user, room) for room in rooms]
    out.sort(key=lambda r: r.last_message.seq if r.last_message else 0, reverse=True)
    return out


@router.get("/chats/{room_id}", response_model=ChatRoomOut)
def get_chat(room_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ChatRoomOut:
    return _room_out(db, user, _room_for(db, user, room_id))


@router.get("/chats/{room_id}/messages", response_model=list[ChatMessageOut])
def list_messages(
    room_id: uuid.UUID,
    after_seq: int = Query(default=0, ge=0, description="이 번호보다 뒤의 메시지만 (폴링용)"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChatMessageOut]:
    room = _room_for(db, user, room_id)
    messages = db.scalars(sa.select(ChatMessage).where(
        ChatMessage.room_id == room.id, ChatMessage.seq > after_seq,
    ).order_by(ChatMessage.seq).limit(MESSAGES_MAX))
    return [_message_out(m, user) for m in messages]


@router.post("/chats/{room_id}/messages", response_model=ChatMessageOut, status_code=status.HTTP_201_CREATED)
def send_message(
    room_id: uuid.UUID, body: ChatMessageCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ChatMessageOut:
    room = _room_for(db, user, room_id)
    message = _add_message(db, room, user, body.body)
    db.commit()
    return _message_out(message, user)


@router.post("/chats/{room_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(room_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    room = _room_for(db, user, room_id)
    db.execute(sa.update(ChatMessage).where(
        ChatMessage.room_id == room.id, ChatMessage.sender_id != user.id, ChatMessage.read_at.is_(None),
    ).values(read_at=sa.func.now()))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _meet_text(meet_at: datetime, place: str, user: User) -> str:
    from zoneinfo import ZoneInfo

    local = meet_at.astimezone(ZoneInfo(user.timezone))
    return f"{local.month}월 {local.day}일 {local.hour:02d}:{local.minute:02d}, {place}"


@router.put("/chats/{room_id}/appointment", response_model=ChatRoomOut)
def propose_appointment(
    room_id: uuid.UUID, body: AppointmentRequest,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ChatRoomOut:
    """거래 약속 제안 (다시 제안하면 덮어쓰고 상대 수락을 다시 기다린다). 채팅에 안내 메시지를 남긴다."""
    room = _room_for(db, user, room_id)
    meet_at = body.meet_at if body.meet_at.tzinfo else body.meet_at.replace(tzinfo=UTC)
    if meet_at <= datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="약속 시간은 지금보다 뒤여야 해요.")
    room.meet_at, room.meet_place = meet_at, body.meet_place
    room.meet_status, room.meet_proposed_by = MeetStatus.PROPOSED, user.id
    _add_message(db, room, user, f"[약속 제안] {_meet_text(meet_at, body.meet_place, user)}")
    db.commit()
    return _room_out(db, user, room)


@router.post("/chats/{room_id}/appointment/accept", response_model=ChatRoomOut)
def accept_appointment(
    room_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ChatRoomOut:
    room = _room_for(db, user, room_id)
    if room.meet_status != MeetStatus.PROPOSED or room.meet_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="수락할 약속 제안이 없어요.")
    if room.meet_proposed_by == user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="내가 낸 제안은 상대가 수락해요.")
    room.meet_status = MeetStatus.ACCEPTED
    _add_message(db, room, user, f"[약속 확정] {_meet_text(room.meet_at, room.meet_place or '', user)}")
    db.commit()
    return _room_out(db, user, room)

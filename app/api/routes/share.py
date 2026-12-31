"""이웃 나눔 라우트: 나눔 프로필 / 게시물 / 1:1 채팅·거래 약속.

친구 프로젝트 이웃냉장고(https://github.com/minu2246/NeighborFridge)의 핵심 기능을 옮겼다 (2026-11-24).
앱은 채팅을 몇 초마다 다시 불러온다(폴링). 조회(GET)는 아무것도 바꾸지 않고, 읽음 표시는 POST .../read 로 한다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import InventoryStatus, MeetStatus, SharePostStatus, TradeType
from app.db.session import get_db
from app.models import ChatMessage, ChatRoom, InventoryItem, SharePost, SharePostLike, ShareReview, User
from app.schemas.share import (
    AppointmentRequest,
    ChatMessageCreate,
    ChatMessageOut,
    ChatRoomOut,
    NeighborProfileOut,
    PendingReviewOut,
    PraiseCount,
    ReceivedReviewOut,
    ReviewCreate,
    LabelReadOut,
    ReviewOptions,
    ShareBadges,
    SharePostCreate,
    SharePostOut,
    SharePostStatusUpdate,
    ShareProfile,
    ShareProfileUpdate,
)
from app.services.share import (
    NEGATIVE_PRAISES,
    OPEN_STATUSES,
    POSITIVE_PRAISES,
    RATING_LABEL,
    allowed_praises,
    manner_temperature,
    distance_between,
    effective_status,
    local_today,
    profile_ready,
    round_coord,
    shown_distance,
    same_demo_scope,
    visible_to,
)
from app.services.share_photos import NAME_PATTERN, PhotoError, delete_photo, photo_dir, save_photo
from app.services.food_knowledge import ALLERGENS as ALLERGEN_INFO
from app.services.food_knowledge import allergens_in
from app.services.label_parser import parse_label
from app.services.share import CARBON_KG_PER_KG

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
        user_id=user.id,
        nickname=user.nickname,
        neighborhood_name=user.neighborhood_name,
        has_location=user.home_latitude is not None and user.home_longitude is not None,
        search_radius_km=user.search_radius_km,
        ready=profile_ready(user),
        notify_reviews=user.share_notify_reviews,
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
        owner_id=post.user_id,
        liked=db.get(SharePostLike, (viewer.id, post.id)) is not None,
        like_count=db.scalar(sa.select(sa.func.count()).select_from(SharePostLike)
                             .where(SharePostLike.post_id == post.id)) or 0,
        photo_url=f"/share/photos/{post.photo_name}" if post.photo_name else None,
        weight_grams=post.weight_grams,
        allergens=[ALLERGEN_INFO[code][0] for code in post.allergens if code in ALLERGEN_INFO],
        allergen_warning=_allergen_warning(viewer, post),
    )


def _allergen_warning(viewer: User, post: SharePost) -> list[str]:
    """보는 사람이 고른 알레르기 중 이 나눔에 들어 있을 수 있는 것 (표시 + 이름 단어). 판정이 아니라 확인 안내."""
    if post.user_id == viewer.id or not viewer.allergens:
        return []
    codes = set(post.allergens) | set(allergens_in(f"{post.item_name} {post.description or ''}"))
    return [ALLERGEN_INFO[c][0] for c in ALLERGEN_INFO if c in codes and c in viewer.allergens]


def _get_post(db: Session, viewer: User, post_id: uuid.UUID) -> SharePost:
    post = db.get(SharePost, post_id)
    if post is None or (post.status == SharePostStatus.DELETED and post.user_id != viewer.id):
        raise _not_found()
    owner = db.get(User, post.user_id)
    if owner is None or not same_demo_scope(viewer, owner):  # FINAL-1 데모 세션 격리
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
    user.share_notify_reviews = body.notify_reviews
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
        # FINAL-3: 공통 식품 정책 — 먹지 않기를 권하는 식품·보관 정보가 부족한 식품은 나눔으로 올리지 않는다
        from app.services.food_policy import assess
        pol = assess(db, user, item)
        if pol.blocked:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="먹지 않기를 권하는 식품이라 나눌 수 없어요.")
        # 보관 위치 기록이 없을 뿐인 식품(E)은 막지 않는다 — 공식 근거 없는 새 일괄 제한을 만들지 않기 위해(나눔은 사용자가 직접 올리는 경우만)
        item_name = item_name or item.custom_name[:60]
        expiry = expiry or item.expiry_date
    if not item_name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="음식 이름을 입력해 주세요.")
    if expiry is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="소비기한을 입력해 주세요.")
    if expiry < local_today(user):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="소비기한이 지난 음식은 나눌 수 없어요.")
    unknown = [code for code in body.allergens if code not in ALLERGEN_INFO]
    if unknown:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 알레르기 항목이 있어요.")
    here = body.latitude is not None and body.longitude is not None
    post = SharePost(
        user_id=user.id, inventory_item_id=body.inventory_item_id, item_name=item_name, description=body.description,
        expiry_date=expiry, trade_type=body.trade_type, neighborhood_name=user.neighborhood_name,  # type: ignore[arg-type]
        latitude=round_coord(body.latitude) if here else user.home_latitude,
        longitude=round_coord(body.longitude) if here else user.home_longitude,
        place_name=body.place_name, weight_grams=body.weight_grams,
        allergens=[code for code in ALLERGEN_INFO if code in set(body.allergens)],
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
        # FINAL-1: 일반 계정에는 데모 계정 게시물이 안 보이고, 데모 계정에는 같은 데모 세션 게시물만 보인다
        User.demo_session_id.is_(None) if user.demo_session_id is None else User.demo_session_id == user.demo_session_id,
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


@router.get("/posts/liked", response_model=list[SharePostOut])
def liked_posts(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SharePostOut]:
    """찜한 게시물 중 아직 나눔 중·예약 중이고 기한이 남은 것 (반경과 상관없이)."""
    today = local_today(user)
    posts = db.scalars(sa.select(SharePost).join(SharePostLike, SharePostLike.post_id == SharePost.id).where(
        SharePostLike.user_id == user.id, SharePost.status.in_(OPEN_STATUSES), SharePost.expiry_date >= today,
    ).order_by(SharePostLike.created_at.desc()))
    return [_post_out(db, user, post) for post in posts]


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
    if body.status == SharePostStatus.COMPLETED and body.completed_room_id is not None:
        room = db.get(ChatRoom, body.completed_room_id)
        if room is None or room.post_id != post.id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이 나눔의 채팅방이 아니에요.")
        post.completed_with = room.requester_id
    post.status = body.status
    if body.status == SharePostStatus.DELETED:
        delete_photo(post.photo_name)
        post.photo_name = None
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
        other_user_id=room.requester_id if room.owner_id == user.id else room.owner_id,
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


# --- 찜 ---

@router.put("/posts/{post_id}/like", response_model=SharePostOut)
def like_post(post_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> SharePostOut:
    post = _get_post(db, user, post_id)
    if post.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="내 게시물은 찜할 수 없어요.")
    if db.get(SharePostLike, (user.id, post.id)) is None:
        db.add(SharePostLike(user_id=user.id, post_id=post.id))
        db.commit()
    return _post_out(db, user, post)


@router.delete("/posts/{post_id}/like", response_model=SharePostOut)
def unlike_post(post_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> SharePostOut:
    post = _get_post(db, user, post_id)
    like = db.get(SharePostLike, (user.id, post.id))
    if like is not None:
        db.delete(like)
        db.commit()
    return _post_out(db, user, post)


# --- 사진 ---

@router.post("/posts/{post_id}/photo", response_model=SharePostOut)
async def upload_photo(
    post_id: uuid.UUID, image: UploadFile = File(...),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> SharePostOut:
    """올린 사람만, 게시물당 1장(다시 올리면 바꿈). JPG·PNG, 5MB 이하. 위치 등 메타데이터는 지우고 저장한다."""
    post = _get_post(db, user, post_id)
    if post.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="내가 올린 게시물만 바꿀 수 있어요.")
    data = await image.read(6 * 1024 * 1024)
    try:
        name = save_photo(data)
    except PhotoError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from None
    old, post.photo_name = post.photo_name, name
    db.commit()
    delete_photo(old)
    return _post_out(db, user, post, user)


@router.get("/photos/{name}")
def get_photo(name: str = Path(pattern=NAME_PATTERN)) -> FileResponse:
    """사진 파일. 이름이 추측할 수 없는 무작위 값이라 화면의 <img> 가 토큰 없이 불러올 수 있게 둔다."""
    path = photo_dir() / name
    if not path.is_file():
        raise _not_found("사진")
    media = "image/png" if name.endswith(".png") else "image/jpeg"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=86400"})


# --- 후기·매너 온도 ---

@router.get("/reviews/options", response_model=ReviewOptions)
def review_options() -> ReviewOptions:
    return ReviewOptions(ratings=RATING_LABEL, positive=list(POSITIVE_PRAISES), negative=list(NEGATIVE_PRAISES))


def _partner(post: SharePost, user: User) -> uuid.UUID | None:
    if post.status != SharePostStatus.COMPLETED or post.completed_with is None:
        return None
    if user.id == post.user_id:
        return post.completed_with
    if user.id == post.completed_with:
        return post.user_id
    return None


@router.get("/reviews/pending", response_model=list[PendingReviewOut])
def pending_reviews(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[PendingReviewOut]:
    """나눔 완료됐는데 아직 내가 후기를 안 남긴 거래."""
    posts = db.scalars(sa.select(SharePost).where(
        SharePost.status == SharePostStatus.COMPLETED,
        SharePost.completed_with.is_not(None),
        sa.or_(SharePost.user_id == user.id, SharePost.completed_with == user.id),
        ~sa.exists().where(ShareReview.post_id == SharePost.id, ShareReview.reviewer_id == user.id),
    ).order_by(SharePost.updated_at.desc()))
    out = []
    for post in posts:
        partner = db.get(User, _partner(post, user))
        out.append(PendingReviewOut(post_id=post.id, item_name=post.item_name,
                                    partner_nickname=(partner.nickname if partner and partner.nickname else "이웃"),
                                    i_was_owner=post.user_id == user.id))
    return out


@router.post("/reviews", status_code=status.HTTP_201_CREATED, response_model=PendingReviewOut)
def create_review(body: ReviewCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> PendingReviewOut:
    if body.rating not in RATING_LABEL:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 평가예요.")
    praises = list(dict.fromkeys(body.praises))
    if any(p not in allowed_praises(body.rating) for p in praises):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="고를 수 없는 항목이 있어요.")
    post = db.get(SharePost, body.post_id)
    partner_id = _partner(post, user) if post else None
    if post is None or partner_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="후기를 남길 거래가 없어요.")
    exists = db.scalar(sa.select(ShareReview.id).where(ShareReview.post_id == post.id, ShareReview.reviewer_id == user.id))
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 후기를 남겼어요.")
    db.add(ShareReview(post_id=post.id, reviewer_id=user.id, reviewee_id=partner_id, rating=body.rating, praises=praises))
    db.commit()
    partner = db.get(User, partner_id)
    return PendingReviewOut(post_id=post.id, item_name=post.item_name,
                            partner_nickname=(partner.nickname if partner and partner.nickname else "이웃"),
                            i_was_owner=post.user_id == user.id)


@router.get("/reviews/received", response_model=list[ReceivedReviewOut])
def received_reviews(
    user_id: uuid.UUID | None = Query(default=None, description="없으면 내 후기"),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[ReceivedReviewOut]:
    target = db.get(User, user_id) if user_id else user
    if target is None or target.is_deleted:
        raise _not_found("이웃")
    rows = db.execute(sa.select(ShareReview, SharePost.item_name, User.nickname)
                      .join(SharePost, SharePost.id == ShareReview.post_id)
                      .join(User, User.id == ShareReview.reviewer_id)
                      .where(ShareReview.reviewee_id == target.id)
                      .order_by(ShareReview.created_at.desc()))
    seen = target.share_reviews_seen_at if target.id == user.id else None
    return [ReceivedReviewOut(rating=r.rating, rating_label=RATING_LABEL[r.rating], praises=r.praises, item_name=item,
                              reviewer_nickname=nick or "이웃", created_at=r.created_at,
                              is_new=target.id == user.id and (seen is None or r.created_at > seen))
            for r, item, nick in rows]


@router.post("/reviews/seen", status_code=status.HTTP_204_NO_CONTENT)
def mark_reviews_seen(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    # M6.3: 후기 작성 시각(DB now())과 같은 시계로 비교 — 서버 시계를 쓰면 순간 시계 차이로 방금 본 후기가 다시 "새 후기"로 남음
    user.share_reviews_seen_at = db.scalar(sa.select(sa.func.now()))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users/{user_id}/profile", response_model=NeighborProfileOut)
def neighbor_profile(
    user_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> NeighborProfileOut:
    """이웃 프로필: 닉네임·동네·매너 온도·받은 칭찬. 좌표·이메일·기기 정보는 없다."""
    target = db.get(User, user_id)
    if target is None or target.is_deleted or not same_demo_scope(user, target):
        raise _not_found("이웃")
    reviews = list(db.scalars(sa.select(ShareReview).where(ShareReview.reviewee_id == target.id)))
    counts: dict[str, int] = {}
    for r in reviews:
        if r.rating > 0:
            for p in r.praises:
                counts[p] = counts.get(p, 0) + 1
    today = local_today(user)
    posts = list(db.scalars(sa.select(SharePost).where(SharePost.user_id == target.id)))
    shared_g = sum(p.weight_grams or 0 for p in posts if p.status == SharePostStatus.COMPLETED)
    talked = sa.exists().where(ChatMessage.room_id == ChatRoom.id)
    rooms = db.execute(sa.select(ChatRoom.owner_id, ChatRoom.requester_id).where(
        sa.or_(ChatRoom.owner_id == target.id, ChatRoom.requester_id == target.id), talked)).all()
    partners = len({r if o == target.id else o for o, r in rooms})
    return NeighborProfileOut(
        user_id=target.id,
        nickname=target.nickname or "이웃",
        neighborhood_name=target.neighborhood_name,
        manner_temperature=manner_temperature([r.rating for r in reviews]),
        review_count=len(reviews),
        completed_count=sum(1 for p in posts if p.status == SharePostStatus.COMPLETED),
        active_count=sum(1 for p in posts if effective_status(p, today) in OPEN_STATUSES),
        praises=[PraiseCount(praise=k, count=v) for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))],
        is_me=target.id == user.id,
        chat_partner_count=partners,
        shared_kg=round(shared_g / 1000, 2),
        carbon_saved_kg=round(shared_g / 1000 * CARBON_KG_PER_KG, 2),
    )


# --- 알림 배지 (앱 안, 푸시 없음) ---

@router.get("/badges", response_model=ShareBadges)
def badges(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ShareBadges:
    """안 읽은 채팅 메시지 · 남길 후기 · 새로 받은 후기 수. 나눔 프로필이 없으면 모두 0."""
    if not profile_ready(user):
        return ShareBadges(unread_chats=0, pending_reviews=0, new_reviews=0, total=0)
    unread = db.scalar(sa.select(sa.func.count()).select_from(ChatMessage).join(ChatRoom, ChatRoom.id == ChatMessage.room_id)
                       .where(sa.or_(ChatRoom.owner_id == user.id, ChatRoom.requester_id == user.id),
                              ChatMessage.sender_id != user.id, ChatMessage.read_at.is_(None))) or 0
    pending = len(pending_reviews(user, db))
    new_query = sa.select(sa.func.count()).select_from(ShareReview).where(ShareReview.reviewee_id == user.id)
    if user.share_reviews_seen_at is not None:
        new_query = new_query.where(ShareReview.created_at > user.share_reviews_seen_at)
    new = (db.scalar(new_query) or 0) if user.share_notify_reviews else 0
    return ShareBadges(unread_chats=unread, pending_reviews=pending, new_reviews=new, total=unread + pending + new)


# --- 포장지 사진 → 자동 입력 ---

@router.post("/label", response_model=LabelReadOut)
async def read_label(image: UploadFile = File(...), user: User = Depends(get_current_user)) -> LabelReadOut:
    """포장지 사진의 글자(OCR 서버 /name)를 규칙으로 해석해 이름·소비기한·내용량·알레르기 표시를 돌려준다.

    자동으로 올리지 않는다 — 앱이 칸만 채우고 사용자가 확인한 뒤 올린다. 사진은 저장하지 않는다.
    """
    from app.api.routes.ocr import _forward

    result = await _forward(image, "/name", "사진 읽기 서버에 연결할 수 없어요. 직접 입력해 주세요.")
    info = parse_label("\n".join(result.get("lines", [])))
    expiry = None
    if info.expiry_date and info.expiry_date >= local_today(user).isoformat():
        expiry = info.expiry_date  # 이미 지난 날짜는 채우지 않는다 (지난 음식은 올릴 수 없음)
    return LabelReadOut(
        item_name=info.item_name, expiry_date=expiry, weight_text=info.weight_text,
        weight_grams=int(info.weight_grams) if info.weight_grams else None,
        allergens=info.allergen_codes, allergen_labels=info.allergens, allergen_label_found=info.allergen_label_found,
    )


# --- 나눔 기록 지우기 (원작의 회원 탈퇴: 이웃 나눔 데이터 완전 삭제) ---

@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_share_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """내 나눔 게시물(사진·채팅·찜·후기 포함), 내가 연 채팅, 내가 쓰거나 받은 후기, 찜, 나눔 프로필을 지운다.
    냉장고·식사 기록은 그대로 둔다. 되돌릴 수 없다."""
    mine = list(db.scalars(sa.select(SharePost).where(SharePost.user_id == user.id)))
    for post in mine:
        delete_photo(post.photo_name)
    db.execute(sa.delete(ShareReview).where(sa.or_(ShareReview.reviewer_id == user.id, ShareReview.reviewee_id == user.id)))
    db.execute(sa.delete(SharePostLike).where(SharePostLike.user_id == user.id))
    db.execute(sa.delete(ChatRoom).where(ChatRoom.requester_id == user.id))  # 메시지는 함께 지워진다
    db.execute(sa.delete(SharePost).where(SharePost.user_id == user.id))  # 방·메시지·찜·후기도 함께
    db.execute(sa.update(SharePost).where(SharePost.completed_with == user.id).values(completed_with=None))
    user.nickname = user.neighborhood_name = None
    user.home_latitude = user.home_longitude = None
    user.search_radius_km = 3
    user.share_reviews_seen_at = None
    user.share_notify_reviews = True
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

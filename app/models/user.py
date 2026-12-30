"""User.

Step 3 에서 이메일 + 비밀번호 인증을 붙인다.
- email 은 소문자로 정규화해 저장하고 unique 로 막는다.
- 비밀번호 원문은 저장하지 않고 bcrypt 해시만 저장한다.
- token_version 을 올리면 그 이전에 발급된 토큰이 모두 무효가 된다 (로그아웃).

2026-09-30 로그인 화면 제거: 앱은 기기별 자동 계정을 쓴다 (migration 0005).
- 기기 계정은 email·password_hash 가 없고 device_key_hash(기기 키의 sha256)만 있다.
- 이메일 계정 경로(/auth/signup·login)는 서버에 남아 있지만 앱에서는 쓰지 않는다.
- 앱을 지우거나 폰을 바꿀 때는 복구 코드(recovery_code_hash)로 새 기기 키를 이 계정에 연결한다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, uuid_pk


class User(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        sa.CheckConstraint("email IS NOT NULL OR device_key_hash IS NOT NULL", name="has_identity"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str | None] = mapped_column(sa.Text, nullable=True, unique=True)
    password_hash: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    device_key_hash: Mapped[str | None] = mapped_column(sa.Text, nullable=True, unique=True)
    # 기기 옮기기용 복구 코드의 sha256 (migration 0011). 원문은 만들 때 한 번만 앱에 보여주고 저장하지 않는다.
    recovery_code_hash: Mapped[str | None] = mapped_column(sa.Text, nullable=True, unique=True)
    recovery_code_created_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # 식후 불편감 기록 별도 동의 시각 (migration 0012). NULL = 동의 안 함 → 기록 저장 불가
    symptom_consent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # 알레르기 재료 (사용자가 고름, 식약처 표시 대상 기준 코드 목록, migration 0014). 먹기 전 경고에만 쓴다
    allergens: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # 시연용 '예시 냉장고' 를 채운 시각 (migration 0018). NULL 이 아니면 실사용 집계(scripts/usage_summary.py)에서 뺀다
    demo_seeded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # FINAL-1 데모 모드: 같은 데모 세션(체험자 + 가상 이웃)끼리만 서로 보인다. 일반 계정은 None.
    demo_session_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(), nullable=True, index=True)
    demo_scenario: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    demo_role: Mapped[str | None] = mapped_column(sa.String(10), nullable=True)  # OWNER / NEIGHBOR
    # 이웃 나눔 프로필 (migration 0019). 닉네임·동네가 있어야 나눔을 올리거나 채팅할 수 있다.
    # 좌표는 약 100m 단위(소수 셋째 자리)로 반올림해 저장하고, 다른 사람에게는 거리만 보여준다
    nickname: Mapped[str | None] = mapped_column(sa.String(20), nullable=True)
    neighborhood_name: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    home_latitude: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    home_longitude: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    search_radius_km: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="3")
    # 받은 후기를 마지막으로 본 시각 (새 후기 배지용, migration 0020)
    share_reviews_seen_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # 새 후기 배지 받기 (끄면 배지에서 뺀다, migration 0021)
    share_notify_reviews: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.true())
    # 사용자 로컬 날짜 기준 집계용 (docs/mvp-v0_1-freeze.md 7-1 #5)
    timezone: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default="Asia/Seoul"
    )
    token_version: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, server_default="0"
    )

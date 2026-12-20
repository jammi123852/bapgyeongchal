"""RecoveryCodeAttempt — 복구 코드 brute-force 제한 (migration 0015).

클라이언트(IP)별로 틀린 시도만 남긴다. 원문 코드는 저장하지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class RecoveryCodeAttempt(Base):
    __tablename__ = "recovery_code_attempts"

    id: Mapped[uuid.UUID] = uuid_pk()
    client_key: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

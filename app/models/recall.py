"""M4 (migration 0030) — 회수·판매중지 공고 사본과 조회 기록. 공식 필드에 없는 값은 비워 둔다(지어내지 않음)."""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk


class RecallNotice(Base):
    __tablename__ = "recall_notices"
    __table_args__ = (sa.CheckConstraint("source IN ('I0490', 'MOCK')", name="source_values"),
                      sa.UniqueConstraint("source", "seq", name="source"))
    id: Mapped[uuid.UUID] = uuid_pk()
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)
    seq: Mapped[str] = mapped_column(sa.Text, nullable=False)  # RTRVLDSUSE_SEQ
    product_name: Mapped[str] = mapped_column(sa.Text, nullable=False)  # PRDTNM
    maker: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # BSSHNM
    barcode: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # BRCDNO
    mnf_date: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # MNFDT (원문 그대로)
    expiry: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # DISTBTMLMT (원문 그대로)
    reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # RTRVLPRVNS
    food_type: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # PRDLST_TYPE / PRDLST_CD_NM
    grade: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # RTRVL_GRDCD_NM
    unit: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # FRMLCUNIT
    method: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # RTRVLPLANDOC_RTRVLMTHD
    registered: Mapped[str | None] = mapped_column(sa.Text, nullable=True)  # CRET_DTM
    raw: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class RecallFetch(Base):
    __tablename__ = "recall_fetches"
    __table_args__ = (sa.CheckConstraint("status IN ('OK', 'ERROR', 'NOT_ENABLED', 'NO_KEY')", name="status_values"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False)
    message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())

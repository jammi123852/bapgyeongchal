"""M5: 증상 사건 관계(symptom_logs 열 3개) + 공동 식사 웹 확인 링크·응답(앱 설치 없이 참여).

symptom_logs.episode_relation: NEW(새 증상) / CONTINUING(계속) / WORSENED(악화) / IMPROVED(호전) / RECURRED(괜찮아졌다가 다시) /
UNKNOWN(모름) / NULL(묻지 않음 — 기존 기록 전부). 기존 행은 NULL 그대로 둔다(관계를 추정해 채우지 않는다).
episode_prev_id: 이어지는 앞 기록(사용자가 고른 것). episode_answered_at: 답한 시각.

shared_meal_guest_links: 웹 확인 링크. 토큰 원문은 저장하지 않고 sha256 만. 1회 응답용(used_at), 만료·취소.
shared_meal_guest_responses: 링크로 받은 응답(본인 응답). 일반 식사 동의와 건강정보 동의를 따로 저장.
관리 토큰(sha256)으로 본인이 고치기·지우기·건강정보 철회. 지우면 실제 삭제.

Revision ID: 0031_episodes_guest_m5
Revises: 0030_recalls_m4
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0031_episodes_guest_m5"
down_revision: Union[str, None] = "0030_recalls_m4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.add_column("symptom_logs", sa.Column("episode_relation", sa.Text(), nullable=True))
    op.add_column("symptom_logs", sa.Column("episode_prev_id", sa.Uuid(), nullable=True))
    op.add_column("symptom_logs", _ts("episode_answered_at"))
    op.create_check_constraint(
        op.f("ck_symptom_logs_episode_relation_values"), "symptom_logs",
        "episode_relation IS NULL OR episode_relation IN ('NEW', 'CONTINUING', 'WORSENED', 'IMPROVED', 'RECURRED', 'UNKNOWN')")
    op.create_foreign_key(op.f("fk_symptom_logs_episode_prev_id_symptom_logs"), "symptom_logs", "symptom_logs",
                          ["episode_prev_id"], ["id"], ondelete="SET NULL")

    op.create_table(
        "shared_meal_guest_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shared_meal_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        _ts("expires_at", False), _ts("revoked_at"), _ts("used_at"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["shared_meal_id"], ["shared_meals.id"], name=op.f("fk_shared_meal_guest_links_shared_meal_id_shared_meals"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_shared_meal_guest_links_created_by_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_guest_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_shared_meal_guest_links_token_hash")),
    )
    op.create_table(
        "shared_meal_guest_responses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("shared_meal_id", sa.Uuid(), nullable=False),
        sa.Column("manage_hash", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        _ts("general_consent_at", False),
        sa.Column("intakes", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        _ts("health_consent_at"), _ts("health_share_at"),
        sa.Column("wellbeing", sa.Text(), nullable=True),
        sa.Column("symptoms", JSONB(), nullable=True),
        _ts("onset_at"), _ts("observed_at"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ts("updated_at", False),
        sa.CheckConstraint("wellbeing IS NULL OR wellbeing IN ('OK', 'UNCOMFORTABLE', 'DK', 'DECLINE')",
                           name=op.f("ck_shared_meal_guest_responses_wellbeing_values")),
        sa.CheckConstraint("(health_consent_at IS NOT NULL) OR (wellbeing IS NULL AND symptoms IS NULL AND onset_at IS NULL AND health_share_at IS NULL)",
                           name=op.f("ck_shared_meal_guest_responses_health_needs_consent")),
        sa.ForeignKeyConstraint(["link_id"], ["shared_meal_guest_links.id"], name=op.f("fk_shared_meal_guest_responses_link_id_shared_meal_guest_links"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shared_meal_id"], ["shared_meals.id"], name=op.f("fk_shared_meal_guest_responses_shared_meal_id_shared_meals"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_meal_guest_responses")),
        sa.UniqueConstraint("manage_hash", name=op.f("uq_shared_meal_guest_responses_manage_hash")),
        sa.UniqueConstraint("link_id", name=op.f("uq_shared_meal_guest_responses_link_id")),
    )


def downgrade() -> None:
    op.drop_table("shared_meal_guest_responses")
    op.drop_table("shared_meal_guest_links")
    op.drop_constraint(op.f("fk_symptom_logs_episode_prev_id_symptom_logs"), "symptom_logs", type_="foreignkey")
    op.drop_constraint(op.f("ck_symptom_logs_episode_relation_values"), "symptom_logs", type_="check")
    for c in ("episode_answered_at", "episode_prev_id", "episode_relation"):
        op.drop_column("symptom_logs", c)

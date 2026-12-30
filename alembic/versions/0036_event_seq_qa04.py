"""QA-04: 사건 기록 표 5개에 시계와 무관한 기록 순서 열 seq 추가.

이 PC(WSL)에서 DB·파이썬 시계가 2분에 4번, 약 3.5초씩 뒤로 가는 것을 측정했다(outputs/qa03/logs/clock_probe.log).
created_at(clock_timestamp) 순서는 그때 뒤집힐 수 있다 — 몇 초 안에 연달아 기록한 보관 변경의 순서가 바뀌면 마지막 보관 위치가 틀린다.
seq 는 DB 시퀀스라 시계와 무관하게 넣은 순서대로 커진다. 기존 행은 (created_at, id) 순서로 채운다(값 삭제·변경 없음, 열 추가만).
되돌리기: downgrade 가 열·시퀀스만 지운다.

Revision ID: 0036_event_seq_qa04
Revises: 0035_event_clock_final3
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0036_event_seq_qa04"
down_revision: Union[str, None] = "0035_event_clock_final3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("leftover_events", "storage_events", "inventory_item_events", "item_uses", "meal_facts")


def upgrade() -> None:
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ADD COLUMN seq bigint")
        op.execute(f"UPDATE {t} SET seq = s.rn FROM (SELECT id, row_number() OVER (ORDER BY created_at, id) AS rn FROM {t}) s WHERE {t}.id = s.id")
        op.execute(f"CREATE SEQUENCE {t}_seq_seq OWNED BY {t}.seq")
        op.execute(f"SELECT setval('{t}_seq_seq', COALESCE((SELECT max(seq) FROM {t}), 0) + 1, false)")
        op.execute(f"ALTER TABLE {t} ALTER COLUMN seq SET DEFAULT nextval('{t}_seq_seq')")
        op.execute(f"ALTER TABLE {t} ALTER COLUMN seq SET NOT NULL")
        op.execute(f"ALTER TABLE {t} ADD CONSTRAINT uq_{t}_seq UNIQUE (seq)")


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS uq_{t}_seq")
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS seq")

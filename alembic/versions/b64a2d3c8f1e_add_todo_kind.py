"""add todo kind and backfill Notion schedules

Revision ID: b64a2d3c8f1e
Revises: 8ac21f7e39b4
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b64a2d3c8f1e"
down_revision: Union[str, Sequence[str], None] = "8ac21f7e39b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("todos") as batch_op:
        batch_op.add_column(sa.Column("kind", sa.String(length=20), server_default="task", nullable=False))
        batch_op.create_check_constraint("ck_todos_kind", "kind IN ('schedule', 'task')")
    op.execute(sa.text(
        "UPDATE todos SET kind = 'schedule' "
        "WHERE json_extract(source_metadata, '$.notionKind') = '일정'"
    ))


def downgrade() -> None:
    with op.batch_alter_table("todos") as batch_op:
        batch_op.drop_constraint("ck_todos_kind", type_="check")
        batch_op.drop_column("kind")

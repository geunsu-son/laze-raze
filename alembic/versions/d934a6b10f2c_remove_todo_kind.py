"""derive todo display from its date and start time

Revision ID: d934a6b10f2c
Revises: c1a7b2e4d913
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d934a6b10f2c"
down_revision: Union[str, Sequence[str], None] = "c1a7b2e4d913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("PRAGMA foreign_keys=OFF"))
    op.execute(sa.text(
        "UPDATE todos SET source_metadata = json_remove(source_metadata, '$.notionKind') "
        "WHERE json_type(source_metadata, '$.notionKind') IS NOT NULL"
    ))
    with op.batch_alter_table("todos") as batch_op:
        batch_op.drop_constraint("ck_todos_kind", type_="check")
        batch_op.drop_column("kind")
    op.execute(sa.text("PRAGMA foreign_keys=ON"))


def downgrade() -> None:
    with op.batch_alter_table("todos") as batch_op:
        batch_op.add_column(sa.Column("kind", sa.String(length=20), server_default="task", nullable=False))
        batch_op.create_check_constraint("ck_todos_kind", "kind IN ('schedule', 'task')")

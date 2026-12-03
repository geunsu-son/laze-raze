"""add month calendar week start preference

Revision ID: 8ac21f7e39b4
Revises: 3d86d4db189b
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8ac21f7e39b4"
down_revision: Union[str, Sequence[str], None] = "3d86d4db189b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("prefs", sa.Column("month_week_starts_on", sa.String(length=10), server_default="sunday", nullable=False))


def downgrade() -> None:
    op.drop_column("prefs", "month_week_starts_on")

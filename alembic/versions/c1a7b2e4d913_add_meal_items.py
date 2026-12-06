"""store meal foods and calorie adjustments as items

Revision ID: c1a7b2e4d913
Revises: b64a2d3c8f1e
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1a7b2e4d913"
down_revision: Union[str, Sequence[str], None] = "b64a2d3c8f1e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "meal_items",
        sa.Column("id", sa.String(length=120), nullable=False),
        sa.Column("meal_id", sa.String(length=120), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("kcal", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="food"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("kind IN ('food', 'adjustment')", name="ck_meal_items_kind"),
        sa.CheckConstraint("kcal IS NULL OR kcal BETWEEN 0 AND 5000", name="ck_meal_items_kcal"),
        sa.CheckConstraint("(kind = 'food' AND name IS NOT NULL AND length(trim(name)) > 0) OR (kind = 'adjustment' AND name IS NULL AND kcal IS NOT NULL)", name="ck_meal_items_value"),
        sa.ForeignKeyConstraint(["meal_id"], ["meals.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_meal_items_meal_position", "meal_items", ["meal_id", "position"])
    op.execute(sa.text(
        "INSERT INTO meal_items (id, meal_id, name, kcal, kind, position, created_at, updated_at, version) "
        "SELECT id || ':food:1', id, title, kcal, 'food', 0, created_at, updated_at, 1 FROM meals"
    ))


def downgrade() -> None:
    op.drop_index("ix_meal_items_meal_position", table_name="meal_items")
    op.drop_table("meal_items")

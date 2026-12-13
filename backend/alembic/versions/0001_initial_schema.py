"""initial schema baseline for AILOVE 21 ORM tables

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-13 19:25:00
"""
from __future__ import annotations

from alembic import op

from app.models import Base  # noqa: F401 - 注册全部 ORM 表结构到 Base.metadata

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_offline = bool(op.get_context().as_sql)
    Base.metadata.create_all(bind=bind, checkfirst=not is_offline)


def downgrade() -> None:
    bind = op.get_bind()
    is_offline = bool(op.get_context().as_sql)
    Base.metadata.drop_all(bind=bind, checkfirst=not is_offline)

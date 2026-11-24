"""Initial schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-24
"""

from alembic import op

from app.db import metadata

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Single source of truth for the schema lives in app/db.py.
    metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    metadata.drop_all(bind=op.get_bind())

"""create refresh sources

Revision ID: 20261209_01
Revises: 20261207_01
Create Date: 2026-12-09 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_01"
down_revision: str | None = "20261207_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "refresh_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("origin", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(title) <> ''", name="ck_refresh_sources_title_not_blank"),
        sa.CheckConstraint(
            "source_type IN ('learn_docs', 'learn_troubleshoot', 'github_docs_repo', "
            "'github_repo_issue')",
            name="ck_refresh_sources_source_type_allowed",
        ),
        sa.CheckConstraint(
            "origin IN ('poc_report', 'existing_record', 'operator')",
            name="ck_refresh_sources_origin_allowed",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("url", name="uq_refresh_sources_url"),
    )


def downgrade() -> None:
    op.drop_table("refresh_sources")

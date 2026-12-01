"""legal_amendments: graph sua doi giua cac van ban (canh theo su kien, co ngay hieu luc)

Revision ID: 0004_legal_amendments
Revises: 0003_household_profile
Create Date: 2026-11-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_legal_amendments"
down_revision: str | Sequence[str] | None = "0003_household_profile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "legal_amendments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("van_ban_bi_sua", sa.String(120), nullable=False),
        sa.Column("dieu", sa.Integer(), nullable=True),
        sa.Column("van_ban_sua", sa.String(120), nullable=False),
        sa.Column("dieu_sua", sa.Integer(), nullable=True),
        sa.Column("hieu_luc_tu", sa.Date(), nullable=False),
        sa.Column("noi_dung", sa.String(1000), nullable=False, server_default=""),
        sa.Column("nguon", sa.String(20), nullable=False, server_default="upload"),
        sa.Column("upload_doc_id", sa.Uuid(), sa.ForeignKey("legal_documents.id", ondelete="CASCADE"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_legal_amendments_van_ban_bi_sua", "legal_amendments", ["van_ban_bi_sua"])
    op.create_index("ix_legal_amendments_upload_doc_id", "legal_amendments", ["upload_doc_id"])


def downgrade() -> None:
    op.drop_table("legal_amendments")

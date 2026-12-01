"""receipts: file chung tu theo ho; thong tin hoa don + cach thanh toan cho dong chi phi

Revision ID: 0005_receipts
Revises: 0004_legal_amendments
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_receipts"
down_revision: str | Sequence[str] | None = "0004_legal_amendments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("household_id", sa.Uuid(), sa.ForeignKey("households.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mime", sa.String(50), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("ten_goc", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_receipts_household_id", "receipts", ["household_id"])
    for table in ("revenue_entries", "expense_entries"):
        op.add_column(table, sa.Column("receipt_id", sa.Uuid(), nullable=True))
        op.create_foreign_key(f"fk_{table}_receipt", table, "receipts", ["receipt_id"], ["id"], ondelete="SET NULL")
        op.create_index(f"ix_{table}_receipt_id", table, ["receipt_id"])
    op.add_column("expense_entries", sa.Column("hinh_thuc_thanh_toan", sa.String(20), nullable=True))
    op.add_column("expense_entries", sa.Column("so_hoa_don", sa.String(50), nullable=True))
    op.add_column("expense_entries", sa.Column("nguoi_ban", sa.String(255), nullable=True))
    op.add_column("expense_entries", sa.Column("mst_nguoi_ban", sa.String(20), nullable=True))
    op.add_column("expense_entries", sa.Column("nguon", sa.String(20), nullable=False, server_default="nhap_tay"))


def downgrade() -> None:
    for col in ("nguon", "mst_nguoi_ban", "nguoi_ban", "so_hoa_don", "hinh_thuc_thanh_toan"):
        op.drop_column("expense_entries", col)
    for table in ("revenue_entries", "expense_entries"):
        op.drop_index(f"ix_{table}_receipt_id", table_name=table)
        op.drop_constraint(f"fk_{table}_receipt", table, type_="foreignkey")
        op.drop_column(table, "receipt_id")
    op.drop_index("ix_receipts_household_id", table_name="receipts")
    op.drop_table("receipts")

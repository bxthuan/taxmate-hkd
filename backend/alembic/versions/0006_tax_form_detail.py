"""tax_forms.chi_tiet: anh chup so lieu luc lap to khai (ty le, doanh thu tinh thue TNCN, thong tin ho)
cho ban xem truoc va PDF mau 01/CNKD (Thong tu 50/2026/TT-BTC)

Revision ID: 0006_tax_form_detail
Revises: 0005_receipts
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_tax_form_detail"
down_revision: str | Sequence[str] | None = "0005_receipts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tax_forms", sa.Column("chi_tiet", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("tax_forms", "chi_tiet")

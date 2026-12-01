"""households: them thong tin ho kinh doanh (chu ho, dien thoai, dia chi, so DKKD, ngay bat dau KD)

Revision ID: 0003_household_profile
Revises: 0002_jobs
Create Date: 2026-11-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_household_profile"
down_revision: str | Sequence[str] | None = "0002_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = [
    sa.Column("chu_ho", sa.String(255), nullable=True),
    sa.Column("so_dien_thoai", sa.String(20), nullable=True),
    sa.Column("dia_chi", sa.String(500), nullable=True),
    sa.Column("so_dkkd", sa.String(50), nullable=True),
    sa.Column("ngay_bat_dau", sa.Date(), nullable=True),
]


def upgrade() -> None:
    for col in COLUMNS:
        op.add_column("households", col)


def downgrade() -> None:
    for col in reversed(COLUMNS):
        op.drop_column("households", col.name)

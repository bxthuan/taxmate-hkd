"""baseline: schema hien co truoc khi dung Alembic (tao bang create_all + SCHEMA_PATCHES)

DB cu (da co bang, chua co alembic_version) KHONG chay revision nay ma duoc stamp (xem app.db.session._upgrade).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def _created() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(col: str, target: str, ondelete: str, nullable: bool = False) -> sa.Column:
    return sa.Column(col, sa.Uuid(), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "users", _id(),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(10), server_default="user", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        _created(),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "households", _id(),
        _fk("user_id", "users.id", "CASCADE"),
        sa.Column("ten_ho", sa.String(255), nullable=False),
        sa.Column("mst", sa.String(20)),
        sa.Column("nhom_nganh", sa.String(30), nullable=False),
        sa.Column("dia_ban", sa.String(255)),
        sa.Column("ky_ke_khai", sa.String(10), nullable=False),
        sa.Column("phuong_phap_tncn", sa.String(20)),
        sa.Column("nam_chon_phuong_phap", sa.Integer()),
        sa.UniqueConstraint("user_id"),
    )

    op.create_table(
        "revenue_entries", _id(),
        _fk("household_id", "households.id", "CASCADE"),
        sa.Column("ngay", sa.Date(), nullable=False),
        sa.Column("so_tien", sa.BigInteger(), nullable=False),
        sa.Column("mo_ta", sa.String(255), nullable=False),
        sa.Column("nguon", sa.String(20), nullable=False),
    )
    op.create_index("ix_revenue_entries_household_id", "revenue_entries", ["household_id"])
    op.create_index("ix_revenue_entries_ngay", "revenue_entries", ["ngay"])

    op.create_table(
        "expense_entries", _id(),
        _fk("household_id", "households.id", "CASCADE"),
        sa.Column("ngay", sa.Date(), nullable=False),
        sa.Column("so_tien", sa.BigInteger(), nullable=False),
        sa.Column("mo_ta", sa.String(255), nullable=False),
        sa.Column("loai_chung_tu", sa.String(30), nullable=False),
        sa.Column("hop_le", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_expense_entries_household_id", "expense_entries", ["household_id"])
    op.create_index("ix_expense_entries_ngay", "expense_entries", ["ngay"])

    op.create_table(
        "tax_forms", _id(),
        _fk("household_id", "households.id", "CASCADE"),
        sa.Column("mau", sa.String(30), nullable=False),
        sa.Column("nam", sa.Integer(), nullable=False),
        sa.Column("quy", sa.Integer(), nullable=False),
        sa.Column("phuong_phap", sa.String(20), nullable=False),
        sa.Column("doanh_thu", sa.BigInteger(), nullable=False),
        sa.Column("thue_gtgt", sa.BigInteger(), nullable=False),
        sa.Column("thue_tncn", sa.BigInteger()),
        sa.Column("trang_thai", sa.String(20), nullable=False),
        _created(),
    )
    op.create_index("ix_tax_forms_household_id", "tax_forms", ["household_id"])

    op.create_table(
        "threads", _id(),
        _fk("user_id", "users.id", "CASCADE"),
        sa.Column("title", sa.String(255), nullable=False),
        _created(),
    )
    op.create_index("ix_threads_user_id", "threads", ["user_id"])

    op.create_table(
        "legal_documents", _id(),
        sa.Column("so_hieu", sa.String(255), nullable=False),
        sa.Column("ten", sa.String(500), nullable=False),
        sa.Column("loai", sa.String(100), nullable=False),
        sa.Column("ngay_ban_hanh", sa.Date()),
        sa.Column("hieu_luc_tu", sa.Date()),
        sa.Column("hieu_luc_den", sa.Date()),
        sa.Column("nguon", sa.String(500), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("trang_thai", sa.String(20), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        _fk("uploaded_by", "users.id", "SET NULL", nullable=True),
        _created(),
    )
    op.create_index("ix_legal_documents_sha256", "legal_documents", ["sha256"])

    op.create_table(
        "channel_links", _id(),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("external_chat_id", sa.String(64), nullable=False),
        _fk("user_id", "users.id", "CASCADE"),
        _fk("thread_id", "threads.id", "SET NULL", nullable=True),
        _created(),
        sa.UniqueConstraint("channel", "external_chat_id", name="uq_channel_chat"),
    )
    op.create_index("ix_channel_links_user_id", "channel_links", ["user_id"])

    op.create_table(
        "channel_link_codes",
        sa.Column("code", sa.String(16), primary_key=True),
        sa.Column("channel", sa.String(20), nullable=False),
        _fk("user_id", "users.id", "CASCADE"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_channel_link_codes_user_id", "channel_link_codes", ["user_id"])

    op.create_table(
        "personal_access_tokens", _id(),
        _fk("user_id", "users.id", "CASCADE"),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("allow_write", sa.Boolean(), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        _created(),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_personal_access_tokens_user_id", "personal_access_tokens", ["user_id"])
    op.create_index("ix_personal_access_tokens_token_hash", "personal_access_tokens", ["token_hash"], unique=True)

    op.create_table(
        "agent_configs", _id(),
        _fk("household_id", "households.id", "CASCADE", nullable=True),
        sa.Column("agent", sa.String(40), nullable=False),
        sa.Column("instructions", sa.Text()),
        sa.Column("temperature", sa.Float()),
        sa.Column("max_tool_rounds", sa.Integer()),
        sa.Column("model", sa.String(120)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_agent_configs_household_id", "agent_configs", ["household_id"])


def downgrade() -> None:
    for t in ("agent_configs", "personal_access_tokens", "channel_link_codes", "channel_links", "legal_documents",
              "threads", "tax_forms", "expense_entries", "revenue_entries", "households", "users"):
        op.drop_table(t)

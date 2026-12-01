"""ORM models (SQLAlchemy 2)."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _uuid()
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default="user", server_default="user")  # "admin" | "user"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")  # admin khoa tai khoan
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Household(Base):
    """Ho kinh doanh. Moi user so huu dung mot ho."""
    __tablename__ = "households"
    id: Mapped[uuid.UUID] = _uuid()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    ten_ho: Mapped[str] = mapped_column(String(255))
    mst: Mapped[str | None] = mapped_column(String(20))
    nhom_nganh: Mapped[str] = mapped_column(String(30), default="hang_hoa")
    dia_ban: Mapped[str | None] = mapped_column(String(255))
    ky_ke_khai: Mapped[str] = mapped_column(String(10), default="quy")
    phuong_phap_tncn: Mapped[str | None] = mapped_column(String(20))  # "ty_le" | "thu_nhap"
    nam_chon_phuong_phap: Mapped[int | None] = mapped_column(Integer)
    # Thong tin ho (migration 0003). Khong dua vao prompt LLM (du lieu ca nhan).
    chu_ho: Mapped[str | None] = mapped_column(String(255))
    so_dien_thoai: Mapped[str | None] = mapped_column(String(20))
    dia_chi: Mapped[str | None] = mapped_column(String(500))
    so_dkkd: Mapped[str | None] = mapped_column(String(50))  # so giay chung nhan dang ky ho kinh doanh
    ngay_bat_dau: Mapped[date | None] = mapped_column(Date)


class Receipt(Base):
    """File chung tu (anh / PDF) cua MOT ho. File nam o <receipts_dir>/<household_id>/<id><ext>: duong dan suy ra
    tu id, khong luu trong DB va khong lay tu ten file nguoi dung -> khong the tro sang thu muc ho khac."""
    __tablename__ = "receipts"
    id: Mapped[uuid.UUID] = _uuid()
    household_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    mime: Mapped[str] = mapped_column(String(50))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    ten_goc: Mapped[str] = mapped_column(String(255), default="")  # chi de hien thi
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RevenueEntry(Base):
    __tablename__ = "revenue_entries"
    id: Mapped[uuid.UUID] = _uuid()
    household_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    ngay: Mapped[date] = mapped_column(Date, index=True)
    so_tien: Mapped[int] = mapped_column(BigInteger)
    mo_ta: Mapped[str] = mapped_column(String(255), default="")
    nguon: Mapped[str] = mapped_column(String(20), default="nhap_tay")  # nhap_tay | ocr
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("receipts.id", ondelete="SET NULL"), index=True)


class ExpenseEntry(Base):
    __tablename__ = "expense_entries"
    id: Mapped[uuid.UUID] = _uuid()
    household_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    ngay: Mapped[date] = mapped_column(Date, index=True)
    so_tien: Mapped[int] = mapped_column(BigInteger)
    mo_ta: Mapped[str] = mapped_column(String(255), default="")
    loai_chung_tu: Mapped[str] = mapped_column(String(30), default="hoa_don")  # hoa_don | hop_dong | khong_co
    hop_le: Mapped[bool] = mapped_column(Boolean, default=True)  # duoc tru (ghi lai luc luu; khi doc tinh lai)
    hinh_thuc_thanh_toan: Mapped[str | None] = mapped_column(String(20))  # tien_mat | chuyen_khoan | the | vi_dien_tu
    so_hoa_don: Mapped[str | None] = mapped_column(String(50))
    nguoi_ban: Mapped[str | None] = mapped_column(String(255))
    mst_nguoi_ban: Mapped[str | None] = mapped_column(String(20))
    nguon: Mapped[str] = mapped_column(String(20), default="nhap_tay")  # nhap_tay | ocr
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("receipts.id", ondelete="SET NULL"), index=True)


class TaxForm(Base):
    __tablename__ = "tax_forms"
    id: Mapped[uuid.UUID] = _uuid()
    household_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    mau: Mapped[str] = mapped_column(String(30), default="01/CNKD")
    nam: Mapped[int] = mapped_column(Integer)
    quy: Mapped[int] = mapped_column(Integer)
    phuong_phap: Mapped[str] = mapped_column(String(20))
    doanh_thu: Mapped[int] = mapped_column(BigInteger)
    thue_gtgt: Mapped[int] = mapped_column(BigInteger)
    thue_tncn: Mapped[int | None] = mapped_column(BigInteger)
    trang_thai: Mapped[str] = mapped_column(String(20), default="da_duyet")
    # Anh chup so lieu luc lap (ty le, doanh thu tinh thue TNCN, thong tin ho) cho ban xem truoc / PDF mau 01/CNKD
    chi_tiet: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LegalDocument(Base):
    """Van ban phap luat do quan tri upload. Trang thai: dang_xu_ly -> da_nap | can_xem_lai | loi."""
    __tablename__ = "legal_documents"
    id: Mapped[uuid.UUID] = _uuid()
    # Cac truong metadata do pipeline tu nhan dien tu noi dung van ban (nguoi dung chi upload file)
    so_hieu: Mapped[str] = mapped_column(String(255), default="Đang nhận diện…")
    ten: Mapped[str] = mapped_column(String(500), default="")
    loai: Mapped[str] = mapped_column(String(100), default="")
    ngay_ban_hanh: Mapped[date | None] = mapped_column(Date)
    hieu_luc_tu: Mapped[date | None] = mapped_column(Date)
    hieu_luc_den: Mapped[date | None] = mapped_column(Date)
    nguon: Mapped[str] = mapped_column(String(500), default="Upload")
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    trang_thai: Mapped[str] = mapped_column(String(20), default="dang_xu_ly")
    report: Mapped[dict] = mapped_column(JSON, default=dict)  # ket qua tung buoc pipeline
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    """Hang doi job nen ben vung (app/jobs): queued -> running -> done | failed (thu lai toi max_attempts).

    Worker nhan job bang SELECT ... FOR UPDATE SKIP LOCKED nen nhieu worker / nhieu tien trinh khong tranh nhau.
    """
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_after", "status", "run_after"),)
    id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LegalAmendment(Base):
    """Graph sua doi (canh = su kien): Dieu `dieu` cua `van_ban_bi_sua` bi sua boi `van_ban_sua` (Dieu `dieu_sua`)
    tu ngay `hieu_luc_tu`. dieu NULL = ca van ban. nguon: he_thong (sources.yaml) | upload (buoc phan tich anh huong)."""
    __tablename__ = "legal_amendments"
    id: Mapped[uuid.UUID] = _uuid()
    van_ban_bi_sua: Mapped[str] = mapped_column(String(120), index=True)
    dieu: Mapped[int | None] = mapped_column(Integer)
    van_ban_sua: Mapped[str] = mapped_column(String(120))
    dieu_sua: Mapped[int | None] = mapped_column(Integer)
    hieu_luc_tu: Mapped[date] = mapped_column(Date)
    noi_dung: Mapped[str] = mapped_column(String(1000), default="")
    nguon: Mapped[str] = mapped_column(String(20), default="upload")
    upload_doc_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("legal_documents.id", ondelete="CASCADE"),
                                                            index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

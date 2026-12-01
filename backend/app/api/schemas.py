"""Hop dong du lieu cua API (Pydantic). Validate o bien, tra 422 neu sai."""
import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

NhomNganh = Literal["hang_hoa", "dich_vu", "san_xuat_van_tai", "khac"]
LoaiChungTu = Literal["hoa_don", "hop_dong", "khong_co"]
HinhThucThanhToan = Literal["tien_mat", "chuyen_khoan", "the", "vi_dien_tu"]
MST_PATTERN = r"^\d{10}(-\d{3})?$"  # 10 so, hoac 10 so + "-" + 3 so (chi nhanh)


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    ten_ho: str = Field(min_length=2, max_length=255)
    nhom_nganh: NhomNganh = "hang_hoa"


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class HouseholdIn(BaseModel):
    ten_ho: str = Field(min_length=2, max_length=255)
    mst: str | None = Field(default=None, pattern=r"^\d{10}(-\d{3})?$")
    nhom_nganh: NhomNganh
    dia_ban: str | None = None
    ky_ke_khai: Literal["quy", "thang"] = "quy"
    phuong_phap_tncn: Literal["ty_le", "thu_nhap"] | None = None


class HouseholdOut(BaseModel):
    ten_ho: str
    mst_masked: str | None
    nhom_nganh: str
    dia_ban: str | None
    ky_ke_khai: str
    phuong_phap_tncn: str | None
    nam_chon_phuong_phap: int | None


class RevenueIn(BaseModel):
    ngay: date
    so_tien: int = Field(gt=0, le=10**13)
    mo_ta: str = Field("", max_length=255)
    nguon: Literal["nhap_tay", "ocr"] = "nhap_tay"
    receipt_id: uuid.UUID | None = None


class ExpenseIn(BaseModel):
    ngay: date
    so_tien: int = Field(gt=0, le=10**13)
    mo_ta: str = Field("", max_length=255)
    loai_chung_tu: LoaiChungTu = "hoa_don"
    hinh_thuc_thanh_toan: HinhThucThanhToan | None = None
    so_hoa_don: str | None = Field(None, max_length=50)
    nguoi_ban: str | None = Field(None, max_length=255)
    mst_nguoi_ban: str | None = Field(None, pattern=MST_PATTERN)
    nguon: Literal["nhap_tay", "ocr"] = "nhap_tay"
    receipt_id: uuid.UUID | None = None


class EntryPatch(BaseModel):
    """Sua mot dong da luu: chi gui truong can doi. receipt_id = null -> go file khoi dong."""
    ngay: date | None = None
    so_tien: int | None = Field(None, gt=0, le=10**13)
    mo_ta: str | None = Field(None, max_length=255)
    receipt_id: uuid.UUID | None = None
    loai_chung_tu: LoaiChungTu | None = None
    hinh_thuc_thanh_toan: HinhThucThanhToan | None = None
    so_hoa_don: str | None = Field(None, max_length=50)
    nguoi_ban: str | None = Field(None, max_length=255)
    mst_nguoi_ban: str | None = Field(None, pattern=MST_PATTERN)


class RunIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    replace_last: bool = False  # True: thay cau hoi cuoi (chu ho sua lai sau khi Dung / loi)


class ResumeIn(BaseModel):
    decision: Literal["approve", "reject"]


class ThreadOut(BaseModel):
    id: str
    title: str

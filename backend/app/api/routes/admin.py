"""Quan tri: quan ly ho kinh doanh (danh sach, xem chi tiet, tao, sua, khoa/mo, xoa). Chi role admin."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import db_session, require_admin
from app.api.schemas import NhomNganh
from app.container import Container, get_container
from app.core.errors import AppError, NotFound
from app.db.models import Household, RevenueEntry, TaxForm, User
from app.repositories.repos import HouseholdRepository, TaxFormRepository, UserRepository
from app.services.auth import AuthService
from app.services.ledger import LedgerService
from app.services.receipts import ReceiptService

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])



class HouseholdProfile(BaseModel):
    """Cac truong thong tin ho dung chung cho tao va sua (tat ca tuy chon khi sua)."""
    ten_ho: str | None = Field(default=None, min_length=2, max_length=255)
    chu_ho: str | None = Field(default=None, max_length=255)
    mst: str | None = Field(default=None, pattern=r"^\d{10}(-\d{3})?$", description="10 số, chi nhánh thêm -xxx")
    so_dkkd: str | None = Field(default=None, max_length=50)
    so_dien_thoai: str | None = Field(default=None, pattern=r"^(\+84|0)\d{9,10}$")
    dia_chi: str | None = Field(default=None, max_length=500)
    dia_ban: str | None = Field(default=None, max_length=255)
    ngay_bat_dau: date | None = None
    nhom_nganh: NhomNganh | None = None
    ky_ke_khai: str | None = Field(default=None, pattern="^(quy|thang)$")
    phuong_phap_tncn: str | None = Field(default=None, pattern="^(ty_le|thu_nhap)$")


class HouseholdCreate(HouseholdProfile):
    email: EmailStr
    password: str = Field(min_length=8)
    ten_ho: str = Field(min_length=2, max_length=255)
    nhom_nganh: NhomNganh = "hang_hoa"


class HouseholdPatch(HouseholdProfile):
    is_active: bool | None = None


PROFILE_FIELDS = ("ten_ho", "chu_ho", "mst", "so_dkkd", "so_dien_thoai", "dia_chi", "dia_ban", "ngay_bat_dau",
                  "nhom_nganh", "ky_ke_khai", "phuong_phap_tncn")


def _profile(h: Household, u: User) -> dict:
    return {"id": str(h.id), "email": u.email, "is_active": u.is_active, "created_at": u.created_at,
            "nam_chon_phuong_phap": h.nam_chon_phuong_phap, **{f: getattr(h, f) for f in PROFILE_FIELDS}}


def _apply(h: Household, data: dict) -> None:
    for f in PROFILE_FIELDS:
        if f in data:
            setattr(h, f, data[f])
    if data.get("phuong_phap_tncn") and not h.nam_chon_phuong_phap:
        h.nam_chon_phuong_phap = date.today().year


@router.get("/households")
async def list_households(s: AsyncSession = Depends(db_session)):
    """Moi ho kem chu ho, doanh thu luy ke nam nay, so to khai."""
    year = date.today().year
    revenue = (select(RevenueEntry.household_id, func.coalesce(func.sum(RevenueEntry.so_tien), 0).label("dt"))
               .where(extract("year", RevenueEntry.ngay) == year).group_by(RevenueEntry.household_id).subquery())
    forms = select(TaxForm.household_id, func.count().label("n")).group_by(TaxForm.household_id).subquery()
    q = (select(Household, User, revenue.c.dt, forms.c.n)
         .join(User, User.id == Household.user_id)
         .outerjoin(revenue, revenue.c.household_id == Household.id)
         .outerjoin(forms, forms.c.household_id == Household.id)
         .order_by(User.created_at.desc()))
    return [{"id": str(h.id), "ten_ho": h.ten_ho, "chu_ho": h.chu_ho, "email": u.email, "nhom_nganh": h.nhom_nganh,
             "is_active": u.is_active, "created_at": u.created_at, "doanh_thu_nam": int(dt or 0), "so_to_khai": int(n or 0)}
            for h, u, dt, n in (await s.execute(q)).all()]


@router.post("/households", status_code=201)
async def create_household(body: HouseholdCreate, s: AsyncSession = Depends(db_session)):
    await AuthService(s).register(body.email, body.password, body.ten_ho, body.nhom_nganh)
    user = await UserRepository(s).by_email(body.email)
    h = await HouseholdRepository(s).by_user(user.id)
    _apply(h, body.model_dump(exclude={"email", "password"}, exclude_none=True))
    return {"id": str(h.id)}


async def _get(s: AsyncSession, household_id: uuid.UUID) -> tuple[Household, User]:
    h = await s.get(Household, household_id)
    if not h:
        raise NotFound("Không tìm thấy hộ kinh doanh.")
    return h, await s.get(User, h.user_id)


async def _count(s: AsyncSession, model, *where) -> int:
    return int(await s.scalar(select(func.count()).select_from(model).where(*where)))


@router.get("/households/{household_id}")
async def household_detail(household_id: uuid.UUID, nam: int | None = None, s: AsyncSession = Depends(db_session),
                           c: Container = Depends(get_container)):
    """Chi tiet mot ho: ho so, so sach trong nam, to khai."""
    h, u = await _get(s, household_id)
    year = nam or date.today().year
    forms = await TaxFormRepository(s, h.id).list()
    return {
        "ho_so": _profile(h, u),
        "so_sach": await LedgerService(s, h.id, c.rules).summary(year),
        "to_khai": [{"id": str(f.id), "mau": f.mau, "nam": f.nam, "quy": f.quy, "phuong_phap": f.phuong_phap,
                     "doanh_thu": f.doanh_thu, "thue_gtgt": f.thue_gtgt, "thue_tncn": f.thue_tncn,
                     "created_at": f.created_at} for f in forms],
    }


@router.patch("/households/{household_id}")
async def update_household(household_id: uuid.UUID, body: HouseholdPatch, s: AsyncSession = Depends(db_session)):
    h, u = await _get(s, household_id)
    data = body.model_dump(exclude_unset=True)
    if "is_active" in data and data["is_active"] is not None:
        if u.role == "admin":
            raise AppError("Không khóa được tài khoản quản trị.")
        u.is_active = data.pop("is_active")
    _apply(h, data)
    return _profile(h, u)


@router.delete("/households/{household_id}", status_code=204)
async def delete_household(household_id: uuid.UUID, s: AsyncSession = Depends(db_session),
                           c: Container = Depends(get_container)):
    """Xoa tai khoan chu ho -> CASCADE xoa ho, so sach, to khai."""
    h, u = await _get(s, household_id)
    await s.delete(u)
    await s.flush()
    ReceiptService(s, h.id, c.settings).delete_household_files()  # DB da CASCADE; xoa ca file chung tu cua ho

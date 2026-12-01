"""Repository pattern: moi truy cap DB nam o day, service khong viet SQL truc tiep.

Moi truy van du lieu ho kinh doanh deu loc theo household_id (tach du lieu giua cac ho).
"""
import contextlib
import uuid
from datetime import date

from sqlalchemy import delete, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ExpenseEntry,
    Household,
    LegalDocument,
    RevenueEntry,
    TaxForm,
    User,
)
from app.domain.tax.deductible import DEFAULT_NGUONG_KHONG_TIEN_MAT, Deductibility, assess_expense, invoice_key


class UserRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def by_email(self, email: str) -> User | None:
        return await self.s.scalar(select(User).where(User.email == email.lower()))

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self.s.get(User, user_id)

    async def add(self, user: User) -> User:
        self.s.add(user)
        await self.s.flush()
        return user


class HouseholdRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def by_user(self, user_id: uuid.UUID) -> Household | None:
        return await self.s.scalar(select(Household).where(Household.user_id == user_id))

    async def get(self, household_id: uuid.UUID) -> Household | None:
        return await self.s.get(Household, household_id)

    async def add(self, h: Household) -> Household:
        self.s.add(h)
        await self.s.flush()
        return h


class LedgerRepository:
    """So doanh thu va so chi phi cua mot ho."""

    def __init__(self, s: AsyncSession, household_id: uuid.UUID, rules=None):
        """rules: RuleRegistry -> nguong 'thanh toan khong dung tien mat' theo bo quy tac hieu luc tai ngay chi."""
        self.s, self.hid, self.rules = s, household_id, rules

    def assess_many(self, rows) -> dict:
        """Danh gia nhieu dong: cac dong cung mot hoa don duoc cong lai de so voi nguong (thanh toan tung lan)."""
        totals: dict[str, int] = {}
        for r in rows:
            k = invoice_key(r.so_hoa_don, r.mst_nguoi_ban, r.nguoi_ban)
            if k:
                totals[k] = totals.get(k, 0) + r.so_tien
        return {r.id: self.assess(r, totals.get(invoice_key(r.so_hoa_don, r.mst_nguoi_ban, r.nguoi_ban) or "")) for r in rows}

    def assess(self, e: ExpenseEntry, tong_hoa_don: int | None = None) -> Deductibility:
        """Danh gia LUC DOC theo bo quy tac hien hanh (doi nguong -> so lieu cap nhat, khong can sua du lieu)."""
        nguong = DEFAULT_NGUONG_KHONG_TIEN_MAT
        if self.rules is not None:
            with contextlib.suppress(LookupError):  # ngay ngoai moi bo quy tac -> nguong mac dinh
                nguong = self.rules.for_date(e.ngay).nguong_thanh_toan_khong_tien_mat
        return assess_expense(e.loai_chung_tu, e.so_tien, e.hinh_thuc_thanh_toan, nguong, tong_hoa_don)

    async def add_revenues(self, rows: list[RevenueEntry]) -> None:
        for r in rows:
            r.household_id = self.hid
        self.s.add_all(rows)

    async def add_expenses(self, rows: list[ExpenseEntry]) -> None:
        for r in rows:
            r.household_id = self.hid
        self.s.add_all(rows)

    async def monthly_revenue(self, nam: int) -> dict[int, int]:
        month = extract("month", RevenueEntry.ngay)
        q = (select(month, func.sum(RevenueEntry.so_tien))
             .where(RevenueEntry.household_id == self.hid, extract("year", RevenueEntry.ngay) == nam)
             .group_by(month))
        return {int(m): int(v) for m, v in (await self.s.execute(q)).all()}

    async def expense_totals(self, nam: int) -> tuple[int, int, int]:
        """(tong hop le, tong thieu chung tu, so khoan thieu chung tu)."""
        base = select(ExpenseEntry).where(ExpenseEntry.household_id == self.hid,
                                          extract("year", ExpenseEntry.ngay) == nam)
        rows = (await self.s.scalars(base)).all()
        verdict = {k: v.duoc_tru for k, v in self.assess_many(rows).items()}
        ok = sum(r.so_tien for r in rows if verdict[r.id])
        bad = [r for r in rows if not verdict[r.id]]
        return ok, sum(r.so_tien for r in bad), len(bad)

    async def entries(self, loai: str, start: date, end: date, only_missing: bool = False, keyword: str | None = None,
                      limit: int = 50, with_id: bool = False) -> dict:
        """Tra cuu tung khoan (doanh thu | chi phi). Tong va so khoan tinh tren TOAN BO ket qua loc, danh sach chi
        tra toi da `limit` dong (moi nhat truoc) -> so tong luon chinh xac du danh sach bi cat.
        only_missing (chi phi): chi cac khoan KHONG duoc tru (thieu chung tu / tra tien mat tu nguong)."""
        model = RevenueEntry if loai == "doanh_thu" else ExpenseEntry
        cond = [model.household_id == self.hid, model.ngay >= start, model.ngay <= end]
        if keyword:
            kw = keyword.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")  # ky tu dai dien
            cond.append(model.mo_ta.ilike(f"%{kw}%", escape="\\"))
        rows = (await self.s.scalars(select(model).where(*cond)
                                     .order_by(model.ngay.desc(), model.so_tien.desc()))).all()
        verdicts = self.assess_many(rows) if model is ExpenseEntry else {}
        if only_missing and model is ExpenseEntry:
            rows = [r for r in rows if not verdicts[r.id].duoc_tru]
        items = []
        for r in rows[:limit]:
            item = {"ngay": r.ngay.isoformat(), "so_tien": r.so_tien, "mo_ta": r.mo_ta}
            if model is ExpenseEntry:
                v = verdicts[r.id]
                item |= {"loai_chung_tu": r.loai_chung_tu, "hinh_thuc_thanh_toan": r.hinh_thuc_thanh_toan,
                         "hop_le": v.duoc_tru, "ly_do_khong_tru": v.ly_do}
                if with_id:
                    item |= {"so_hoa_don": r.so_hoa_don, "nguoi_ban": r.nguoi_ban, "mst_nguoi_ban": r.mst_nguoi_ban,
                             "canh_bao": v.canh_bao, "can_cu": v.can_cu}
            if with_id:  # man hinh Chung tu can id / file; noi khac khong can
                item |= {"id": str(r.id), "nguon": r.nguon,
                         "receipt_id": str(r.receipt_id) if r.receipt_id else None}
            items.append(item)
        return {"loai": loai, "tu_ngay": start.isoformat(), "den_ngay": end.isoformat(), "so_khoan": len(rows),
                "tong_tien": sum(r.so_tien for r in rows), "so_dong_tra_ve": len(items), "bi_cat_bot": len(rows) > len(items),
                "cac_khoan": items}

    async def get_entry(self, loai: str, entry_id: uuid.UUID):
        model = RevenueEntry if loai == "doanh_thu" else ExpenseEntry
        return await self.s.scalar(select(model).where(model.id == entry_id, model.household_id == self.hid))

    async def delete_entry(self, loai: str, entry_id: uuid.UUID) -> bool:
        """Xoa mot dong cua CHINH ho nay (dieu kien household_id chan xoa cheo ho). False neu khong co."""
        model = RevenueEntry if loai == "doanh_thu" else ExpenseEntry
        res = await self.s.execute(delete(model).where(model.id == entry_id, model.household_id == self.hid))
        return res.rowcount > 0

    async def revenue_between(self, start: date, end: date) -> int:
        q = select(func.coalesce(func.sum(RevenueEntry.so_tien), 0)).where(
            RevenueEntry.household_id == self.hid, RevenueEntry.ngay >= start, RevenueEntry.ngay <= end)
        return int(await self.s.scalar(q))


class TaxFormRepository:
    def __init__(self, s: AsyncSession, household_id: uuid.UUID):
        self.s, self.hid = s, household_id

    async def add(self, f: TaxForm) -> TaxForm:
        f.household_id = self.hid
        self.s.add(f)
        await self.s.flush()
        return f

    async def list(self) -> list[TaxForm]:
        q = select(TaxForm).where(TaxForm.household_id == self.hid).order_by(TaxForm.nam.desc(), TaxForm.quy.desc())
        return list((await self.s.scalars(q)).all())

    async def get(self, form_id: uuid.UUID) -> TaxForm | None:
        f = await self.s.get(TaxForm, form_id)
        return f if f and f.household_id == self.hid else None


class LegalDocumentRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def add(self, d: LegalDocument) -> LegalDocument:
        self.s.add(d)
        await self.s.flush()
        return d

    async def get(self, doc_id: uuid.UUID) -> LegalDocument | None:
        return await self.s.get(LegalDocument, doc_id)

    async def by_sha(self, sha256: str) -> LegalDocument | None:
        return await self.s.scalar(select(LegalDocument).where(LegalDocument.sha256 == sha256))

    async def list(self) -> list[LegalDocument]:
        return list((await self.s.scalars(select(LegalDocument).order_by(LegalDocument.created_at.desc()))).all())

    async def delete(self, d: LegalDocument) -> None:
        await self.s.delete(d)

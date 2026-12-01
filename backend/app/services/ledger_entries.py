"""Them / sua / xoa dong so (doanh thu, chi phi) cua MOT ho. Dung cho REST API (man Chung tu),
de hai loi vao cung mot luat: file chung tu phai cua chinh ho, khoan chi duoc danh gia "duoc tru" (ND 68/2026 Dieu 6),
file khong con dong nao dung thi xoa theo.
"""
import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import EntryPatch, ExpenseIn, RevenueIn
from app.core.errors import AppError, NotFound
from app.db.models import ExpenseEntry, RevenueEntry
from app.repositories.repos import LedgerRepository
from app.services.receipts import ReceiptService

Loai = Literal["doanh_thu", "chi_phi"]
PATCH_FIELDS = {"doanh_thu": ("ngay", "so_tien", "mo_ta", "receipt_id"),
                "chi_phi": ("ngay", "so_tien", "mo_ta", "receipt_id", "loai_chung_tu", "hinh_thuc_thanh_toan",
                            "so_hoa_don", "nguoi_ban", "mst_nguoi_ban")}
NOT_FOUND = "Không tìm thấy dòng này trong sổ của hộ."


class LedgerEntryService:
    def __init__(self, s: AsyncSession, household_id: uuid.UUID, settings, rules=None):
        self.s, self.hid = s, household_id
        self.repo = LedgerRepository(s, household_id, rules)
        self.store = ReceiptService(s, household_id, settings)

    async def add_revenues(self, rows: list[RevenueIn]) -> list[RevenueEntry]:
        for r in rows:
            await self.store.ensure_owned(r.receipt_id)  # khong cho gan file cua ho khac
        entries = [RevenueEntry(**r.model_dump()) for r in rows]
        await self.repo.add_revenues(entries)
        await self.s.flush()  # DB cap id -> tra ve cho client
        return entries

    async def add_expenses(self, rows: list[ExpenseIn]) -> list[ExpenseEntry]:
        entries = []
        for r in rows:
            await self.store.ensure_owned(r.receipt_id)
            e = ExpenseEntry(**r.model_dump())
            e.hop_le = self.repo.assess(e).duoc_tru
            entries.append(e)
        await self.repo.add_expenses(entries)
        await self.s.flush()
        return entries

    async def update(self, loai: Loai, entry_id: uuid.UUID, patch: EntryPatch) -> tuple[RevenueEntry | ExpenseEntry, list[str]]:
        e = await self.repo.get_entry(loai, entry_id)
        if e is None:
            raise NotFound(NOT_FOUND)
        data = {k: v for k, v in patch.model_dump(exclude_unset=True).items() if k in PATCH_FIELDS[loai]}
        for k in ("ngay", "so_tien", "loai_chung_tu"):  # truong bat buoc: khong cho xoa trang
            if k in data and data[k] is None:
                raise AppError("Ngày, số tiền và loại chứng từ không được để trống.")
        old_receipt = e.receipt_id
        if "receipt_id" in data:
            await self.store.ensure_owned(data["receipt_id"])
        for k, v in data.items():
            setattr(e, k, v)
        if loai == "chi_phi":
            e.hop_le = self.repo.assess(e).duoc_tru
        await self.s.flush()
        if old_receipt and old_receipt != e.receipt_id:  # go / thay file: file cu khong con dong nao dung thi xoa
            await self.store.delete_if_unused(old_receipt)
        return e, sorted(data)

    async def delete(self, loai: Loai, entry_id: uuid.UUID) -> RevenueEntry | ExpenseEntry:
        e = await self.repo.get_entry(loai, entry_id)
        if e is None or not await self.repo.delete_entry(loai, entry_id):
            raise NotFound(NOT_FOUND)
        await self.store.delete_if_unused(e.receipt_id)  # file chi cua dong nay -> xoa theo
        return e

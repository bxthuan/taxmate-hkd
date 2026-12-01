"""Kho file chung tu (anh hoa don / so ban hang / PDF hoa don dien tu), CACH LY THEO HO.

Cac lop chan doc cheo giua cac ho:
1. Moi truy van DB deu loc `household_id == ho dang dang nhap` -> id cua ho khac tra ve 404 (khong lo la co ton tai).
2. File nam o <receipts_dir>/<household_id>/<receipt_id><ext>: duong dan SUY RA tu id (UUID ngau nhien) cua ban ghi
   da qua buoc 1, khong bao gio ghep tu ten file / tham so nguoi dung gui -> khong co path traversal.
3. Truoc khi doc / xoa: resolve duong dan va kiem tra nam trong thu muc cua dung ho (phong thu them).
4. Kieu file xac dinh bang magic bytes (khong tin Content-Type / duoi file); phuc vu kem nosniff + no-store.
"""
import hashlib
import os
import shutil
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, NotFound
from app.db.models import ExpenseEntry, Receipt, RevenueEntry

EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}
OCR_MIME = {"image/jpeg", "image/png", "image/webp", "application/pdf"}  # doc tu dong: anh, PDF (co chu hoac ban scan)


def sniff_mime(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    return None


def _clean_name(name: str | None) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))  # chi giu ten, bo moi thu muc
    return "".join(ch for ch in base if ch.isprintable())[:255]


class ReceiptService:
    def __init__(self, session: AsyncSession, household_id: uuid.UUID, settings: Settings):
        self.s, self.hid, self.cfg = session, household_id, settings
        self.root = Path(settings.receipts_dir).resolve()

    # --- duong dan ---------------------------------------------------------------------------------------------
    def _dir(self) -> Path:
        return self.root / str(self.hid)

    def path(self, r: Receipt) -> Path:
        if r.household_id != self.hid:  # khong bao gio xay ra neu di qua get(); chan them cho chac
            raise NotFound("Không tìm thấy chứng từ.")
        p = (self._dir() / f"{r.id}{EXT[r.mime]}").resolve()
        if p.parent != self._dir().resolve():
            raise NotFound("Không tìm thấy chứng từ.")
        return p

    # --- ghi -----------------------------------------------------------------------------------------------------
    async def save(self, data: bytes, ten_goc: str | None) -> Receipt:
        if not data:
            raise AppError("File rỗng.")
        if len(data) > self.cfg.receipts_max_mb * 1024 * 1024:
            raise AppError(f"File lớn hơn {self.cfg.receipts_max_mb} MB.")
        mime = sniff_mime(data)
        if mime is None:
            raise AppError("Chỉ nhận ảnh JPG, PNG, WEBP hoặc file PDF.")
        used = await self.s.scalar(select(func.coalesce(func.sum(Receipt.size), 0)).where(Receipt.household_id == self.hid))
        if used + len(data) > self.cfg.receipts_quota_mb * 1024 * 1024:
            raise AppError(f"Kho chứng từ của hộ đã đầy ({self.cfg.receipts_quota_mb} MB). Hãy xóa bớt file không dùng.")
        r = Receipt(id=uuid.uuid4(), household_id=self.hid, mime=mime, size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(), ten_goc=_clean_name(ten_goc))
        target = self.path(r)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)  # ghi nguyen khoi: khong de file do dang
        self.s.add(r)
        try:
            await self.s.flush()
        except Exception:
            target.unlink(missing_ok=True)  # DB loi -> khong de file mo coi
            raise
        return r

    async def in_use(self, receipt_id: uuid.UUID) -> int:
        n = 0
        for model in (RevenueEntry, ExpenseEntry):
            n += await self.s.scalar(select(func.count()).where(model.household_id == self.hid,
                                                                model.receipt_id == receipt_id)) or 0
        return n

    async def delete_if_unused(self, receipt_id: uuid.UUID | None) -> bool:
        """Chung tu di theo dong so: khi khong con dong nao dung file (go / thay file, xoa dong, huy sau khi doc
        anh) thi xoa luon file va ban ghi -> khong co file mo coi."""
        if receipt_id is None:
            return False
        r = await self.s.scalar(select(Receipt).where(Receipt.id == receipt_id, Receipt.household_id == self.hid))
        if r is None or await self.in_use(receipt_id):
            return False
        p = self.path(r)
        await self.s.delete(r)
        await self.s.flush()
        p.unlink(missing_ok=True)
        return True

    def delete_household_files(self) -> None:
        """Goi khi xoa ho (DB da CASCADE ban ghi): xoa ca thu muc file cua ho."""
        d = self._dir().resolve()
        if d.parent == self.root and d.exists():
            shutil.rmtree(d)

    # --- doc -----------------------------------------------------------------------------------------------------
    async def get(self, receipt_id: uuid.UUID) -> Receipt:
        r = await self.s.scalar(select(Receipt).where(Receipt.id == receipt_id, Receipt.household_id == self.hid))
        if r is None:
            raise NotFound("Không tìm thấy chứng từ.")  # cua ho khac cung tra 404: khong lo la id co ton tai
        return r

    async def ensure_owned(self, receipt_id: uuid.UUID | None) -> None:
        """Dung truoc khi gan file vao dong so: khong cho gan file cua ho khac."""
        if receipt_id is not None:
            await self.get(receipt_id)

"""LedgerEntryService : dong vua them phai co id."""
import uuid
from datetime import date
from types import SimpleNamespace

from app.api.schemas import ExpenseIn, RevenueIn
from app.services.ledger_entries import LedgerEntryService


class FakeSession:
    """Chi mo phong: add_all giu doi tuong, flush gan id nhu DB."""
    def __init__(self):
        self.pending, self.flushed = [], 0

    def add_all(self, rows):
        self.pending += rows

    async def flush(self):
        self.flushed += 1
        for r in self.pending:
            r.id = r.id or uuid.uuid4()


async def test_added_rows_have_id_before_returning():
    s = FakeSession()
    settings = SimpleNamespace(receipts_dir="unused", receipts_max_mb=10, receipts_quota_mb=500)
    svc = LedgerEntryService(s, uuid.uuid4(), settings=settings)
    [rev] = await svc.add_revenues([RevenueIn(ngay=date(2026, 11, 11), so_tien=500000, mo_ta="bia")])
    [exp] = await svc.add_expenses([ExpenseIn(ngay=date(2026, 11, 11), so_tien=6000000, hinh_thuc_thanh_toan="tien_mat")])
    assert rev.id is not None and exp.id is not None and s.flushed == 2
    assert exp.hop_le is False  # tu 5 trieu tra tien mat: khong duoc tru

"""Khoi tao du lieu: (1) nap kho van ban (toan van OCR) vao Qdrant, (2) tao tai khoan demo.

Chay: docker compose exec api python -m scripts.bootstrap [--reset]
  --reset : xoa index cu cua cac van ban trong sources.yaml truoc khi nap (van ban upload khong bi xoa).
Idempotent: chay lai khong tao trung (id chunk on dinh, demo user chi tao mot lan).
"""
import argparse
import asyncio
from datetime import date

from app.container import build_container
from app.db.models import ExpenseEntry, RevenueEntry
from app.db.session import unit_of_work
from app.repositories.repos import HouseholdRepository, LedgerRepository, UserRepository
from app.services.auth import AuthService
from app.services.legal_docs import load_all_chunks, load_manifest

DEMO_EMAIL, DEMO_PASSWORD = "minhanh@example.com", "Demo@12345"
ADMIN_EMAIL, ADMIN_PASSWORD = "admin@example.com", "Admin@12345"
# Doanh thu thang 1-9/2026 (trieu dong) cua ho "Tap hoa Minh Anh"
MONTHLY_REVENUE = [165, 158, 175, 170, 168, 174, 180, 182, 176]


async def ingest(c, reset: bool) -> None:
    chunks, missing = load_all_chunks()
    if missing:
        raise SystemExit(f"Thiếu toàn văn cho {missing}. Chạy trước: python -m scripts.fetch_legal")
    if reset:  # chi xoa van ban he thong (sources.yaml); van ban upload duoc giu nguyen
        for src in load_manifest():
            await c.retriever.delete_doc(src["id"])
        print("Đã xóa index cũ của các văn bản hệ thống.")
    n = await c.retriever.upsert(chunks)
    print(f"Đã nạp {n} đoạn văn bản vào Qdrant (collection '{c.settings.qdrant_collection}').")


def demo_ledger() -> tuple[list[RevenueEntry], list[ExpenseEntry]]:
    """So sach mau 9 thang cua ho demo (kich ban demo dua vao cac so nay)."""
    revenues, expenses = [], []
    for month, total in enumerate(MONTHLY_REVENUE, start=1):
        vnd = total * 1_000_000
        for day, share in ((5, 0.3), (15, 0.35), (25, 0.35)):
            revenues.append(RevenueEntry(ngay=date(2026, month, day), so_tien=round(vnd * share), mo_ta="Bán hàng"))
        expenses += [
            ExpenseEntry(ngay=date(2026, month, 3), so_tien=round(vnd * 0.78), mo_ta="Nhập hàng nhà phân phối",
                         hinh_thuc_thanh_toan="chuyen_khoan"),
            ExpenseEntry(ngay=date(2026, month, 5), so_tien=15_000_000, mo_ta="Thuê mặt bằng",
                         loai_chung_tu="hop_dong", hinh_thuc_thanh_toan="chuyen_khoan"),
            ExpenseEntry(ngay=date(2026, month, 10), so_tien=3_200_000, mo_ta="Tiền điện",
                         hinh_thuc_thanh_toan="chuyen_khoan"),
        ]
        if month % 3 == 0:
            expenses.append(ExpenseEntry(ngay=date(2026, month, 14), so_tien=2_300_000,
                                         mo_ta="Mua hàng chợ đầu mối", loai_chung_tu="khong_co", hop_le=False,
                                         hinh_thuc_thanh_toan="tien_mat"))
    return revenues, expenses


async def seed_demo(c) -> None:
    async with unit_of_work(c.sessions) as s:
        if await UserRepository(s).by_email(DEMO_EMAIL):
            print("Tài khoản demo đã có, bỏ qua.")
            return
        await AuthService(s).register(DEMO_EMAIL, DEMO_PASSWORD, "Tạp hóa Minh Anh", "hang_hoa")
        user = await UserRepository(s).by_email(DEMO_EMAIL)
        h = await HouseholdRepository(s).by_user(user.id)
        h.mst, h.dia_ban = "0312344821", "TP. Hồ Chí Minh"
        ledger = LedgerRepository(s, h.id)
        revenues, expenses = demo_ledger()
        await ledger.add_revenues(revenues)
        await ledger.add_expenses(expenses)
        print(f"Đã tạo tài khoản demo {DEMO_EMAIL} / {DEMO_PASSWORD} với sổ sách 9 tháng.")


async def main(reset: bool) -> None:
    c = await build_container()
    try:
        await ingest(c, reset)
        await seed_demo(c)
        async with unit_of_work(c.sessions) as s:
            await AuthService(s).create_admin(ADMIN_EMAIL, ADMIN_PASSWORD)
        print(f"Tài khoản quản trị: {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    finally:
        await c.aclose()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--reset", action="store_true")
    asyncio.run(main(p.parse_args().reset))

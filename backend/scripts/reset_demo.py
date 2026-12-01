"""Dua ho demo ve trang thai sach truoc khi demo (chua chon phuong phap, chua co to khai).

Chay: docker compose exec api python -m scripts.reset_demo [--clear-ledger | --ledger]
  Xoa: to khai, phuong phap TNCN da chon cua ho demo.
  --clear-ledger: lam TRONG so (doanh thu, chi phi) va kho file chung tu cua ho demo (de thu upload tu dau).
  --ledger:       xoa so + file chung tu roi nap lai SO MAU GOC (kich ban demo dua vao cac so nay).
  Hai tuy chon so CHI lam viec voi so + file chung tu (khong reset to khai, phuong phap).
Mac dinh khong dong vao so sach. Khong dong vao van ban phap luat, tai khoan.
"""
import argparse
import asyncio

from sqlalchemy import delete

from app.container import build_container
from app.db.models import ExpenseEntry, Receipt, RevenueEntry, TaxForm
from app.db.session import unit_of_work
from app.repositories.repos import HouseholdRepository, LedgerRepository, UserRepository
from app.services.receipts import ReceiptService
from scripts.bootstrap import DEMO_EMAIL, demo_ledger


async def main(ledger: str | None) -> None:
    c = await build_container()
    try:
        async with unit_of_work(c.sessions) as s:
            user = await UserRepository(s).by_email(DEMO_EMAIL)
            if user is None:
                raise SystemExit("Chưa có hộ demo: chạy python -m scripts.bootstrap trước.")
            h = await HouseholdRepository(s).by_user(user.id)
            if ledger:  # chi dong vao so + file chung tu; khong reset to khai / phuong phap
                n_dt = (await s.execute(delete(RevenueEntry).where(RevenueEntry.household_id == h.id))).rowcount
                n_cp = (await s.execute(delete(ExpenseEntry).where(ExpenseEntry.household_id == h.id))).rowcount
                n_file = (await s.execute(delete(Receipt).where(Receipt.household_id == h.id))).rowcount
                ReceiptService(s, h.id, c.settings).delete_household_files()
                msg = f"Đã xóa sổ hộ demo: {n_dt} doanh thu, {n_cp} chi phí, {n_file} file chứng từ"
                if ledger == "demo":
                    revenues, expenses = demo_ledger()
                    repo = LedgerRepository(s, h.id)
                    await repo.add_revenues(revenues)
                    await repo.add_expenses(expenses)
                    msg += f"; nạp lại sổ mẫu: {len(revenues)} doanh thu, {len(expenses)} chi phí"
                print(msg + ".")
                return
            forms = (await s.execute(delete(TaxForm).where(TaxForm.household_id == h.id))).rowcount
            h.phuong_phap_tncn, h.nam_chon_phuong_phap = None, None
        print(f"Đã reset hộ demo: {forms} tờ khai; phương pháp TNCN về 'chưa chọn'.")
    finally:
        await c.aclose()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--clear-ledger", action="store_true", help="làm trống sổ sách và file chứng từ của hộ demo")
    g.add_argument("--ledger", action="store_true", help="nạp lại sổ mẫu gốc (xóa sổ hiện tại)")
    a = p.parse_args()
    asyncio.run(main("empty" if a.clear_ledger else "demo" if a.ledger else None))

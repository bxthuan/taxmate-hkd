"""Nghiep vu so sach + tinh thue cho mot ho: ket hop LedgerRepository va TaxCalculator."""
import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFound
from app.db.models import TaxForm
from app.domain.tax.calculator import TaxCalculator
from app.domain.tax.deadlines import MAU_KHAI_QUY, filing_calendar, quarterly_code, quarterly_deadline
from app.domain.tax.rules import RuleRegistry
from app.repositories.repos import HouseholdRepository, LedgerRepository, TaxFormRepository

QUARTER_MONTHS = {1: (1, 3), 2: (4, 6), 3: (7, 9), 4: (10, 12)}


def quarter_range(nam: int, quy: int) -> tuple[date, date]:
    if quy not in QUARTER_MONTHS:
        raise AppError("Quý phải từ 1 đến 4.")
    m1, m2 = QUARTER_MONTHS[quy]
    end = date(nam, m2, 31 if m2 in (3, 12) else 30)
    return date(nam, m1, 1), end


class LedgerService:
    def __init__(self, session: AsyncSession, household_id: uuid.UUID, registry: RuleRegistry,
                 today: date | None = None):
        self.s, self.hid, self.registry = session, household_id, registry
        self.today = today or date.today()
        self.ledger = LedgerRepository(session, household_id, registry)

    async def _household(self):
        h = await HouseholdRepository(self.s).get(self.hid)
        if not h:
            raise NotFound("Không tìm thấy hộ kinh doanh.")
        return h

    def _calculator(self) -> TaxCalculator:
        return TaxCalculator(self.registry.for_date(self.today))

    async def summary(self, nam: int) -> dict:
        monthly = await self.ledger.monthly_revenue(nam)
        chi_phi, thieu_ct, so_khoan_thieu = await self.ledger.expense_totals(nam)
        months = len(monthly)
        ytd = sum(monthly.values())
        # Uoc ca nam: trung binh cac thang da co du lieu x 12 (neu nam chua ket thuc)
        estimate = ytd if months >= 12 or nam < self.today.year else round(ytd / months * 12) if months else 0
        chi_phi_uoc = chi_phi if months >= 12 else round(chi_phi / months * 12) if months else 0
        return {"nam": nam, "doanh_thu_theo_thang": monthly, "so_thang_co_du_lieu": months,
                "doanh_thu_luy_ke": ytd, "doanh_thu_uoc_ca_nam": estimate,
                "chi_phi_hop_le_luy_ke": chi_phi, "chi_phi_hop_le_uoc_ca_nam": chi_phi_uoc,
                "chi_phi_thieu_chung_tu": thieu_ct, "so_khoan_thieu_chung_tu": so_khoan_thieu}

    async def compare_methods(self, nam: int) -> dict:
        h = await self._household()
        sm = await self.summary(nam)
        result = self._calculator().assess_year(
            sm["doanh_thu_uoc_ca_nam"], sm["chi_phi_hop_le_uoc_ca_nam"], h.nhom_nganh, sm["chi_phi_thieu_chung_tu"])
        return {"so_sach": sm, "danh_gia": result.to_dict(),
                "phuong_phap_da_chon": h.phuong_phap_tncn, "nam_chon": h.nam_chon_phuong_phap}

    async def quarter_tax(self, nam: int, quy: int) -> dict:
        h = await self._household()
        start, end = quarter_range(nam, quy)
        dt_quy = await self.ledger.revenue_between(start, end)
        luy_ke_dau = await self.ledger.revenue_between(date(nam, 1, 1), date.fromordinal(start.toordinal() - 1))
        sm = await self.summary(nam)
        calc = self._calculator()
        phuong_phap = h.phuong_phap_tncn or "ty_le"
        tinh_thue = calc.quarter_pit_taxable_revenue(luy_ke_dau, luy_ke_dau + dt_quy)
        if phuong_phap == "ty_le":
            tncn = calc.quarter_pit_revenue_method(luy_ke_dau, luy_ke_dau + dt_quy, h.nhom_nganh)
            ghi_chu = ("TNCN theo tỷ lệ: chỉ tính trên phần doanh thu lũy kế vượt ngưỡng phát sinh trong quý "
                       "(Luật TNCN Điều 7 khoản 3; NĐ 68/2026 Điều 8, Điều 10).")
        else:
            tncn = None
            ghi_chu = ("Phương pháp theo thu nhập: tạm nộp theo quý và quyết toán năm (NĐ 68/2026 Điều 10 khoản 2 "
                       "điểm b); ứng dụng chưa tính số tạm nộp, chỉ tính số quyết toán cả năm.")
        return {"nam": nam, "quy": quy, "doanh_thu_quy": dt_quy, "doanh_thu_luy_ke_dau_quy": luy_ke_dau,
                "doanh_thu_uoc_ca_nam": sm["doanh_thu_uoc_ca_nam"],
                "thue_gtgt": calc.vat(dt_quy, sm["doanh_thu_uoc_ca_nam"], h.nhom_nganh),
                "ty_le_gtgt": calc.rules.industry(h.nhom_nganh).gtgt, "ty_le_tncn": calc.rules.industry(h.nhom_nganh).tncn,
                "doanh_thu_tinh_thue_tncn": tinh_thue,  # phan doanh thu luy ke vuot nguong phat sinh trong quy
                "phuong_phap_tncn": phuong_phap, "thue_tncn_quy": tncn, "ghi_chu_tncn": ghi_chu,
                "han_nop": quarterly_deadline(nam, quy).isoformat(), "quy_tac": calc.rules.id}

    async def create_form(self, nam: int, quy: int, phuong_phap: str) -> dict:
        if phuong_phap not in ("ty_le", "thu_nhap"):
            raise AppError("Phương pháp phải là 'ty_le' hoặc 'thu_nhap'.")
        h = await self._household()
        h.phuong_phap_tncn, h.nam_chon_phuong_phap = phuong_phap, h.nam_chon_phuong_phap or nam
        q = await self.quarter_tax(nam, quy)  # tinh theo phuong phap vua chon
        form = await TaxFormRepository(self.s, self.hid).add(TaxForm(
            nam=nam, quy=quy, phuong_phap=phuong_phap, doanh_thu=q["doanh_thu_quy"],
            thue_gtgt=q["thue_gtgt"], thue_tncn=q["thue_tncn_quy"] if phuong_phap == "ty_le" else None,
            trang_thai="da_duyet", chi_tiet=self._form_snapshot(h, q)))
        return {"form_id": str(form.id), "mau": form.mau, "nam": nam, "quy": quy, "phuong_phap": phuong_phap,
                "doanh_thu": form.doanh_thu, "thue_gtgt": form.thue_gtgt, "trang_thai": form.trang_thai,
                "han_nop": q["han_nop"]}

    @staticmethod
    def _form_snapshot(h, q: dict) -> dict:
        """Anh chup luc lap to khai: so sach / ho so doi ve sau thi ban xem truoc / PDF van dung so da duyet."""
        return {"nhom_nganh": h.nhom_nganh, "ty_le_gtgt": q["ty_le_gtgt"], "ty_le_tncn": q["ty_le_tncn"],
                "doanh_thu_luy_ke_dau_quy": q["doanh_thu_luy_ke_dau_quy"],
                "doanh_thu_tinh_thue_tncn": q["doanh_thu_tinh_thue_tncn"],
                "doanh_thu_uoc_ca_nam": q["doanh_thu_uoc_ca_nam"], "han_nop": q["han_nop"], "quy_tac": q["quy_tac"],
                "ho": {"ten_ho": h.ten_ho, "mst": h.mst, "chu_ho": h.chu_ho, "dia_chi": h.dia_chi,
                       "so_dien_thoai": h.so_dien_thoai}}

    async def deadlines(self, nam: int) -> dict:
        """Han nop ho so cua nam `nam` (NĐ 68/2026 Dieu 8), danh dau da lap to khai / qua han / sap toi."""
        h = await self._household()
        sm = await self.summary(nam)
        calc = self._calculator()
        allowed = calc.allowed_methods(sm["doanh_thu_uoc_ca_nam"])
        quyet_toan = allowed == ["thu_nhap"] or (bool(allowed) and h.phuong_phap_tncn == "thu_nhap")
        forms = await TaxFormRepository(self.s, self.hid).list()
        da_lap = {quarterly_code(f.nam, f.quy) for f in forms if f.mau == MAU_KHAI_QUY and f.nam == nam}
        items = filing_calendar(nam, self.today, bool(allowed), quyet_toan, da_lap)
        return {"nam": nam, "hom_nay": self.today.isoformat(),
                "doanh_thu_uoc_ca_nam": sm["doanh_thu_uoc_ca_nam"], "nguong_mien_thue": calc.rules.nguong_mien_thue,
                "phuong_phap_tncn": h.phuong_phap_tncn, "han_nop": [i.to_dict() for i in items],
                "ghi_chu": [
                    "'da_lap_to_khai' nghĩa là đã lập tờ khai nháp trong TaxMate; chủ hộ tự nộp trên cổng thuế điện tử, "
                    "ứng dụng không biết hồ sơ đã nộp cho cơ quan thuế hay chưa.",
                    "Ứng dụng chưa ghi nhận thông báo doanh thu và quyết toán năm, nên các mục này chỉ xét theo ngày.",
                    "Chưa tính việc lùi hạn khi ngày hạn trùng ngày nghỉ, lễ.",
                    "Quyết toán TNCN năm chỉ áp dụng khi tính theo thu nhập (tự chọn hoặc bắt buộc khi doanh thu trên 3 tỷ).",
                ],
                "can_cu": "NĐ 68/2026 Điều 8 khoản 1 điểm a, khoản 3 điểm a và c", "quy_tac": calc.rules.id}

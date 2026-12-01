"""TaxCalculator (Facade): diem vao duy nhat cho moi phep tinh thue.

So tien thue LUON do code nay tinh, khong bao gio do LLM tu tinh.
"""
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from app.domain.tax.methods import METHODS, money, vn_number
from app.domain.tax.rules import TaxRuleSet


@dataclass
class MethodResult:
    phuong_phap: str
    ten: str
    cong_thuc: str
    thue_tncn: int


@dataclass
class AnnualAssessment:
    doanh_thu_nam: int
    chi_phi_nam: int
    nhom_nganh: str
    phai_nop_thue: bool
    thue_gtgt: int
    phuong_phap_duoc_phep: list[str]
    ket_qua: list[MethodResult]
    de_xuat: str | None
    chenh_lech: int | None
    luu_y: list[str] = field(default_factory=list)
    can_cu: dict = field(default_factory=dict)
    quy_tac: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class TaxCalculator:
    def __init__(self, rules: TaxRuleSet):
        self.rules = rules

    def allowed_methods(self, doanh_thu: int) -> list[str]:
        if doanh_thu <= self.rules.nguong_mien_thue:
            return []
        if doanh_thu <= self.rules.nguong_bat_buoc_thu_nhap:
            return ["ty_le", "thu_nhap"]
        return ["thu_nhap"]

    def vat(self, doanh_thu_ky: int, doanh_thu_nam: int, nhom: str) -> int:
        """GTGT = ty le x doanh thu cua ky, chi khi doanh thu nam vuot nguong."""
        if doanh_thu_nam <= self.rules.nguong_mien_thue:
            return 0
        return money(Decimal(doanh_thu_ky) * Decimal(str(self.rules.industry(nhom).gtgt)))

    def quarter_pit_revenue_method(self, luy_ke_dau_ky: int, luy_ke_cuoi_ky: int, nhom: str) -> int:
        """TNCN quy theo phuong phap ty le: chi tinh tren phan doanh thu luy ke VUOT nguong phat sinh trong quy.

        Can cu: Luat TNCN Dieu 7 khoan 3 diem a (doanh thu tinh thue = phan vuot nguong); NĐ 68 Dieu 8 khoan 1
        diem a (khai thue tu quy phat sinh doanh thu tren nguong) va Dieu 10 khoan 2 diem a (khai theo quy).
        """
        vuot = self.quarter_pit_taxable_revenue(luy_ke_dau_ky, luy_ke_cuoi_ky)
        return money(Decimal(vuot) * Decimal(str(self.rules.industry(nhom).tncn)))

    def quarter_pit_taxable_revenue(self, luy_ke_dau_ky: int, luy_ke_cuoi_ky: int) -> int:
        """Doanh thu tinh thue TNCN cua ky = phan doanh thu luy ke VUOT nguong phat sinh trong ky.
        Phan con lai cua doanh thu ky la "doanh thu duoc tru" (thuoc muc tru nguong) tren to khai 01/CNKD."""
        nguong = self.rules.nguong_mien_thue
        return max(luy_ke_cuoi_ky - nguong, 0) - max(luy_ke_dau_ky - nguong, 0)

    def assess_year(self, doanh_thu: int, chi_phi: int, nhom: str, chi_phi_thieu_chung_tu: int = 0) -> AnnualAssessment:
        allowed = self.allowed_methods(doanh_thu)
        results = [
            MethodResult(code, METHODS[code].label, METHODS[code].formula(doanh_thu, chi_phi, self.rules, nhom),
                         METHODS[code].compute(doanh_thu, chi_phi, self.rules, nhom))
            for code in allowed
        ]
        best = min(results, key=lambda r: r.thue_tncn) if results else None
        gap = (max(r.thue_tncn for r in results) - best.thue_tncn) if len(results) > 1 else None

        notes: list[str] = []
        if not allowed:
            notes.append("Doanh thu năm không vượt ngưỡng: không phải nộp GTGT, TNCN nhưng vẫn phải thông báo "
                         "doanh thu với cơ quan thuế chậm nhất 31/01 năm sau.")
        if len(allowed) == 2:
            notes.append("Nếu chọn phương pháp theo thu nhập thì phải giữ ổn định 2 năm liên tục.")
        if allowed == ["thu_nhap"]:
            notes.append("Doanh thu trên 3 tỷ: bắt buộc tính theo thu nhập.")
        if "thu_nhap" in allowed:
            notes.append("Chi phí chỉ được trừ khi có đủ hóa đơn, chứng từ; khoản thanh toán từ 5 triệu đồng phải "
                         "trả không dùng tiền mặt (NĐ 68/2026 Điều 6).")
        if chi_phi_thieu_chung_tu and "thu_nhap" in allowed:
            notes.append(f"Có {vn_number(chi_phi_thieu_chung_tu)} đ chi phí thiếu chứng từ hợp lệ, đã không trừ.")

        return AnnualAssessment(
            doanh_thu_nam=doanh_thu, chi_phi_nam=chi_phi, nhom_nganh=nhom,
            phai_nop_thue=bool(allowed), thue_gtgt=self.vat(doanh_thu, doanh_thu, nhom),
            phuong_phap_duoc_phep=allowed, ket_qua=results,
            de_xuat=best.phuong_phap if best else None, chenh_lech=gap,
            luu_y=notes, can_cu=self.rules.can_cu, quy_tac=self.rules.id,
        )

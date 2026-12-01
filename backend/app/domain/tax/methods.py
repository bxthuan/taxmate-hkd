"""Strategy pattern: moi phuong phap tinh thue TNCN la mot class.

Them phuong phap moi = them class moi, khong sua TaxCalculator (Open/Closed).
"""
from abc import ABC, abstractmethod
from decimal import ROUND_HALF_UP, Decimal

from app.domain.tax.rules import TaxRuleSet


def money(value: Decimal | float | int) -> int:
    """Lam tron den dong (VND)."""
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def vn_number(n: int) -> str:
    """1234567 -> '1.234.567' (dinh dang so kieu Viet Nam)."""
    return f"{n:,}".replace(",", ".")


class PitMethod(ABC):
    code: str
    label: str

    @abstractmethod
    def formula(self, doanh_thu: int, chi_phi: int, rules: TaxRuleSet, nhom: str) -> str: ...

    @abstractmethod
    def compute(self, doanh_thu: int, chi_phi: int, rules: TaxRuleSet, nhom: str) -> int: ...


class RevenueRateMethod(PitMethod):
    """(a) TNCN = (doanh thu - nguong mien thue) x ty le theo nganh."""
    code, label = "ty_le", "Tỷ lệ trên doanh thu"

    def compute(self, doanh_thu, chi_phi, rules, nhom):
        taxable = max(doanh_thu - rules.nguong_mien_thue, 0)
        return money(Decimal(taxable) * Decimal(str(rules.industry(nhom).tncn)))

    def formula(self, doanh_thu, chi_phi, rules, nhom):
        rate = rules.industry(nhom).tncn * 100
        return f"({vn_number(doanh_thu)} − {vn_number(rules.nguong_mien_thue)}) × {rate:g}%"


class IncomeMethod(PitMethod):
    """(b) TNCN = (doanh thu - chi phi) x thue suat theo bac doanh thu."""
    code, label = "thu_nhap", "Theo thu nhập (doanh thu − chi phí)"

    def compute(self, doanh_thu, chi_phi, rules, nhom):
        income = max(doanh_thu - chi_phi, 0)
        return money(Decimal(income) * Decimal(str(rules.income_tax_rate(doanh_thu))))

    def formula(self, doanh_thu, chi_phi, rules, nhom):
        rate = rules.income_tax_rate(doanh_thu) * 100
        return f"({vn_number(doanh_thu)} − {vn_number(chi_phi)}) × {rate:g}%"


METHODS: dict[str, PitMethod] = {m.code: m for m in (RevenueRateMethod(), IncomeMethod())}

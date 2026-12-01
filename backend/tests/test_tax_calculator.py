"""Unit test domain thue: moi quy tac co ca thuong va ca bien (1 ty, 3 ty, 50 ty)."""
from datetime import date

import pytest

from app.domain.tax.calculator import TaxCalculator
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry

REG = RuleRegistry.from_yaml(DEFAULT_RULES_PATH)
RULES = REG.for_date(date(2026, 11, 21))
CALC = TaxCalculator(RULES)


def test_threshold_is_1_ty_for_whole_2026_because_nd141_is_retroactive():
    # NĐ 141/2026 Dieu 3: hieu luc tu 01/01/2026 -> ca ky tinh thue 2026 dung nguong 01 ty
    assert REG.for_date(date(2026, 1, 1)).nguong_mien_thue == 1_000_000_000
    assert REG.for_date(date(2026, 3, 1)).nguong_mien_thue == 1_000_000_000
    with pytest.raises(LookupError):
        REG.for_date(date(2025, 12, 31))


@pytest.mark.parametrize("dau, cuoi, expected", [
    (0, 498_000_000, 0),                              # Q1: chua vuot nguong
    (498_000_000, 1_010_000_000, 50_000),             # Q2: vuot 10 trieu -> 0,5% x 10 trieu
    (1_010_000_000, 1_548_000_000, 2_690_000),        # Q3: ca quy deu vuot -> 0,5% x 538 trieu
])
def test_quarter_pit_only_on_cumulative_excess(dau, cuoi, expected):
    assert CALC.quarter_pit_revenue_method(dau, cuoi, "hang_hoa") == expected


@pytest.mark.parametrize("dt, expected", [
    (1_000_000_000, []),                         # dung nguong: mien
    (1_000_000_001, ["ty_le", "thu_nhap"]),
    (3_000_000_000, ["ty_le", "thu_nhap"]),      # bien 3 ty van duoc chon
    (3_000_000_001, ["thu_nhap"]),
])
def test_allowed_methods_boundaries(dt, expected):
    assert CALC.allowed_methods(dt) == expected


def test_example_from_mockup_hang_hoa_2_1_ty():
    a = CALC.assess_year(2_100_000_000, 1_785_000_000, "hang_hoa")
    by = {r.phuong_phap: r.thue_tncn for r in a.ket_qua}
    assert by == {"ty_le": 5_500_000, "thu_nhap": 47_250_000}
    assert a.de_xuat == "ty_le" and a.chenh_lech == 41_750_000
    assert a.thue_gtgt == 21_000_000


def test_income_brackets():
    assert RULES.income_tax_rate(3_000_000_000) == 0.15
    assert RULES.income_tax_rate(50_000_000_000) == 0.17
    assert RULES.income_tax_rate(50_000_000_001) == 0.20


def test_loss_gives_zero_income_tax():
    a = CALC.assess_year(2_000_000_000, 2_500_000_000, "dich_vu")
    assert {r.phuong_phap: r.thue_tncn for r in a.ket_qua}["thu_nhap"] == 0
    assert a.de_xuat == "thu_nhap"


def test_below_threshold_no_tax_but_must_report():
    a = CALC.assess_year(900_000_000, 100_000_000, "hang_hoa")
    assert not a.phai_nop_thue and a.thue_gtgt == 0
    assert any("thông báo" in n for n in a.luu_y)


def test_unknown_industry_rejected():
    with pytest.raises(ValueError):
        CALC.assess_year(2_000_000_000, 0, "khong_ton_tai")

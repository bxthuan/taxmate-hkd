"""Unit test lich han nop (NĐ 68/2026 Dieu 8): ham thuan, truyen `today` vao nen khong phu thuoc dong ho."""
from datetime import date

import pytest

from app.domain.tax.deadlines import (
    MAU_KHAI_QUY,
    MAU_QUYET_TOAN,
    MAU_THONG_BAO,
    DeadlineStatus,
    filing_calendar,
    quarterly_code,
    quarterly_deadline,
)

TODAY = date(2026, 11, 22)


@pytest.mark.parametrize("nam, quy, expected", [
    (2026, 1, date(2026, 4, 30)),
    (2026, 2, date(2026, 7, 31)),
    (2026, 3, date(2026, 10, 31)),
    (2026, 4, date(2027, 1, 31)),   # Q4 -> thang 1 nam sau
])
def test_quarterly_deadline_is_last_day_of_first_month_of_next_quarter(nam, quy, expected):
    assert quarterly_deadline(nam, quy) == expected


@pytest.mark.parametrize("quy", [0, 5])
def test_quarterly_deadline_rejects_invalid_quarter(quy):
    with pytest.raises(ValueError):
        quarterly_deadline(2026, quy)


def test_under_threshold_only_revenue_notice_by_31_january():
    items = filing_calendar(2026, TODAY, phai_khai_thue=False, quyet_toan_tncn=False, da_lap=set())
    assert [(i.nghia_vu.mau, i.nghia_vu.han_nop) for i in items] == [(MAU_THONG_BAO, date(2027, 1, 31))]
    assert items[0].trang_thai is DeadlineStatus.SAP_TOI
    assert items[0].nghia_vu.can_cu == "NĐ 68/2026 Điều 8 khoản 1 điểm a"


def test_above_threshold_four_quarters_with_status_relative_to_today():
    da_lap = {quarterly_code(2026, 1), quarterly_code(2026, 2)}
    items = filing_calendar(2026, TODAY, phai_khai_thue=True, quyet_toan_tncn=False, da_lap=da_lap)
    assert [i.nghia_vu.mau for i in items] == [MAU_KHAI_QUY] * 4
    assert [i.trang_thai for i in items] == [DeadlineStatus.DA_LAP, DeadlineStatus.DA_LAP,
                                             DeadlineStatus.QUA_HAN, DeadlineStatus.SAP_TOI]
    assert items[2].so_ngay_con_lai == -22   # Q3 han 31/10/2026
    assert items[3].so_ngay_con_lai == 70    # Q4 han 31/01/2027


def test_income_method_adds_annual_settlement_by_31_march_sorted_last():
    items = filing_calendar(2026, TODAY, phai_khai_thue=True, quyet_toan_tncn=True, da_lap=set())
    last = items[-1].nghia_vu
    assert (last.mau, last.han_nop) == (MAU_QUYET_TOAN, date(2027, 3, 31))
    assert last.can_cu == "NĐ 68/2026 Điều 8 khoản 3 điểm c"
    assert [i.nghia_vu.han_nop for i in items] == sorted(i.nghia_vu.han_nop for i in items)


def test_deadline_day_itself_is_not_overdue_but_next_day_is():
    def q1_status(today: date) -> DeadlineStatus:
        return filing_calendar(2026, today, True, False, set())[0].trang_thai

    assert q1_status(date(2026, 4, 30)) is DeadlineStatus.SAP_TOI
    assert q1_status(date(2026, 5, 1)) is DeadlineStatus.QUA_HAN


def test_forms_of_other_year_do_not_count_as_done():
    items = filing_calendar(2026, TODAY, True, False, da_lap={quarterly_code(2025, 1)})
    assert items[0].trang_thai is DeadlineStatus.QUA_HAN


def test_to_dict_is_json_ready():
    d = filing_calendar(2026, TODAY, True, False, set())[0].to_dict()
    assert d == {"ma": "01/CNKD:Q1/2026", "mau": "01/CNKD", "ky": "Q1/2026", "han_nop": "2026-04-30",
                 "can_cu": "NĐ 68/2026 Điều 8 khoản 3 điểm a", "trang_thai": "qua_han", "so_ngay_con_lai": -206}

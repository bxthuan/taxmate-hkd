"""Lich han nop ho so thue cua ho kinh doanh. Domain thuan: chi tinh ngay, khong goi DB, khong doc dong ho.

Can cu NĐ 68/2026 Dieu 8:
- khoan 1 diem a: doanh thu nam khong vuot nguong -> thong bao doanh thu thuc te cham nhat ngay 31/01 nam sau;
- khoan 3 diem a: khai thue theo quy -> cham nhat ngay cuoi cung cua thang dau tien cua quy tiep theo;
- khoan 3 diem c: khai quyet toan thue TNCN theo nam -> cham nhat ngay 31/3 nam sau.
"""
import calendar
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

MAU_KHAI_QUY = "01/CNKD"
MAU_QUYET_TOAN = "02/CNKD-TNCN-QTT"
MAU_THONG_BAO = "Thông báo doanh thu"

CAN_CU_QUY = "NĐ 68/2026 Điều 8 khoản 3 điểm a"
CAN_CU_QUYET_TOAN = "NĐ 68/2026 Điều 8 khoản 3 điểm c"
CAN_CU_THONG_BAO = "NĐ 68/2026 Điều 8 khoản 1 điểm a"


class DeadlineStatus(StrEnum):
    DA_LAP = "da_lap_to_khai"  # da lap to khai nhap trong ung dung (chu ho tu nop tren cong thue)
    QUA_HAN = "qua_han"
    SAP_TOI = "sap_toi"


@dataclass(frozen=True)
class Obligation:
    """Mot nghia vu nop ho so: mau nao, cho ky nao, han ngay nao, theo dieu nao."""
    ma: str
    mau: str
    ky: str
    han_nop: date
    can_cu: str


@dataclass(frozen=True)
class DeadlineItem:
    nghia_vu: Obligation
    trang_thai: DeadlineStatus
    so_ngay_con_lai: int  # am khi da qua han

    def to_dict(self) -> dict:
        o = self.nghia_vu
        return {"ma": o.ma, "mau": o.mau, "ky": o.ky, "han_nop": o.han_nop.isoformat(), "can_cu": o.can_cu,
                "trang_thai": self.trang_thai.value, "so_ngay_con_lai": self.so_ngay_con_lai}


def last_day_of_month(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def quarterly_deadline(nam: int, quy: int) -> date:
    """Ngay cuoi cung cua thang dau tien cua quy tiep theo (Q4 -> 31/01 nam sau)."""
    if quy not in (1, 2, 3, 4):
        raise ValueError("Quý phải từ 1 đến 4.")
    return last_day_of_month(nam + 1, 1) if quy == 4 else last_day_of_month(nam, quy * 3 + 1)


def quarterly_code(nam: int, quy: int) -> str:
    """Ma nghia vu khai quy, dung de doi chieu voi to khai da lap."""
    return f"{MAU_KHAI_QUY}:Q{quy}/{nam}"


def annual_obligations(nam: int, phai_khai_thue: bool, quyet_toan_tncn: bool) -> list[Obligation]:
    """Cac nghia vu cua nam tinh thue `nam`.

    phai_khai_thue: doanh thu nam vuot nguong mien thue -> khai 01/CNKD theo 4 quy; nguoc lai chi thong bao doanh thu.
    quyet_toan_tncn: ho tinh TNCN theo thu nhap -> them quyet toan nam 02/CNKD-TNCN-QTT.
    """
    if not phai_khai_thue:
        return [Obligation(f"thong_bao_doanh_thu:{nam}", MAU_THONG_BAO, f"Năm {nam}", date(nam + 1, 1, 31),
                           CAN_CU_THONG_BAO)]
    items = [Obligation(quarterly_code(nam, q), MAU_KHAI_QUY, f"Q{q}/{nam}", quarterly_deadline(nam, q), CAN_CU_QUY)
             for q in (1, 2, 3, 4)]
    if quyet_toan_tncn:
        items.append(Obligation(f"{MAU_QUYET_TOAN}:{nam}", MAU_QUYET_TOAN, f"Năm {nam}", date(nam + 1, 3, 31),
                                CAN_CU_QUYET_TOAN))
    return items


def classify(o: Obligation, today: date, da_lap: set[str]) -> DeadlineItem:
    """Da lap to khai > qua han (sau ngay han) > sap toi. Dung ngay han van chua qua han."""
    con_lai = (o.han_nop - today).days
    if o.ma in da_lap:
        status = DeadlineStatus.DA_LAP
    elif con_lai < 0:
        status = DeadlineStatus.QUA_HAN
    else:
        status = DeadlineStatus.SAP_TOI
    return DeadlineItem(o, status, con_lai)


def filing_calendar(nam: int, today: date, phai_khai_thue: bool, quyet_toan_tncn: bool,
                    da_lap: set[str]) -> list[DeadlineItem]:
    """Lich han nop cua nam `nam`, sap theo ngay han."""
    items = [classify(o, today, da_lap) for o in annual_obligations(nam, phai_khai_thue, quyet_toan_tncn)]
    return sorted(items, key=lambda i: i.nghia_vu.han_nop)

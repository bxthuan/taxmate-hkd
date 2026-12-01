"""Khoan chi co duoc tru khi tinh thue TNCN theo phuong phap thu nhap khong (NĐ 68/2026 Dieu 6).

Dieu 6 khoan 1: chi phi duoc tru phai (a) thuc te phat sinh, lien quan SXKD, (b) co du hoa don, chung tu,
(c) khoan thanh toan TUNG LAN tu nguong (5 trieu dong) tro len phai co chung tu thanh toan KHONG dung tien mat.
Dieu 6 khoan 2 diem b: khoan chi khong du hoa don, chung tu -> khong duoc tru.

Danh gia luc DOC (khong chi luc ghi) -> doi nguong trong bo quy tac thue thi so lieu cap nhat ngay.
Dieu kien (a) "lien quan SXKD" la phan doan cua chu ho, he thong khong kiem duoc.
"""
from dataclasses import asdict, dataclass

from app.domain.tax.methods import vn_number

LOAI_CHUNG_TU = {"hoa_don": "Hóa đơn", "hop_dong": "Hợp đồng", "khong_co": "Không có"}
HINH_THUC_THANH_TOAN = {"tien_mat": "Tiền mặt", "chuyen_khoan": "Chuyển khoản", "the": "Thẻ", "vi_dien_tu": "Ví điện tử"}
CAN_CU_CHUNG_TU = "NĐ 68/2026 Điều 6 khoản 2 điểm b"
CAN_CU_TIEN_MAT = "NĐ 68/2026 Điều 6 khoản 1"
DEFAULT_NGUONG_KHONG_TIEN_MAT = 5_000_000


@dataclass(frozen=True)
class Deductibility:
    duoc_tru: bool
    ly_do: str | None = None      # vi sao KHONG duoc tru
    canh_bao: str | None = None   # duoc tru nhung con thieu thong tin can bo sung
    can_cu: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def invoice_key(so_hoa_don: str | None, mst_nguoi_ban: str | None, nguoi_ban: str | None) -> str | None:
    """Khoa nhan dien MOT hoa don (= mot lan thanh toan): so hoa don + nguoi ban. None neu khong co so hoa don."""
    so = "".join(ch for ch in (so_hoa_don or "").upper() if ch.isalnum())
    if not so:
        return None
    seller = "".join(ch for ch in (mst_nguoi_ban or nguoi_ban or "").upper() if ch.isalnum())
    return f"{so}|{seller}"


def assess_expense(loai_chung_tu: str, so_tien: int, hinh_thuc_thanh_toan: str | None,
                   nguong: int = DEFAULT_NGUONG_KHONG_TIEN_MAT, tong_hoa_don: int | None = None) -> Deductibility:
    """tong_hoa_don: tong cac dong cung mot hoa don (Dieu 6 tinh theo 'thanh toan tung lan'): tach mot hoa don tien
    mat thanh nhieu dong nho van bi danh gia theo tong."""
    if loai_chung_tu == "khong_co":
        return Deductibility(False, "Không có hóa đơn, chứng từ", can_cu=CAN_CU_CHUNG_TU)
    lan_tt = max(so_tien, tong_hoa_don or 0)
    tach = lan_tt > so_tien
    if lan_tt >= nguong:
        if hinh_thuc_thanh_toan == "tien_mat":
            chi_tiet = f"Hóa đơn tổng {vn_number(lan_tt)} ₫ (tách nhiều dòng)" if tach else f"Khoản {vn_number(lan_tt)} ₫"
            return Deductibility(False, f"{chi_tiet} trả bằng tiền mặt; khoản từ {vn_number(nguong)} ₫ phải có chứng "
                                        "từ thanh toán không dùng tiền mặt", can_cu=CAN_CU_TIEN_MAT)
        if not hinh_thuc_thanh_toan:
            return Deductibility(True, canh_bao=f"Chưa ghi cách thanh toán: khoản từ {vn_number(nguong)} ₫ chỉ được "
                                                "trừ khi trả không dùng tiền mặt", can_cu=CAN_CU_TIEN_MAT)
    return Deductibility(True)

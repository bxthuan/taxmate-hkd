"""Dung noi dung to khai Mau 01/CNKD (Thong tu 50/2026/TT-BTC ngay 13/5/2026) tu mot to khai da lap.

Mot nguon du lieu cho CA ban xem truoc (web) va file PDF -> hai ban luon khop.
Bo cuc theo mau: phan dau [01]-[07], Phan A (thue GTGT, TNCN theo nhom nganh nghe), dong tong [18]-[20],
Phan B/C (TTĐB, tai nguyen, BVMT: ho khong phat sinh), cam doan, chu ky.

CHUA DOI CHIEU: ma chi tieu tung cot cua Phan A ([08]-[17]) - cac nguon doc duoc (taca.edu.vn, ketoanthienung.net,
23/11/2026) vo bang khi doc, khong xac dinh chac ma nao thuoc cot nao -> de trong, ghi ro tren to khai.
"""
from dataclasses import dataclass
from datetime import datetime

THONG_TU = "Thông tư số 50/2026/TT-BTC ngày 13 tháng 5 năm 2026 của Bộ trưởng Bộ Tài chính"

DOI_TUONG = (
    ("ty_le", "Hộ kinh doanh, cá nhân kinh doanh thuộc đối tượng nộp thuế TNCN trên doanh thu tính thuế"),
    ("thu_nhap", "Hộ kinh doanh, cá nhân kinh doanh thuộc đối tượng nộp thuế TNCN trên thu nhập tính thuế"),
    ("tmdt", "Hộ kinh doanh, cá nhân kinh doanh chỉ có hoạt động kinh doanh trên nền tảng thương mại điện tử, nền tảng số "
             "khác không có chức năng đặt hàng trực tuyến và chức năng thanh toán"),
    ("thue_khac", "Hộ kinh doanh, cá nhân kinh doanh khai các loại thuế khác (thuế TTĐB, thuế tài nguyên, thuế/phí bảo vệ "
                  "môi trường)"),
    ("hd_lan_phat_sinh", "Trường hợp đề nghị cấp hóa đơn điện tử có mã của cơ quan thuế theo lần phát sinh"),
)

# Nhom nganh nghe tren mau (a)-(e) <-> nhom_nganh trong bo quy tac thue cua ung dung
NHOM = (
    ("1.1", "a", "Phân phối, cung cấp hàng hóa", "hang_hoa"),
    ("1.2", "b", "Dịch vụ, xây dựng không bao thầu nguyên vật liệu", "dich_vu"),
    ("1.3", "c", "Hoạt động cho thuê tài sản trừ bất động sản", None),
    ("1.4", "d", "Sản xuất, vận tải, dịch vụ có gắn với hàng hóa, xây dựng có bao thầu nguyên vật liệu", "san_xuat_van_tai"),
    ("1.5", "đ", "Hoạt động cung cấp sản phẩm nội dung thông tin số về giải trí, trò chơi điện tử, phim số, ảnh số, "
                "nhạc số, quảng cáo số", None),
    ("1.6", "e", "Hoạt động kinh doanh khác", "khac"),
)

COT = (  # Phan A: (so cot, nhom thue, ten cot)
    ("(4)", "Thuế GTGT", "Tổng doanh thu"),
    ("(5)", "Thuế GTGT", "Trong đó: doanh thu không chịu thuế GTGT"),
    ("(6)", "Thuế GTGT", "Trong đó: doanh thu chịu thuế suất 0%"),
    ("(7)", "Thuế GTGT", "Số thuế phải nộp"),
    ("(8)", "Thuế TNCN", "Doanh thu chịu thuế"),
    ("(9)", "Thuế TNCN", "Doanh thu được trừ để xác định doanh thu tính thuế"),
    ("(10)", "Thuế TNCN", "Số thuế phải nộp"),
)

CAM_DOAN = "Tôi cam đoan những nội dung kê khai trên là đúng và chịu trách nhiệm trước pháp luật về những nội dung đã khai./."


@dataclass
class Row:
    stt: str
    ten: str
    kind: str                          # "section" | "group" | "data" | "total"
    ma: str = ""
    values: list[int | None] | None = None   # 7 cot (4)-(10); None = de trong

    def to_dict(self) -> dict:
        return {"stt": self.stt, "ten": self.ten, "kind": self.kind, "ma": self.ma, "values": self.values}


def _values(form, ct: dict) -> tuple[list[int | None], list[str]]:
    """7 cot Phan A cho dong nhom nganh cua ho; kem ghi chu cach tinh."""
    dt, gtgt = form.doanh_thu, form.thue_gtgt
    notes = []
    khong_chiu = dt if gtgt == 0 and dt > 0 else 0
    if khong_chiu:
        notes.append("Doanh thu năm ước tính không vượt ngưỡng nên doanh thu quý ghi vào cột không chịu thuế GTGT.")
    if form.phuong_phap == "ty_le":
        tinh_thue = ct.get("doanh_thu_tinh_thue_tncn")
        if tinh_thue is None:  # to khai lap truoc khi co anh chup: suy tu so thue / ty le
            rate = ct.get("ty_le_tncn")
            tinh_thue = round(form.thue_tncn / rate) if rate and form.thue_tncn is not None else None
            notes.append("Tờ khai lập trước khi có ảnh chụp số liệu: doanh thu tính thuế TNCN suy từ số thuế và tỷ lệ.")
        duoc_tru = dt - tinh_thue if tinh_thue is not None else None
        return [dt, khong_chiu, 0, gtgt, dt, duoc_tru, form.thue_tncn], notes
    notes.append("TNCN tính theo thu nhập: tạm nộp theo quý, quyết toán năm. TaxMate chưa tính số tạm nộp nên cột (9), "
                 "(10) để trống; chủ hộ tự xác định.")
    return [dt, khong_chiu, 0, gtgt, dt, None, None], notes


def build(form, household) -> dict:
    """Noi dung to khai de hien thi / xuat PDF. Thong tin ho lay tu anh chup luc lap (neu co), khong thi lay hien tai."""
    ct = form.chi_tiet or {}
    ho = ct.get("ho") or {"ten_ho": household.ten_ho, "mst": household.mst, "chu_ho": household.chu_ho,
                          "dia_chi": household.dia_chi}
    nhom = ct.get("nhom_nganh") or household.nhom_nganh
    vals, notes = _values(form, ct)
    empty = [None] * 7

    rows = [Row("I", "Hoạt động sản xuất, kinh doanh hàng hóa, cung cấp dịch vụ có địa điểm kinh doanh cố định",
                "section", values=vals),
            Row("1", f"Trụ sở kinh doanh: {ho.get('dia_chi') or ''}".strip(), "group", values=vals)]
    for stt, chu, ten, key in NHOM:
        rows.append(Row(stt, f"{ten} ({chu})", "data", values=vals if key == nhom else empty))
    rows += [
        Row("II", "Hoạt động kinh doanh trên nền tảng thương mại điện tử, nền tảng số khác không có chức năng đặt hàng "
                  "trực tuyến và chức năng thanh toán", "section", values=empty),
        Row("III", "Hoạt động cấp hóa đơn điện tử có mã của cơ quan thuế theo từng lần phát sinh", "section", values=empty),
        Row("IV", "Tổng cộng", "total", "[18]", vals),
        Row("V", "Số thuế được miễn", "total", "[19]", [None, None, None, 0, None, None, 0 if vals[6] is not None else None]),
        Row("VI", "Số thuế còn phải nộp", "total", "[20]", [None, None, None, vals[3], None, None, vals[6]]),
    ]
    created: datetime = form.created_at or datetime.now()
    return {
        "id": str(form.id), "mau": form.mau, "thong_tu": THONG_TU,
        "tieu_de": "TỜ KHAI THUẾ ĐỐI VỚI HỘ KINH DOANH, CÁ NHÂN KINH DOANH",
        "ap_dung": "(Áp dụng cho hộ kinh doanh, cá nhân kinh doanh có doanh thu năm trên 01 tỷ đồng)",
        "doi_tuong": [{"text": t, "checked": k == form.phuong_phap} for k, t in DOI_TUONG],
        "ky": [{"ma": "[01a]", "text": "Tháng …. năm ……", "checked": False},
               {"ma": "[01b]", "text": f"Quý {form.quy} năm {form.nam}", "checked": True},
               {"ma": "[01c]", "text": "Lần phát sinh ……", "checked": False}],
        "lan_dau": True, "bo_sung": None,
        "nguoi_nop": [
            {"ma": "[04]", "ten": "Người nộp thuế", "gia_tri": ho.get("chu_ho") or ho.get("ten_ho") or ""},
            {"ma": "[05]", "ten": "Mã số thuế", "gia_tri": ho.get("mst") or ""},
            {"ma": "[06]", "ten": "Tổ chức/cá nhân khai, nộp thuế thay theo ủy quyền (nếu có)", "gia_tri": ""},
            {"ma": "[06.1]", "ten": "Mã số thuế", "gia_tri": ""},
            {"ma": "[06.2]", "ten": "Văn bản ủy quyền (nếu có): Số …… ngày …… tháng …… năm ……", "gia_tri": ""},
            {"ma": "[07]", "ten": "Tên đại lý thuế (nếu có)", "gia_tri": ""},
            {"ma": "[07.1]", "ten": "Mã số thuế", "gia_tri": ""},
        ],
        "ten_cua_hang": ho.get("ten_ho") or "",
        "don_vi_tien": "Đồng Việt Nam",
        "cot": [{"so": s, "nhom": n, "ten": t} for s, n, t in COT],
        "dong": [r.to_dict() for r in rows],
        "phan_khac": [
            "B. KÊ KHAI THUẾ TIÊU THỤ ĐẶC BIỆT (TTĐB): không phát sinh",
            "C. KÊ KHAI THUẾ TÀI NGUYÊN, THUẾ BẢO VỆ MÔI TRƯỜNG, PHÍ BẢO VỆ MÔI TRƯỜNG: không phát sinh",
        ],
        "cam_doan": CAM_DOAN,
        "noi_ngay": f"……………, ngày {created.day:02d} tháng {created.month:02d} năm {created.year}",
        "nguoi_ky": ho.get("chu_ho") or ho.get("ten_ho") or "",
        "ghi_chu_mau": [
            "TNCN: thu nhập cá nhân; GTGT: giá trị gia tăng; TTĐB: tiêu thụ đặc biệt; BVMT: bảo vệ môi trường.",
            "Chỉ tiêu [01b]: dành cho hộ kinh doanh, cá nhân kinh doanh có doanh thu năm trên 01 tỷ đồng đến 50 tỷ đồng.",
            "Số thuế được miễn là số thuế được miễn theo mức Chính phủ quy định.",
        ],
        "luu_y_taxmate": [
            "Bản nháp do TaxMate HKD lập từ sổ sách của hộ; chủ hộ tự kiểm tra và nộp trên cổng thuế điện tử.",
            "Mã chỉ tiêu từng cột của Phần A ([08]–[17]) chưa đối chiếu được với văn bản gốc Thông tư 50/2026/TT-BTC "
            "nên để trống; số thứ tự cột (4)–(10) do TaxMate đánh để dễ đọc.",
            *notes,
        ],
        "tom_tat": {"nam": form.nam, "quy": form.quy, "phuong_phap": form.phuong_phap, "doanh_thu": form.doanh_thu,
                    "thue_gtgt": form.thue_gtgt, "thue_tncn": form.thue_tncn, "han_nop": ct.get("han_nop")},
    }

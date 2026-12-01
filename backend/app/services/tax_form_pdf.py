"""Xuat to khai Mau 01/CNKD ra PDF (A4 doc) tu noi dung cua tax_form_doc.build().
Font Tinos (metric giong Times New Roman, co dau tieng Viet, SIL OFL) dong goi trong app/assets/fonts."""
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableCellFillMode, XPos, YPos

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
F = "Tinos"


def _money(v) -> str:
    return "" if v is None else f"{v:,}".replace(",", ".")


class _Pdf(FPDF):
    def __init__(self, footer_note: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.footer_note = footer_note
        self.set_margins(14, 12, 14)
        self.set_auto_page_break(True, 16)
        for style, name in (("", "Regular"), ("B", "Bold"), ("I", "Italic")):
            self.add_font(F, style, str(FONT_DIR / f"Tinos-{name}.ttf"))

    def footer(self):
        self.set_y(-12)
        self.set_font(F, "I", 7.5)
        self.set_text_color(110)
        self.cell(0, 4, f"{self.footer_note}  ·  Trang {self.page_no()}/{{nb}}", align="C")
        self.set_text_color(0)


def render(doc: dict) -> bytes:
    pdf = _Pdf("Bản nháp do TaxMate HKD lập, chủ hộ tự kiểm tra trước khi nộp trên cổng thuế điện tử")
    pdf.add_page()
    w = pdf.epw

    # --- Goc phai: mau so, thong tu ---
    pdf.set_font(F, "B", 10)
    pdf.cell(0, 5, f"Mẫu số: {doc['mau']}", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "I", 8.5)
    pdf.multi_cell(0, 4, f"(Kèm theo {doc['thong_tu']})", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    # --- Quoc hieu, tieu de ---
    pdf.set_font(F, "B", 11.5)
    pdf.cell(0, 5.5, "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "B", 11)
    pdf.cell(0, 5.5, "Độc lập - Tự do - Hạnh phúc", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    x0 = pdf.l_margin + w / 2 - 25
    pdf.line(x0, pdf.get_y(), x0 + 50, pdf.get_y())
    pdf.ln(4)
    pdf.set_font(F, "B", 13)
    pdf.multi_cell(0, 6, doc["tieu_de"], align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "I", 9.5)
    pdf.multi_cell(0, 5, doc["ap_dung"], align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    def check_line(checked: bool, text: str, size: float = 9.5):
        pdf.set_font(F, "", size)
        box = "[x]" if checked else "[  ]"
        pdf.set_x(pdf.l_margin)
        pdf.cell(8, 4.8, box)
        pdf.multi_cell(w - 8, 4.8, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    for d in doc["doi_tuong"]:
        check_line(d["checked"], d["text"])
    pdf.ln(1.5)

    # --- [01]-[03] ---
    pdf.set_font(F, "B", 10)
    pdf.cell(0, 5.5, "[01] Kỳ tính thuế:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    for k in doc["ky"]:
        check_line(k["checked"], f"{k['ma']} {k['text']}", 10)
    pdf.set_font(F, "", 10)
    pdf.cell(w / 2, 5.5, f"[02] Lần đầu: {'[x]' if doc['lan_dau'] else '[  ]'}")
    pdf.cell(w / 2, 5.5, f"[03] Bổ sung lần thứ: {doc['bo_sung'] or '……'}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1)

    # --- [04]-[07] ---
    for f in doc["nguoi_nop"]:
        indent = 6 if "." in f["ma"] else 0
        pdf.set_x(pdf.l_margin + indent)
        pdf.set_font(F, "B" if not indent else "", 10)
        label = f"{f['ma']} {f['ten']}: "
        pdf.multi_cell(w - indent, 5.2, label + (f["gia_tri"] or "……………………………………"),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    # --- Phan A ---
    pdf.set_font(F, "B", 10)
    pdf.multi_cell(0, 5.5, "A. KÊ KHAI THUẾ GIÁ TRỊ GIA TĂNG (GTGT), THUẾ THU NHẬP CÁ NHÂN (TNCN)",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "I", 8.5)
    pdf.cell(0, 4.5, f"Đơn vị tiền: {doc['don_vi_tien']}", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    widths = (8, 47, 10, 18, 17, 15, 17, 18, 17, 15)
    pdf.set_font(F, "", 7.5)
    pdf.set_draw_color(60)
    with pdf.table(col_widths=widths, width=sum(widths), line_height=3.6, first_row_as_headings=False,
                   text_align=("CENTER", "LEFT", "CENTER", *(["RIGHT"] * 7)), padding=0.8,
                   cell_fill_mode=TableCellFillMode.NONE) as t:
        pdf.set_font(F, "B", 7.5)
        r = t.row()
        for text in ("STT", "Nhóm ngành nghề", "Mã chỉ tiêu"):
            r.cell(text, rowspan=2, align="C")
        r.cell("Thuế GTGT", colspan=4, align="C")
        r.cell("Thuế TNCN", colspan=3, align="C")
        r = t.row()
        for c in doc["cot"]:
            r.cell(c["ten"], align="C")
        r = t.row()
        for n in ("(1)", "(2)", "(3)", *[c["so"] for c in doc["cot"]]):
            r.cell(n, align="C")
        for d in doc["dong"]:
            bold = d["kind"] in ("section", "total", "group")
            pdf.set_font(F, "B" if bold else "", 7.5)
            r = t.row()
            r.cell(d["stt"], align="C")
            r.cell(d["ten"], align="L")
            r.cell(d["ma"], align="C")
            for v in d["values"] or [None] * 7:
                r.cell(_money(v), align="R")
    pdf.ln(3)

    pdf.set_font(F, "B", 9.5)
    for p in doc["phan_khac"]:
        pdf.multi_cell(0, 5, p, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    # --- Cam doan, chu ky ---
    pdf.set_font(F, "", 10)
    pdf.multi_cell(0, 5, doc["cam_doan"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    if pdf.get_y() > pdf.h - 70:
        pdf.add_page()
    y = pdf.get_y()
    half = w / 2
    pdf.set_font(F, "B", 9.5)
    pdf.cell(half, 5, "NHÂN VIÊN ĐẠI LÝ THUẾ", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "", 9.5)
    pdf.cell(half, 5, "Họ và tên: ……………………………", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(half, 5, "Chứng chỉ hành nghề số: …………………", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_xy(pdf.l_margin + half, y)
    pdf.set_font(F, "I", 9.5)
    pdf.cell(half, 5, doc["noi_ngay"], align="C", new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.set_font(F, "B", 9.5)
    pdf.multi_cell(half, 4.8, "NGƯỜI NỘP THUẾ hoặc\nĐẠI DIỆN HỢP PHÁP CỦA NGƯỜI NỘP THUẾ", align="C",
                   new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.set_font(F, "I", 9)
    pdf.cell(half, 4.8, "(Ký, ghi rõ họ tên/ Ký điện tử)", align="C", new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.ln(16)
    pdf.set_x(pdf.l_margin + half)
    pdf.set_font(F, "B", 10)
    pdf.cell(half, 5, doc["nguoi_ky"], align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)

    # --- Ghi chu cua mau + luu y TaxMate ---
    pdf.set_font(F, "B", 8.5)
    pdf.cell(0, 4.5, "Ghi chú:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "", 8.5)
    for g in doc["ghi_chu_mau"]:
        pdf.multi_cell(0, 4.2, f"- {g}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1.5)
    pdf.set_font(F, "B", 8.5)
    pdf.set_text_color(150, 60, 0)
    pdf.cell(0, 4.5, "Lưu ý của TaxMate (không thuộc mẫu):", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(F, "I", 8.5)
    for g in doc["luu_y_taxmate"]:
        pdf.multi_cell(0, 4.2, f"- {g}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(0)
    pdf.set_title(f"To khai {doc['mau']} Q{doc['tom_tat']['quy']}/{doc['tom_tat']['nam']}")
    pdf.set_creator("TaxMate HKD")
    return bytes(pdf.output())

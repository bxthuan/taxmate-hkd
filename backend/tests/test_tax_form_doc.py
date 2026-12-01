"""To khai Mau 01/CNKD (TT 50/2026/TT-BTC): noi dung xem truoc + PDF dung chung mot nguon."""
import uuid
from datetime import date, datetime
from types import SimpleNamespace as NS

from app.domain.tax.calculator import TaxCalculator
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry
from app.services.tax_form_doc import build
from app.services.tax_form_pdf import render

HO = {"ten_ho": "Tạp hóa Minh Anh", "mst": "8012344821", "chu_ho": "Nguyễn Minh Anh", "dia_chi": "12 Lê Lợi"}
HOUSEHOLD = NS(ten_ho="Tên hiện tại", mst="0000000000", chu_ho="Chủ hiện tại", dia_chi="Địa chỉ mới", nhom_nganh="hang_hoa")


def form(**kw):
    base = dict(id=uuid.uuid4(), mau="01/CNKD", nam=2026, quy=3, phuong_phap="ty_le", doanh_thu=538_000_000,
                thue_gtgt=5_380_000, thue_tncn=1_000_000, created_at=datetime(2026, 11, 23),
                chi_tiet={"nhom_nganh": "hang_hoa", "ty_le_tncn": 0.005, "doanh_thu_tinh_thue_tncn": 200_000_000,
                          "han_nop": "2026-10-31", "ho": HO})
    base.update(kw)
    return NS(**base)


def row(doc, stt):
    return next(r for r in doc["dong"] if r["stt"] == stt)


def test_ty_le_fills_household_industry_row_and_deduction():
    doc = build(form(), HOUSEHOLD)
    assert doc["mau"] == "01/CNKD" and "50/2026/TT-BTC" in doc["thong_tu"]
    # dong (a) phan phoi hang hoa: doanh thu, GTGT, doanh thu chiu thue, phan duoc tru = 538tr - 200tr, TNCN
    assert row(doc, "1.1")["values"] == [538_000_000, 0, 0, 5_380_000, 538_000_000, 338_000_000, 1_000_000]
    assert row(doc, "1.2")["values"] == [None] * 7          # nhom nganh khac de trong
    assert row(doc, "IV")["ma"] == "[18]" and row(doc, "VI")["values"][3] == 5_380_000
    assert row(doc, "VI")["values"][6] == 1_000_000
    assert doc["doi_tuong"][0]["checked"] and not doc["doi_tuong"][1]["checked"]   # nop TNCN tren doanh thu
    assert [k["checked"] for k in doc["ky"]] == [False, True, False] and doc["ky"][1]["text"] == "Quý 3 năm 2026"


def test_household_info_comes_from_snapshot_not_current_profile():
    doc = build(form(), HOUSEHOLD)
    assert doc["nguoi_nop"][0]["gia_tri"] == "Nguyễn Minh Anh" and doc["nguoi_nop"][1]["gia_tri"] == "8012344821"


def test_income_method_leaves_pit_columns_blank_with_note():
    doc = build(form(phuong_phap="thu_nhap", thue_tncn=None), HOUSEHOLD)
    assert row(doc, "1.1")["values"][5:] == [None, None]
    assert doc["doi_tuong"][1]["checked"] and any("theo thu nhập" in n for n in doc["luu_y_taxmate"])


def test_old_form_without_snapshot_derives_taxable_revenue_from_tax_and_rate():
    f = form(chi_tiet={"ty_le_tncn": 0.005})
    doc = build(f, HOUSEHOLD)
    assert row(doc, "1.1")["values"][5] == 538_000_000 - 200_000_000   # 1.000.000 / 0,5% = 200tr tinh thue
    assert doc["nguoi_nop"][0]["gia_tri"] == "Chủ hiện tại"           # khong co anh chup -> ho so hien tai


def test_unverified_part_a_codes_are_flagged_not_invented():
    doc = build(form(), HOUSEHOLD)
    assert all(r["ma"] == "" for r in doc["dong"] if r["kind"] != "total")
    assert any("[08]–[17]" in n for n in doc["luu_y_taxmate"])


def test_pdf_renders_vietnamese_a4():
    data = render(build(form(), HOUSEHOLD))
    assert data.startswith(b"%PDF") and len(data) > 10_000
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    text = "".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    assert "TỜ KHAI THUẾ ĐỐI VỚI HỘ KINH DOANH" in text and "Nguyễn Minh Anh" in text and "5.380.000" in text
    w, h = pdf[0].get_size()
    assert round(w) == 595 and round(h) == 842   # A4 doc (point)


def test_quarter_taxable_revenue_is_part_above_threshold():
    calc = TaxCalculator(RuleRegistry.from_yaml(DEFAULT_RULES_PATH).for_date(date(2026, 11, 23)))
    nguong = calc.rules.nguong_mien_thue
    assert calc.quarter_pit_taxable_revenue(0, nguong) == 0
    assert calc.quarter_pit_taxable_revenue(nguong - 100, nguong + 300) == 300
    assert calc.quarter_pit_taxable_revenue(nguong + 1, nguong + 51) == 50

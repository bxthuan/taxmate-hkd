"""Chi phi duoc tru (NĐ 68/2026 Dieu 6) va kho file chung tu cach ly theo ho."""
import uuid
from datetime import date
from types import SimpleNamespace

import pytest

from app.core.errors import AppError, NotFound
from app.db.models import ExpenseEntry, Receipt
from app.domain.tax.deductible import assess_expense
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry
from app.repositories.repos import LedgerRepository
from app.services.ocr import OcrResult, OcrRow, validate
from app.services.receipts import ReceiptService, _clean_name, sniff_mime

JPG = b"\xff\xd8\xff\xe0" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100


# --- Chi phi duoc tru -------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("loai", "tien", "tt", "duoc_tru", "co_canh_bao"), [
    ("hoa_don", 4_999_999, "tien_mat", True, False),      # duoi nguong: tien mat van duoc tru
    ("hoa_don", 5_000_000, "tien_mat", False, False),     # tu 5 trieu (bao gom dung 5 trieu) tra tien mat: khong
    ("hoa_don", 5_000_000, "chuyen_khoan", True, False),
    ("hop_dong", 15_000_000, "vi_dien_tu", True, False),
    ("hoa_don", 7_000_000, None, True, True),             # chua ghi cach thanh toan: con duoc tru nhung canh bao
    ("khong_co", 100_000, "chuyen_khoan", False, False),  # khong co chung tu: khong duoc tru du nho
])
def test_assess_expense(loai, tien, tt, duoc_tru, co_canh_bao):
    v = assess_expense(loai, tien, tt)
    assert v.duoc_tru is duoc_tru
    assert (v.canh_bao is not None) is co_canh_bao
    if not duoc_tru:
        assert v.ly_do and v.can_cu.startswith("NĐ 68/2026 Điều 6")


def test_threshold_comes_from_rule_set():
    rules = RuleRegistry.from_yaml(DEFAULT_RULES_PATH)
    assert rules.for_date(date(2026, 6, 1)).nguong_thanh_toan_khong_tien_mat == 5_000_000
    assert assess_expense("hoa_don", 6_000_000, "tien_mat", nguong=10_000_000).duoc_tru  # doi nguong -> doi ket qua


def test_ledger_assess_uses_rule_at_expense_date():
    repo = LedgerRepository(None, uuid.uuid4(), RuleRegistry.from_yaml(DEFAULT_RULES_PATH))
    e = ExpenseEntry(ngay=date(2026, 3, 3), so_tien=8_000_000, loai_chung_tu="hoa_don", hinh_thuc_thanh_toan="tien_mat")
    assert not repo.assess(e).duoc_tru
    e.hinh_thuc_thanh_toan = "the"
    assert repo.assess(e).duoc_tru


def test_split_cash_invoice_judged_by_invoice_total():
    """Mot hoa don 7.452.000 tra tien mat bi tach thanh 2 dong < 5 trieu: van KHONG duoc tru (thanh toan tung lan)."""
    repo = LedgerRepository(None, uuid.uuid4(), RuleRegistry.from_yaml(DEFAULT_RULES_PATH))

    def mk(tien, so="1C26TAA-0001234"):
        return ExpenseEntry(id=uuid.uuid4(), ngay=date(2026, 11, 18), so_tien=tien, loai_chung_tu="hoa_don",
                            hinh_thuc_thanh_toan="tien_mat", so_hoa_don=so, mst_nguoi_ban="0312345678")
    a, b, other = mk(3_600_000), mk(3_852_000), mk(3_000_000, so="1C26TAA-0009999")
    v = repo.assess_many([a, b, other])
    assert not v[a.id].duoc_tru and not v[b.id].duoc_tru and "7.452.000" in v[a.id].ly_do
    assert v[other.id].duoc_tru  # hoa don khac, nho hon nguong


def test_ocr_merges_rows_of_one_invoice_into_payment_total():
    rows = [OcrRow(ngay="2026-11-18", mo_ta="Nước ngọt", so_tien=3_600_000, khong_ro=False, so_hoa_don="1C26TAA 0001234",
                   hinh_thuc_thanh_toan="tien_mat"),
            OcrRow(ngay="2026-11-18", mo_ta="Mì gói", so_tien=3_300_000, khong_ro=False, so_hoa_don="1C26TAA-0001234")]
    out = validate(OcrResult(loai="chi_phi", rows=rows, tong_ghi_tren_so=7_452_000), 2026)
    assert len(out["rows"]) == 1
    r = out["rows"][0]
    assert r["so_tien"] == 7_452_000 and r["mo_ta"] == "Nước ngọt; Mì gói" and r["hinh_thuc_thanh_toan"] == "tien_mat"
    assert out["canh_bao_tong"] is None


def test_ocr_sales_book_rows_not_merged():
    rows = [OcrRow(ngay="2026-11-01", mo_ta="bán lẻ", so_tien=500_000, khong_ro=False),
            OcrRow(ngay="2026-11-02", mo_ta="bán lẻ", so_tien=700_000, khong_ro=False)]
    assert len(validate(OcrResult(loai="doanh_thu", rows=rows, tong_ghi_tren_so=1_200_000), 2026)["rows"]) == 2


# --- OCR: kiem tra ma so thue -------------------------------------------------------------------------------------
def test_ocr_mst_normalized_or_flagged():
    rows = [OcrRow(ngay="2026-03-01", mo_ta="a", so_tien=1, khong_ro=False, mst_nguoi_ban="0312 344 8211 23"),
            OcrRow(ngay="2026-03-01", mo_ta="b", so_tien=1, khong_ro=False, mst_nguoi_ban="12345")]
    out = validate(OcrResult(loai="chi_phi", rows=rows, tong_ghi_tren_so=None), 2026)
    assert out["rows"][0]["mst_nguoi_ban"] == "0312344821-123" and not out["rows"][0]["issues"]
    assert out["rows"][1]["mst_nguoi_ban"] is None and "Mã số thuế" in out["rows"][1]["issues"][0]


# --- Kho file: cach ly theo ho -------------------------------------------------------------------------------------
class FakeSession:
    """Du cho ReceiptService: luu ban ghi trong bo nho, truy van tra ve dung ban ghi cua ho (mo phong WHERE)."""

    def __init__(self, used: int = 0, links: int = 0):
        self.added, self.used, self.links = [], used, links

    async def scalar(self, q):
        sql = str(q).lower()
        if "sum(" in sql:
            return self.used
        if "count(" in sql:
            return self.links
        params = q.compile().params
        rid = next(v for k, v in params.items() if k.startswith("id"))
        hid = next(v for k, v in params.items() if k.startswith("household_id"))
        return next((r for r in self.added if r.id == rid and r.household_id == hid), None)

    def add(self, r):
        self.added.append(r)

    async def flush(self):
        pass

    async def delete(self, r):
        self.added.remove(r)


def _svc(tmp_path, hid, session=None, quota=500):
    cfg = SimpleNamespace(receipts_dir=str(tmp_path), receipts_max_mb=1, receipts_quota_mb=quota)
    return ReceiptService(session or FakeSession(), hid, cfg)


def test_sniff_mime_ignores_extension_and_content_type():
    assert sniff_mime(JPG) == "image/jpeg" and sniff_mime(PNG) == "image/png" and sniff_mime(PDF) == "application/pdf"
    assert sniff_mime(b"<html><script>alert(1)</script>") is None   # HTML gia dang anh: tu choi
    assert sniff_mime(b"MZ\x90\x00") is None                          # file chay


async def test_files_are_stored_per_household(tmp_path):
    a, b = uuid.uuid4(), uuid.uuid4()
    ra = await _svc(tmp_path, a).save(JPG, "hoa-don.jpg")
    rb = await _svc(tmp_path, b).save(PNG, "hoa-don.jpg")   # cung ten file: khong de len nhau
    pa, pb = _svc(tmp_path, a).path(ra), _svc(tmp_path, b).path(rb)
    assert pa.parent == tmp_path / str(a) and pb.parent == tmp_path / str(b)
    assert pa.name == f"{ra.id}.jpg" and pa.read_bytes() == JPG and pb.read_bytes() == PNG


async def test_other_household_cannot_get_or_path_a_file(tmp_path):
    a, b = uuid.uuid4(), uuid.uuid4()
    sess = FakeSession()
    r = await _svc(tmp_path, a, sess).save(JPG, "x.jpg")
    assert (await _svc(tmp_path, a, sess).get(r.id)) is r
    with pytest.raises(NotFound):
        await _svc(tmp_path, b, sess).get(r.id)          # ho B hoi id cua ho A -> 404, nhu id khong ton tai
    with pytest.raises(NotFound):
        _svc(tmp_path, b, sess).path(r)                  # ke ca co ban ghi trong tay cung khong ra duong dan
    with pytest.raises(NotFound):
        await _svc(tmp_path, b, sess).ensure_owned(r.id)  # khong gan duoc file cua ho A vao so cua ho B
    assert not await _svc(tmp_path, b, sess).delete_if_unused(r.id)   # ho B khong xoa duoc file cua ho A
    assert _svc(tmp_path, a, sess).path(r).exists()


async def test_file_follows_rows_deleted_only_when_unused(tmp_path):
    hid, sess = uuid.uuid4(), FakeSession(links=2)
    r = await _svc(tmp_path, hid, sess).save(JPG, "so-ban-hang.jpg")
    p = _svc(tmp_path, hid, sess).path(r)
    assert not await _svc(tmp_path, hid, sess).delete_if_unused(r.id)  # con 2 dong dung chung anh: giu
    assert p.exists()
    sess.links = 0
    assert await _svc(tmp_path, hid, sess).delete_if_unused(r.id)      # dong cuoi bi xoa / go: xoa file
    assert not p.exists() and r not in sess.added


async def test_user_filename_never_used_as_path(tmp_path):
    hid = uuid.uuid4()
    r = await _svc(tmp_path, hid).save(JPG, "../../" + str(uuid.uuid4()) + "/../etc/passwd")
    assert r.ten_goc == "passwd"
    assert _svc(tmp_path, hid).path(r).parent == tmp_path / str(hid)
    assert _clean_name("C:\\a\\b\\hoa don.png") == "hoa don.png"


async def test_size_type_and_quota_limits(tmp_path):
    hid = uuid.uuid4()
    with pytest.raises(AppError):
        await _svc(tmp_path, hid).save(b"\xff\xd8\xff" + b"0" * (1024 * 1024), "big.jpg")
    with pytest.raises(AppError):
        await _svc(tmp_path, hid).save(b"GIF89a....", "a.gif")
    with pytest.raises(AppError):
        await _svc(tmp_path, hid, FakeSession(used=500 * 1024 * 1024)).save(JPG, "a.jpg")
    assert not (tmp_path / str(hid)).exists() or not any((tmp_path / str(hid)).iterdir())


async def test_delete_household_files_only_touches_that_household(tmp_path):
    a, b = uuid.uuid4(), uuid.uuid4()
    await _svc(tmp_path, a).save(JPG, "a.jpg")
    rb = await _svc(tmp_path, b).save(JPG, "b.jpg")
    _svc(tmp_path, a).delete_household_files()
    assert not (tmp_path / str(a)).exists()
    assert _svc(tmp_path, b).path(rb).exists()


def test_receipt_model_has_no_path_column():
    assert "path" not in Receipt.__table__.columns  # duong dan luon suy ra tu id, khong luu / nhan tu ngoai


# --- PDF: co lop chu thi doc chu, ban scan moi ve thanh anh -----------------------------------------------------
def _scan_pdf() -> bytes:
    import io as _io

    from PIL import Image
    buf = _io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(buf, "PDF", resolution=72)
    return buf.getvalue()


def test_text_layer_detection():
    from app.services.ocr import has_text_layer
    invoice = "HÓA ĐƠN GIÁ TRỊ GIA TĂNG Ký hiệu 1C26TAA Số 0001234 Tổng cộng tiền thanh toán: 7.452.000 đồng, tiền mặt"
    assert has_text_layer([invoice])
    assert not has_text_layer([""])                                   # ban scan: khong co chu
    assert not has_text_layer(["Trang 1"])                            # qua it chu
    assert not has_text_layer(["HOA DON GIA TRI GIA TANG tong cong 7452000 dong tien mat thanh toan"])  # font mat dau
    assert not has_text_layer([invoice + "\ufffd" * 40])              # loi ma hoa


def test_scan_pdf_goes_to_image_path():
    from app.services.ocr import has_text_layer, pdf_page_images, pdf_text_pages
    data = _scan_pdf()
    pages, total = pdf_text_pages(data)
    assert total == 1 and not has_text_layer(pages)
    imgs = pdf_page_images(data, 3)
    assert len(imgs) == 1 and imgs[0][:3] == b"\xff\xd8\xff"         # JPEG


def test_broken_pdf_rejected_with_clear_message():
    from app.services.ocr import pdf_text_pages
    with pytest.raises(AppError, match="PDF"):
        pdf_text_pages(b"%PDF-1.7\nkhong phai pdf that")


async def test_text_pdf_uses_text_model_not_vision():
    from app.services import ocr as ocr_mod
    calls = {"vision": 0, "text": 0}

    class Fake:
        def __init__(self, kind): self.kind = kind
        async def ainvoke(self, msgs):
            calls[self.kind] += 1
            return OcrResult(loai="chi_phi", rows=[OcrRow(ngay="2026-11-18", mo_ta="Nhập hàng", so_tien=7_452_000,
                                                           khong_ro=False, so_hoa_don="1C26TAA-0001234")],
                             tong_ghi_tren_so=7_452_000)
    svc = ocr_mod.OcrService.__new__(ocr_mod.OcrService)
    svc.model, svc.text_model = Fake("vision"), Fake("text")
    orig = ocr_mod.pdf_text_pages
    ocr_mod.pdf_text_pages = lambda data: (["HÓA ĐƠN GIÁ TRỊ GIA TĂNG số 0001234, tổng cộng thanh toán 7.452.000 đồng"], 1)
    try:
        out = await svc.read_pdf(b"%PDF-", 2026)
    finally:
        ocr_mod.pdf_text_pages = orig
    assert calls == {"vision": 0, "text": 1} and out["cach_doc"] == "chu_pdf" and out["rows"][0]["so_tien"] == 7_452_000
    out = await svc.read_pdf(_scan_pdf(), 2026)                      # ban scan: model doc anh, model van ban khong goi
    assert calls == {"vision": 1, "text": 1} and out["cach_doc"] == "anh_pdf_scan"

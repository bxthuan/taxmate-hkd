"""Guard so tien: moi so tien trong cau tra loi phai co trong ket qua tool cua luot (hoac suy ra truc tiep)."""
import json

import pytest

from app.guardrails.guards import enforce_amounts, extract_amounts, unsupported_amounts

TOOL = json.dumps({"quy": 3, "doanh_thu_quy": 538000000, "thue_gtgt": 5380000, "thue_tncn_quy": 2690000,
                   "han_nop": "2026-10-31"})
COMPARE = json.dumps({"ket_qua": [{"phuong_phap": "ty_le", "thue_tncn": 5320000},
                                  {"phuong_phap": "thu_nhap", "thue_tncn": 35352000}]})
PASSAGE = "Hộ kinh doanh có doanh thu năm từ 01 tỷ đồng trở xuống thì không phải nộp thuế GTGT."


@pytest.mark.parametrize("text, value", [
    ("5.380.000 ₫", 5_380_000), ("5,38 triệu", 5_380_000), ("538 triệu đồng", 538_000_000),
    ("2,06 tỷ", 2_060_000_000), ("1.548 triệu", 1_548_000_000), ("5380000 đồng", 5_380_000), ("01 tỷ", 1e9),
])
def test_extract(text, value):
    assert [a.value for a in extract_amounts(text)] == [value]


def test_ignores_non_money_numbers():
    assert extract_amounts("Điều 7 khoản 3, năm 2026, ngày 31/10/2026, thuế suất 0,5%, tỷ lệ 1%") == []
    assert extract_amounts("theo phương pháp 2 tỷ lệ") == []  # "tỷ lệ" khong phai don vi tien


def test_supported_amounts_pass():
    answer = "Quý 3: doanh thu 538.000.000 ₫, GTGT 5.380.000 ₫ (5,38 triệu), TNCN 2.690.000 ₫."
    assert enforce_amounts(answer, [TOOL]) == (answer, False)


def test_derived_sum_and_difference_pass():
    assert unsupported_amounts("Tổng phải nộp 8.070.000 ₫.", [TOOL]) == []           # 5.380.000 + 2.690.000
    assert unsupported_amounts("Tiết kiệm 30.032.000 ₫ nếu chọn tỷ lệ.", [COMPARE]) == []  # hieu hai phuong phap


def test_amounts_from_passages_and_question_pass():
    assert unsupported_amounts("Ngưỡng hiện nay là 1 tỷ đồng [1].", [PASSAGE]) == []
    assert unsupported_amounts("Doanh thu 800 triệu thì không phải nộp.", ["Doanh thu 800 triệu có phải nộp?"]) == []


def test_invented_amount_gets_warning_not_rewrite():
    answer = "Thuế GTGT quý 3 là 5.830.000 ₫."
    text, changed = enforce_amounts(answer, [TOOL])
    assert changed and text.startswith(answer) and "5.830.000" in text[len(answer):] and "Lưu ý" in text


def test_no_tool_results_any_amount_warns():
    assert unsupported_amounts("Bạn nộp khoảng 3 triệu.", ["Thuế quý này bao nhiêu?"]) == ["3 triệu"]


def test_rounding_tolerance_is_bounded():
    assert unsupported_amounts("khoảng 5,4 triệu", [TOOL]) == []        # 5.380.000 lam tron 1 chu so
    assert unsupported_amounts("khoảng 5,5 triệu", [TOOL]) == ["5,5 triệu"]

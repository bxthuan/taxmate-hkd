"""Phan tich anh huong van ban moi: chong bia thay doi quy tac."""
from app.services.legal_impact import RuleChange, grounded_changes, ref_keys, rules_summary


def test_ref_keys_decree_and_law_alias():
    assert {"68/2026", "NĐ 68"} <= ref_keys("68/2026/NĐ-CP sửa đổi Nghị định")
    assert "Luật TNCN" in ref_keys("Luật Thuế thu nhập cá nhân")
    assert "Luật TNCN" in ref_keys("112/VBHN-VPQH")


def test_grounded_changes_drops_invented_numbers():
    text = "Điều 1. Ngưỡng doanh thu là 1.500.000.000 đồng."
    real = RuleChange(quy_tac="Ngưỡng", gia_tri_hien_tai="1.000.000.000", gia_tri_trong_van_ban="1.500.000.000 đồng",
                      can_cu="Điều 1")
    fake = RuleChange(quy_tac="Tỷ lệ GTGT", gia_tri_hien_tai="1%", gia_tri_trong_van_ban="7%", can_cu="Điều 2")
    assert [c["quy_tac"] for c in grounded_changes([real, fake], text)] == ["Ngưỡng"]


def test_rules_summary_formats_numbers():
    s = rules_summary({"nguong_mien_thue": 1_000_000_000, "nguong_bat_buoc_thu_nhap": 3_000_000_000,
                       "bac_thue_suat_thu_nhap": [{"den": None, "ty_le": 0.2}],
                       "nhom_nganh": {"hang_hoa": {"ten": "Hàng hóa", "gtgt": 0.01, "tncn": 0.005}}})
    assert "1.000.000.000" in s and "20%" in s and "GTGT 1.0%" in s


def test_manifest_edges_and_temporal_lookup():
    from datetime import date

    from app.services.amendment_graph import AmendmentGraph, Edge, manifest_edges
    manifest = [
        {"so_hieu": "68/2026/NĐ-CP", "hieu_luc_tu": "2026-03-05",
         "sua_doi": [{"dieu": [3, 4], "boi": "141/2026/NĐ-CP, Điều 1", "noi_dung": "500 triệu -> 01 tỷ"}]},
        {"so_hieu": "141/2026/NĐ-CP", "hieu_luc_tu": "2026-01-01"},
    ]
    edges = manifest_edges(manifest)
    assert {(e.dieu, e.van_ban_sua, e.dieu_sua) for e in edges} == {(3, "141/2026/NĐ-CP", 1), (4, "141/2026/NĐ-CP", 1)}
    assert edges[0].hieu_luc_tu == date(2026, 1, 1)  # ngay hieu luc cua van ban SUA DOI
    g = AmendmentGraph(None)
    g.edges = [*edges, Edge("68/2026/NĐ-CP", 3, "200/2026/NĐ-CP", None, date(2027, 1, 1), "", "upload")]
    done, upcoming = g.lookup("NĐ 68/2026", 3, date(2026, 6, 1))
    assert [e.ref for e in done] == ["141/2026/NĐ-CP, Điều 1"] and [e.van_ban_sua for e in upcoming] == ["200/2026/NĐ-CP"]
    done, _ = g.lookup("68/2026/NĐ-CP", 3, date(2027, 2, 1))
    assert done[-1].van_ban_sua == "200/2026/NĐ-CP"  # lan sua moi nhat da hieu luc
    assert g.lookup("68/2026/NĐ-CP", 6, date(2026, 6, 1)) == ([], [])  # Dieu 6 khong bi sua


def test_annotate_amendments_sets_hop_reference():
    from datetime import date

    from app.services.amendment_graph import AmendmentGraph, Edge
    from app.services.retrieval import LegalRetriever, Passage
    r = LegalRetriever.__new__(LegalRetriever)
    r.amendments = AmendmentGraph(None)
    r.amendments.edges = [Edge("68/2026/NĐ-CP", 3, "141/2026/NĐ-CP", 1, date(2026, 1, 1), "", "he_thong")]
    p3 = Passage("a", "68/2026/NĐ-CP", "", "Điều 3. Ngưỡng", "", 0, 0, "", "A", sua_doi_boi="cũ")
    p6 = Passage("b", "68/2026/NĐ-CP", "", "Điều 6. Hạn nộp", "", 0, 0, "", "A")
    r.annotate_amendments([p3, p6], date(2026, 6, 1))
    assert p3.sua_doi_boi == "141/2026/NĐ-CP, Điều 1" and p3.lich_su_sua_doi[0]["hieu_luc_tu"] == "2026-01-01"
    assert p6.sua_doi_boi is None and p6.lich_su_sua_doi is None


def test_grounding_rejects_digits_inside_other_numbers():
    text = "Luật năm 2015 quy định. Điều 2. Tỷ lệ 1,5% và ngưỡng 1.500.000.000 đồng."
    def ch(v):
        return RuleChange(quy_tac="x", gia_tri_hien_tai="", gia_tri_trong_van_ban=v, can_cu="")
    kept = [c["gia_tri_trong_van_ban"] for c in grounded_changes([ch("15%"), ch("1,5%"), ch("1.500.000.000"),
                                                                  ch("1500000000 đồng"), ch("201")], text)]
    assert kept == ["1,5%", "1.500.000.000", "1500000000 đồng"]


def test_focus_text_keeps_repeal_article_at_end():
    from app.services.legal_impact import focus_text
    filler = "".join(f"Điều {i}. Nội dung\n" + "x " * 3000 + "\n" for i in range(1, 12))
    text = filler + "Điều 12. Hiệu lực thi hành\nBãi bỏ Điều 4 Nghị định 320/2025/NĐ-CP."
    out = focus_text(text, limit=12000)
    assert len(out) <= 13000 and "320/2025" in out


def test_grounding_uses_cited_article():
    text = "Điều 1. Ngưỡng\nNgưỡng là 1.500.000.000 đồng.\nĐiều 2. Thời hạn\nThời hạn 15 ngày."
    def ch(v, cc):
        return RuleChange(quy_tac="x", gia_tri_hien_tai="", gia_tri_trong_van_ban=v, can_cu=cc)
    kept = [c["can_cu"] for c in grounded_changes([ch("1.500.000.000", "Điều 1"), ch("15%", "Điều 1"),
                                                   ch("15", "Điều 2")], text)]
    assert kept == ["Điều 1", "Điều 2"]

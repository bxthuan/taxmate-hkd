"""RAG multi-hop: hop sua doi, vong kiem tra du can cu (verify loop), cache. Khong mang, khong Qdrant."""
from datetime import date

from app.services.cache import RetrievalCache, TTLCache, normalize
from app.services.retrieval import (
    LegalRetriever,
    Passage,
    SufficiencyVerdict,
    article_matches,
    merge_candidates,
    parse_amendment,
    select_amendment_hops,
)

IN_EFFECT = (20260101, 99991231)


def P(pid: str, muc: str = "Điều 9. Nội dung", so_hieu: str = "68/2026/NĐ-CP", sua: str | None = None) -> Passage:
    return Passage(pid, so_hieu, "", muc, f"{so_hieu} - {muc} text {pid}", *IN_EFFECT, "", "A", sua)


# ---------- logic thuan ----------

def test_parse_amendment_reference():
    assert parse_amendment("141/2026/NĐ-CP, Điều 1") == ("141/2026/NĐ-CP", 1)
    assert parse_amendment("141/2026/NĐ-CP") == ("141/2026/NĐ-CP", None)
    assert parse_amendment("Luật 09/2026/QH16; Điều 2 khoản 3") == ("Luật 09/2026/QH16", 2)


def test_article_matches_only_exact_article():
    assert article_matches("Điều 1. Sửa đổi, bổ sung (phần 2/3)", 1)
    assert not article_matches("Điều 10. Hiệu lực", 1)
    assert article_matches("Điều 10. Hiệu lực", None)


def test_amendment_hop_adds_amending_article_with_reason_and_dedupes():
    sua = "141/2026/NĐ-CP, Điều 1"
    primary = [P("a", sua=sua), P("b"), P("c", sua=sua)]
    fetched = {"141/2026/NĐ-CP": [P("x2", "Điều 2. Hiệu lực", "141/2026/NĐ-CP"),
                                  P("x1", "Điều 1. Sửa đổi NĐ 68", "141/2026/NĐ-CP"),
                                  P("x1b", "Điều 1. Sửa đổi NĐ 68 (phần 2/2)", "141/2026/NĐ-CP")]}
    hops = select_amendment_hops(primary, fetched)
    assert [h.id for h in hops] == ["x1", "x1b"]          # chi Dieu 1, khong lay Dieu 2
    assert all(h.hop == 2 for h in hops)
    assert hops[0].vi_sao == "văn bản sửa đổi của đoạn [1], [3]"  # mot doan sua doi cho 2 doan goc


def test_amendment_hop_skips_passages_already_retrieved_and_caps_total():
    sua = "141/2026/NĐ-CP, Điều 1"
    already = P("x1", "Điều 1. Sửa đổi", "141/2026/NĐ-CP")
    fetched = {"141/2026/NĐ-CP": [already] + [P(f"y{i}", f"Điều 1. phần {i}", "141/2026/NĐ-CP") for i in range(5)]}
    hops = select_amendment_hops([P("a", sua=sua), already], fetched, per_ref=10, total=3)
    assert "x1" not in [h.id for h in hops] and len(hops) == 3


def test_merge_candidates_keeps_order_and_reports_new():
    merged, fresh = merge_candidates([P("a"), P("b")], [P("b"), P("c"), P("c")])
    assert [p.id for p in merged] == ["a", "b", "c"] and [p.id for p in fresh] == ["c"]


# ---------- cache ----------

def test_ttl_cache_expiry_and_lru_eviction():
    now = [0.0]
    c = TTLCache(maxsize=2, ttl=10, clock=lambda: now[0])
    c.set("a", 1)
    c.set("b", 2)
    assert c.get("a") == 1            # a vua dung -> b la phan tu cu nhat
    c.set("c", 3)
    assert c.get("b") is None and c.get("a") == 1
    now[0] = 11
    assert c.get("a") is None         # het han
    assert c.stats()["hits"] == 2


def test_normalize_key():
    assert normalize("  Thuế   GTGT\n") == "thuế gtgt"
    assert normalize("Thuế GTGT", lower=False) == "Thuế GTGT"


# ---------- search() voi fake ----------

class FakeRouter:
    def __init__(self, rerank_ok: bool = True):
        self.embedded: list[str] = []
        self.rerank_calls = 0
        self.rerank_ok = rerank_ok

    async def embed(self, texts):
        self.embedded += texts
        return [[float(len(t))] for t in texts]

    async def rerank(self, query, docs, top_n):
        self.rerank_calls += 1
        if not self.rerank_ok:
            return None
        return [(i, 1.0 - i / 10) for i in reversed(range(len(docs)))][:top_n]  # dao thu tu RRF


class FakeRewriter:
    def __init__(self, result=("truy vấn viết lại",)):
        self.result, self.calls = result, 0

    async def rewrite(self, q):
        self.calls += 1
        return None if self.result is None else list(self.result)


class FakeVerifier:
    def __init__(self, verdicts):
        self.verdicts, self.calls = list(verdicts), 0

    async def __call__(self, q, passages):
        self.calls += 1
        return self.verdicts.pop(0) if self.verdicts else SufficiencyVerdict(du_can_cu=True, ly_do="đủ")


def make(verdicts=(), rewrite=("truy vấn viết lại",), max_rounds=2, hop=True, rerank_ok=True, amending=None):
    router = FakeRouter(rerank_ok)
    r = LegalRetriever(None, router, "test", rewriter=FakeRewriter(rewrite), verifier=FakeVerifier(verdicts),
                       cache=RetrievalCache(), max_rounds=max_rounds, amendment_hop=hop)
    rounds_seen: list[list[str]] = []

    async def fake_hybrid(queries, vectors, flt, limit):
        rounds_seen.append(list(queries))
        if queries == ["ngưỡng doanh thu 1 tỷ"]:
            return [P("c3"), P("c1")]
        return [P("c1", sua="141/2026/NĐ-CP, Điều 1"), P("c2")]

    async def fake_fetch(so_hieu, vec, in_effect, visible):
        return amending if amending is not None else [P("h1", "Điều 1. Sửa đổi", "141/2026/NĐ-CP")]

    r._hybrid, r._fetch_amending = fake_hybrid, fake_fetch
    return r, router, rounds_seen


async def test_sufficient_after_first_round_runs_one_round():
    r, router, seen = make([SufficiencyVerdict(du_can_cu=True, ly_do="đủ")], hop=False)
    res = await r.search("thuế khoán", date(2026, 6, 1), top_k=2)
    assert len(res["vong_truy_xuat"]) == 1
    assert res["vong_truy_xuat"][0]["kiem_tra"]["du_can_cu"] is True
    assert {"passages", "excluded", "truy_van_viet_lai", "ngay_tra_cuu"} <= res.keys()  # tuong thich nguoc
    assert res["truy_van_viet_lai"] == ["truy vấn viết lại"]


async def test_insufficient_runs_second_round_and_merges():
    r, router, seen = make([SufficiencyVerdict(du_can_cu=False, ly_do="thiếu ngưỡng",
                                               truy_van_bo_sung="ngưỡng doanh thu 1 tỷ")], hop=False)
    res = await r.search("thuế khoán", date(2026, 6, 1), top_k=3)
    vong = res["vong_truy_xuat"]
    assert [v["vong"] for v in vong] == [1, 2]
    assert vong[1] == {"vong": 2, "truy_van": ["ngưỡng doanh thu 1 tỷ"], "so_ung_vien": 2, "ung_vien_moi": 1}
    ids = [p["id"] for p in res["passages"]]
    assert sorted(ids) == ["c1", "c2", "c3"]
    c3 = next(p for p in res["passages"] if p["id"] == "c3")
    assert "vòng 2" in c3["vi_sao"]
    assert r.verifier.calls == 1 and router.rerank_calls == 2   # toi da 2 vong: khong kiem tra lai sau vong 2


async def test_repeated_suggestion_or_verifier_error_stops_loop():
    r, _, _ = make([SufficiencyVerdict(du_can_cu=False, ly_do="x", truy_van_bo_sung="Thuế  khoán")], hop=False)
    res = await r.search("thuế khoán", date(2026, 6, 1))
    assert len(res["vong_truy_xuat"]) == 1  # truy van de xuat trung truy van da hoi

    r, _, _ = make(hop=False)
    r.verifier = None
    res = await r.search("thuế khoán", date(2026, 6, 1))
    assert len(res["vong_truy_xuat"]) == 1 and "kiem_tra" not in res["vong_truy_xuat"][0]

    class Broken:
        async def __call__(self, q, p):
            return None
    r, _, _ = make(hop=False)
    r.verifier = Broken()
    res = await r.search("thuế khoán", date(2026, 6, 1))
    assert res["vong_truy_xuat"][0]["kiem_tra"] == {"loi": True} and res["passages"]


async def test_max_rounds_one_skips_verify():
    r, _, _ = make([SufficiencyVerdict(du_can_cu=False, ly_do="x", truy_van_bo_sung="khác")], max_rounds=1, hop=False)
    await r.search("thuế khoán", date(2026, 6, 1))
    assert r.verifier.calls == 0


async def test_amendment_hop_appended_after_primary():
    r, _, _ = make()
    res = await r.search("ngưỡng chịu thuế", date(2026, 6, 1), top_k=2)
    last = res["passages"][-1]
    assert last["id"] == "h1" and last["hop"] == 2 and last["vi_sao"].startswith("văn bản sửa đổi của đoạn [")
    assert res["metadata"]["so_doan_hop_2"] == 1
    assert all(p["hop"] == 1 for p in res["passages"][:-1])


async def test_amendment_hop_failure_is_ignored():
    r, _, _ = make()

    async def boom(*a):
        raise RuntimeError("qdrant down")
    r._fetch_amending = boom
    res = await r.search("ngưỡng chịu thuế", date(2026, 6, 1), top_k=2)
    assert len(res["passages"]) == 2 and res["metadata"]["so_doan_hop_2"] == 0


async def test_rerank_failure_keeps_rrf_order():
    r, _, _ = make(hop=False, rerank_ok=False)
    res = await r.search("thuế khoán", date(2026, 6, 1), top_k=1)
    assert [p["id"] for p in res["passages"]] == ["c1"]


async def test_cache_hits_on_repeated_query_and_failures_not_cached():
    r, router, _ = make([SufficiencyVerdict(du_can_cu=True, ly_do="đủ")], hop=False)
    first = await r.search("Thuế khoán", date(2026, 6, 1))
    n_embedded, n_rerank = len(router.embedded), router.rerank_calls
    second = await r.search("  thuế   khoán ", date(2026, 6, 1))  # cung khoa sau chuan hoa (rewrite/verify)
    c1, c2 = first["metadata"]["cache"], second["metadata"]["cache"]
    assert c1["rewrite_miss"] == 1 and c2["rewrite_hit"] == 1
    assert c2.get("verify_hit") == 1 and r.verifier.calls == 1
    assert c2.get("rerank_hit") == 1 and router.rerank_calls == n_rerank
    assert c2.get("embedding_hit", 0) >= 1 and len(router.embedded) - n_embedded <= 1  # chi embed truy van goc khac hoa

    r, _, _ = make(rewrite=None, hop=False)
    await r.search("thuế khoán", date(2026, 6, 1))
    await r.search("thuế khoán", date(2026, 6, 1))
    assert r.rewriter.calls == 2  # loi viet lai khong bi cache


async def test_llm_reranker_orders_and_pads():
    from types import SimpleNamespace

    from app.services.retrieval import LLMReranker, RerankPick
    r = LLMReranker.__new__(LLMReranker)

    async def pick(prompt):
        assert "[0]" in prompt and "[3]" in prompt
        return RerankPick(chon=[2, 2, 9, 0])  # trung + ngoai pham vi bi bo
    r.model = SimpleNamespace(ainvoke=pick)
    out = await r("ngưỡng?", ["a", "b", "c", "d"], 3)
    assert [i for i, _ in out] == [2, 0, 1] and out[0][1] > out[-1][1]

    async def boom(prompt):
        raise RuntimeError("x")
    r.model = SimpleNamespace(ainvoke=boom)
    assert await r("q", ["a"], 1) is None  # loi -> caller giu thu tu RRF

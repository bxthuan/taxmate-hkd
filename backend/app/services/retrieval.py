"""RAG cho van ban phap luat: viet lai truy van -> hybrid (dense + BM25, RRF) -> loc hieu luc -> rerank
-> kiem tra du can cu (vong 2 neu thieu) -> hop sua doi (keo dieu khoan cua van ban sua doi).

Diem rieng cua de tai: moi doan van ban co [hieu_luc_tu, hieu_luc_den]. Doan het hieu luc
tai ngay hoi bi loai, va duoc tra ve rieng ("excluded") de giai thich cho nguoi dung.

Multi-hop:
  * Vong truy xuat (verify loop): sau rerank, model re hoi "cac doan nay da du can cu chua? neu chua,
    can truy van bo sung nao?" -> chay them MOT vong voi truy van do, gop ung vien, rerank lai (toi da 2 vong).
  * Hop sua doi: doan co `sua_doi_boi` (vd "141/2026/NĐ-CP, Điều 1") -> lay them doan cua chinh dieu khoan
    sua doi trong van ban sua doi, danh dau hop=2, vi_sao="văn bản sửa đổi của đoạn [n]".
Moi buoc LLM / rerank loi deu giu ket qua truoc do (graceful degradation). Ket qua thanh cong duoc cache.
"""
import logging
import re
import time
import zlib
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date

from pydantic import BaseModel, Field
from qdrant_client import AsyncQdrantClient, models

from app.core.tracing import span
from app.services.cache import CacheCounter, RetrievalCache, normalize
from app.services.llm import LLMFactory, OpenRouterClient

log = logging.getLogger(__name__)
FOREVER = 99991231
CANDIDATES = 15          # ung vien moi vong truoc rerank
MAX_HOP_PER_REF = 2      # so doan lay tu moi dieu khoan sua doi
MAX_HOP_TOTAL = 3        # tong so doan hop 2 them vao ket qua


def date_key(d: date | None) -> int:
    return FOREVER if d is None else d.year * 10000 + d.month * 100 + d.day


class SparseEncoder:
    """BM25 kieu Qdrant: client gui tan suat tu (TF), Qdrant tinh IDF phia server (Modifier.IDF)."""

    _token = re.compile(r"\w+", re.UNICODE)

    def encode(self, text: str) -> models.SparseVector:
        counts = Counter(zlib.crc32(t.encode()) & 0x7FFFFFFF for t in self._token.findall(text.lower()))
        return models.SparseVector(indices=list(counts.keys()), values=[float(v) for v in counts.values()])


class QueryRewrite(BaseModel):
    truy_van: list[str] = Field(description="1-3 truy vấn tìm kiếm tiếng Việt CÓ DẤU, dùng thuật ngữ trong văn bản pháp luật")


class QueryRewriter:
    """Viet lai truy van: them dau tieng Viet, doi sang thuat ngu phap ly (vd 'ty le thue' -> 'tỷ lệ % tính thuế GTGT
    theo phương pháp trực tiếp trên doanh thu'). Loi -> tra ve [] va dung truy van goc (graceful degradation)."""

    PROMPT = ("Viết lại câu hỏi của chủ hộ kinh doanh thành 1-3 truy vấn tìm kiếm trong văn bản pháp luật thuế Việt Nam: "
              "tiếng Việt có dấu đầy đủ, dùng thuật ngữ pháp lý (ví dụ: 'phương pháp tính trực tiếp trên doanh thu', "
              "'hộ, cá nhân kinh doanh', 'doanh thu tính thuế'). Mỗi truy vấn ngắn, không trả lời câu hỏi.\n\nCâu hỏi: ")

    def __init__(self, llm: LLMFactory):
        self.llm = llm
        self.model = llm.chat("router", streaming=False).with_structured_output(QueryRewrite, method="function_calling")

    async def rewrite(self, query: str) -> list[str] | None:
        """None = loi (khong cache); [] = model khong de xuat gi."""
        try:
            r: QueryRewrite = await self.model.ainvoke(self.PROMPT + query)
            return [q.strip() for q in r.truy_van if q.strip()][:3]
        except Exception as exc:
            log.warning("Viết lại truy vấn lỗi, dùng truy vấn gốc: %s", exc)
            return None

    async def __call__(self, query: str) -> list[str]:
        return await self.rewrite(query) or []


class RerankPick(BaseModel):
    chon: list[int] = Field(description="Số thứ tự các đoạn liên quan nhất, xếp từ liên quan nhất trở xuống")


class LLMReranker:
    """Xep hang lai bang LLM re (DeepSeek, vai tro router) thay Cohere rerank.

    Do that 22/11: Cohere rerank ($0,002/luot) chiem ~90% chi phi moi cau hoi; LLM doc 20 doan rut gon ~6-8k token
    ~ $0,0004/luot. Loi -> None (caller giu thu tu RRF)."""

    SNIPPET_CHARS = 450

    def __init__(self, llm: LLMFactory):
        self.model = llm.chat("router", streaming=False).with_structured_output(RerankPick, method="function_calling")

    async def __call__(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        listing = "\n\n".join(f"[{i}] {d[: self.SNIPPET_CHARS]}" for i, d in enumerate(documents))
        prompt = (f"Câu hỏi về thuế hộ kinh doanh: {query}\n\nChọn tối đa {top_n} đoạn văn bản pháp luật trả lời trực "
                  f"tiếp câu hỏi, xếp từ liên quan nhất. Chỉ trả về số thứ tự trong ngoặc vuông.\n\n{listing}")
        try:
            pick: RerankPick = await self.model.ainvoke(prompt)
        except Exception as exc:  # noqa: BLE001
            log.warning("Rerank LLM lỗi, dùng thứ tự RRF: %s", exc)
            return None
        seen, out = set(), []
        for i in pick.chon:
            if 0 <= i < len(documents) and i not in seen:
                seen.add(i)
                out.append(i)
        if not out:
            return None
        for i in range(len(documents)):  # bu cho du top_n theo thu tu RRF neu LLM chon it
            if len(out) >= top_n:
                break
            if i not in seen:
                out.append(i)
        return [(i, round(1 - r / max(len(out), 1), 3)) for r, i in enumerate(out[:top_n])]


class SufficiencyVerdict(BaseModel):
    du_can_cu: bool = Field(description="true nếu các đoạn đã đủ căn cứ pháp lý để trả lời đầy đủ câu hỏi")
    ly_do: str = Field(description="Một câu ngắn: còn thiếu căn cứ gì (hoặc vì sao đã đủ)")
    truy_van_bo_sung: str | None = Field(
        default=None, description="Nếu chưa đủ: MỘT truy vấn tìm kiếm tiếng Việt có dấu, thuật ngữ pháp lý, để tìm phần còn "
                                  "thiếu; null nếu đã đủ")


class RetrievalVerifier:
    """Model re (vai tro router) danh gia: cac doan da du can cu chua? Loi -> None (coi nhu du, khong chay vong 2)."""

    PROMPT = ("Bạn kiểm tra kết quả tìm kiếm văn bản pháp luật thuế cho câu hỏi của chủ hộ kinh doanh.\n"
              "Các đoạn này đã đủ căn cứ trả lời câu hỏi chưa? Nếu chưa, truy vấn bổ sung nào? "
              "Chỉ đề xuất truy vấn khi thật sự thiếu một căn cứ cụ thể (ví dụ: ngưỡng doanh thu, tỷ lệ %, thời hạn, "
              "điều khoản được dẫn chiếu). Không trả lời câu hỏi.\n\nCâu hỏi: {q}\n\nCác đoạn:\n{p}")
    MAX_CHARS = 700

    def __init__(self, llm: LLMFactory):
        self.model = llm.chat("router", streaming=False).with_structured_output(SufficiencyVerdict, method="function_calling")

    async def __call__(self, query: str, passages: list["Passage"]) -> SufficiencyVerdict | None:
        body = "\n\n".join(f"[{i}] {p.so_hieu} - {p.muc}\n{p.text[:self.MAX_CHARS]}" for i, p in enumerate(passages, 1))
        try:
            return await self.model.ainvoke(self.PROMPT.format(q=query, p=body))
        except Exception as exc:
            log.warning("Kiểm tra đủ căn cứ lỗi, bỏ qua vòng 2: %s", exc)
            return None


@dataclass
class Passage:
    id: str
    so_hieu: str
    ten: str
    muc: str
    text: str
    hieu_luc_tu: int
    hieu_luc_den: int
    nguon_url: str
    do_tin_cay: str
    sua_doi_boi: str | None = None
    score: float = 0.0
    hop: int = 1                 # 1 = tim truc tiep; 2 = keo theo quan he sua doi
    vi_sao: str | None = None    # vi sao doan nay co mat (hop 2, vong 2)
    doc_id: str | None = None
    lich_su_sua_doi: list | None = None        # graph sua doi: cac lan sua da hieu luc tai ngay hoi
    sua_doi_sap_hieu_luc: list | None = None   # sua doi chua den ngay hieu luc (khong ap dung)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------- Logic thuan (khong I/O) cho multi-hop: de test ----------

_ARTICLE_NO = re.compile(r"Điều\s+(\d+)", re.IGNORECASE)


def parse_amendment(ref: str) -> tuple[str, int | None]:
    """'141/2026/NĐ-CP, Điều 1' -> ('141/2026/NĐ-CP', 1); '141/2026/NĐ-CP' -> ('141/2026/NĐ-CP', None)."""
    so_hieu = re.split(r"[,;]", ref, maxsplit=1)[0].strip()
    m = _ARTICLE_NO.search(ref[len(so_hieu):])
    return so_hieu, int(m.group(1)) if m else None


def article_matches(muc: str, article: int | None) -> bool:
    return article is None or re.match(rf"\s*Điều\s+{article}\s*[.:]", muc, re.IGNORECASE) is not None


def select_amendment_hops(primary: list[Passage], fetched: dict[str, list[Passage]],
                          per_ref: int = MAX_HOP_PER_REF, total: int = MAX_HOP_TOTAL) -> list[Passage]:
    """Chon doan hop 2. fetched[so_hieu] = doan cua van ban sua doi (da xep theo do lien quan).

    - Chi lay doan dung Dieu duoc dan chieu; bo doan da co trong ket qua chinh.
    - Mot doan sua doi dung cho nhieu doan [n] -> gop vi_sao ("... đoạn [1], [3]").
    """
    seen = {p.id for p in primary}
    out: dict[str, Passage] = {}
    refs: dict[str, list[int]] = {}
    for n, p in enumerate(primary, start=1):
        if not p.sua_doi_boi:
            continue
        so_hieu, article = parse_amendment(p.sua_doi_boi)
        taken = 0
        for c in fetched.get(so_hieu, []):
            if taken >= per_ref:
                break
            if c.id in seen or not article_matches(c.muc, article):
                continue
            if c.id not in out:
                if len(out) >= total:
                    break
                out[c.id] = c
            refs.setdefault(c.id, [])
            if n not in refs[c.id]:
                refs[c.id].append(n)
            taken += 1
    for cid, c in out.items():
        c.hop = 2
        c.vi_sao = "văn bản sửa đổi của đoạn " + ", ".join(f"[{n}]" for n in refs[cid])
    return list(out.values())


def merge_candidates(current: list[Passage], extra: list[Passage]) -> tuple[list[Passage], list[Passage]]:
    """Gop ung vien vong moi vao danh sach cu (bo trung id). Tra ve (danh sach gop, cac ung vien moi)."""
    known = {c.id for c in current}
    fresh: list[Passage] = []
    for c in extra:
        if c.id not in known:
            known.add(c.id)
            fresh.append(c)
    return [*current, *fresh], fresh


def amendment_refs(passages: list[Passage]) -> list[str]:
    """Cac so hieu van ban sua doi can tra cuu (giu thu tu, khong trung)."""
    out: list[str] = []
    for p in passages:
        if p.sua_doi_boi:
            so_hieu = parse_amendment(p.sua_doi_boi)[0]
            if so_hieu and so_hieu not in out:
                out.append(so_hieu)
    return out


# ---------- Retriever ----------

class LegalRetriever:
    def __init__(self, qdrant: AsyncQdrantClient, router: OpenRouterClient, collection: str,
                 rewriter: QueryRewriter | None = None, verifier: RetrievalVerifier | None = None,
                 cache: RetrievalCache | None = None, max_rounds: int | None = None,
                 amendment_hop: bool | None = None):
        from app.core.config import get_settings
        s = get_settings()
        self.q, self.router, self.collection, self.rewriter = qdrant, router, collection, rewriter
        if verifier is None and s.rag_verify_enabled and isinstance(rewriter, QueryRewriter):
            verifier = RetrievalVerifier(rewriter.llm)  # cung LLMFactory voi rewriter
        self.verifier = verifier
        self.cache = cache or RetrievalCache.build(s.rag_cache_maxsize, s.rag_cache_ttl_seconds)
        self.max_rounds = max(1, s.rag_max_rounds if max_rounds is None else max_rounds)
        self.amendment_hop = s.rag_amendment_hop if amendment_hop is None else amendment_hop
        self.rerank_enabled, self.rerank_max_candidates = s.rag_rerank_enabled, s.rag_rerank_max_candidates
        # rerank_mode: llm (mac dinh, re) | cohere (OpenRouter /rerank, dat ~5x) | none
        self.rerank_mode = s.rag_rerank_mode if s.rag_rerank_enabled else "none"
        use_llm = self.rerank_mode == "llm" and isinstance(rewriter, QueryRewriter)
        self.llm_reranker = LLMReranker(rewriter.llm) if use_llm else None
        self.amendments = None  # AmendmentGraph (gan trong container); None = dung payload sua_doi_boi tinh
        self.sparse = SparseEncoder()

    async def ensure_collection(self, dim: int) -> None:
        if await self.q.collection_exists(self.collection):
            return
        await self.q.create_collection(
            self.collection,
            vectors_config={"dense": models.VectorParams(size=dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={"sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        for field, kind in (("hieu_luc_tu", models.PayloadSchemaType.INTEGER),
                            ("hieu_luc_den", models.PayloadSchemaType.INTEGER),
                            ("doc_id", models.PayloadSchemaType.KEYWORD),
                            ("so_hieu", models.PayloadSchemaType.KEYWORD),
                            ("published", models.PayloadSchemaType.BOOL)):
            await self.q.create_payload_index(self.collection, field, kind)

    async def set_published(self, doc_id: str, published: bool) -> None:
        await self.q.set_payload(self.collection, {"published": published}, points=models.Filter(
            must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))]))

    async def delete_doc(self, doc_id: str) -> None:
        if await self.q.collection_exists(self.collection):
            await self.q.delete(self.collection, points_selector=models.Filter(
                must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))]))

    async def upsert(self, chunks: list[dict], batch: int = 16, on_progress=None) -> int:
        vectors = []
        for i in range(0, len(chunks), batch):  # embed theo lo de khong vuot gioi han request
            vectors += await self.router.embed([c["text"] for c in chunks[i:i + batch]])
            if on_progress:
                await on_progress(len(vectors), len(chunks))
        await self.ensure_collection(len(vectors[0]))
        points = [
            models.PointStruct(id=c["id"], payload=c,
                               vector={"dense": v, "sparse": self.sparse.encode(c["text"])})
            for c, v in zip(chunks, vectors, strict=True)
        ]
        await self.q.upsert(self.collection, points=points)
        return len(points)

    # ----- cac buoc co cache -----

    async def _embed(self, texts: list[str], cc: CacheCounter) -> list[list[float]]:
        keys = [normalize(t, lower=False) for t in texts]
        out = [self.cache.embeddings.get(k) for k in keys]
        missing = [i for i, v in enumerate(out) if v is None]
        cc.hit("embedding", len(texts) - len(missing))
        cc.miss("embedding", len(missing))
        if missing:
            fresh = await self.router.embed([texts[i] for i in missing])
            for i, v in zip(missing, fresh, strict=True):
                out[i] = v
                self.cache.embeddings.set(keys[i], v)
        return out

    async def _rewrite(self, query: str, cc: CacheCounter) -> list[str]:
        if not self.rewriter:
            return []
        key = normalize(query)
        cached = self.cache.rewrites.get(key)
        if cached is not None:
            cc.hit("rewrite")
            return list(cached)
        cc.miss("rewrite")
        with span("rag.rewrite", input={"query": query}) as sp:
            result = await self.rewriter.rewrite(query)
            sp.update(output={"truy_van": result, "loi": result is None})
        if result is None:
            return []
        self.cache.rewrites.set(key, list(result))
        return list(result)

    async def _rerank(self, rerank_query: str, candidates: list[Passage], top_k: int,
                      cc: CacheCounter) -> list[Passage]:
        if not candidates:
            return []
        if not self.rerank_enabled or getattr(self, "rerank_mode", "cohere") == "none":  # giu thu tu RRF
            return candidates[:top_k]
        candidates = candidates[: self.rerank_max_candidates]  # RRF da xep: chi gui N doan dau (re hon, nhanh hon)
        key = (normalize(rerank_query), tuple(c.id for c in candidates), top_k)
        ranked = self.cache.rerank.get(key)
        if ranked is not None:
            cc.hit("rerank")
        else:
            cc.miss("rerank")
            with span("rag.rerank", input={"query": rerank_query, "so_ung_vien": len(candidates)}) as sp:
                reranker = getattr(self, "llm_reranker", None) or self.router.rerank
                ranked = await reranker(rerank_query, [c.text for c in candidates], top_k)
                sp.update(output={"thanh_cong": ranked is not None})
            if ranked:
                self.cache.rerank.set(key, ranked)
        # Rerank loi -> giu thu tu RRF (graceful degradation)
        return [_with_score(candidates[i], s) for i, s in ranked] if ranked else candidates[:top_k]

    async def _verify(self, query: str, passages: list[Passage], cc: CacheCounter) -> SufficiencyVerdict | None:
        key = (normalize(query), tuple(p.id for p in passages))
        cached = self.cache.verify.get(key)
        if cached is not None:
            cc.hit("verify")
            return cached
        cc.miss("verify")
        with span("rag.verify", input={"query": query, "doan": [p.id for p in passages]}) as sp:
            verdict = await self.verifier(query, passages)
            sp.update(output=verdict.model_dump() if verdict else {"loi": True})
        if verdict is not None:
            self.cache.verify.set(key, verdict)
        return verdict

    # ----- truy van Qdrant -----

    def _filters(self, at: date, include_doc: str | None) -> tuple[int, list, list]:
        d = date_key(at)
        visible = [models.FieldCondition(key="published", match=models.MatchValue(value=True))]
        if include_doc:
            visible.append(models.FieldCondition(key="doc_id", match=models.MatchValue(value=include_doc)))
        in_effect = [models.FieldCondition(key="hieu_luc_tu", range=models.Range(lte=d)),
                     models.FieldCondition(key="hieu_luc_den", range=models.Range(gte=d))]
        return d, in_effect, visible

    async def _hybrid(self, queries: list[str], vectors: list[list[float]], flt: models.Filter | None,
                      limit: int) -> list[Passage]:
        # Multi-query hybrid: moi truy van (goc + viet lai) tim ca dense va BM25, gop tat ca bang RRF
        prefetch = [p for q, v in zip(queries, vectors, strict=True) for p in (
            models.Prefetch(query=v, using="dense", limit=20, filter=flt),
            models.Prefetch(query=self.sparse.encode(q), using="sparse", limit=20, filter=flt))]
        res = await self.q.query_points(self.collection, prefetch=prefetch,
                                        query=models.FusionQuery(fusion=models.Fusion.RRF), limit=limit,
                                        with_payload=True)
        return [_to_passage(p) for p in res.points]

    async def _retrieve_round(self, round_no: int, queries: list[str], flt: models.Filter,
                              cc: CacheCounter) -> tuple[list[Passage], list[list[float]]]:
        with span("rag.hybrid", input={"vong": round_no, "truy_van": queries}) as sp:
            vectors = await self._embed(queries, cc)
            found = await self._hybrid(queries, vectors, flt, CANDIDATES)
            sp.update(output={"so_ung_vien": len(found)})
        return found, vectors

    async def _fetch_amending(self, so_hieu: str, query_vec: list[float], in_effect: list,
                              visible: list) -> list[Passage]:
        """Doan cua van ban sua doi (con hieu luc, da duyet), xep theo do gan voi cau hoi."""
        flt = models.Filter(must=[models.FieldCondition(key="so_hieu", match=models.MatchValue(value=so_hieu)),
                                  *in_effect], should=visible)
        res = await self.q.query_points(self.collection, query=query_vec, using="dense", query_filter=flt,
                                        limit=30, with_payload=True)
        return [_to_passage(p) for p in res.points]

    async def _amendment_hop(self, query_vec: list[float], passages: list[Passage], in_effect: list,
                             visible: list) -> list[Passage]:
        refs = amendment_refs(passages)
        if not refs:
            return []
        with span("rag.amendment_hop", input={"van_ban_sua_doi": refs}) as sp:
            try:
                fetched = {r: await self._fetch_amending(r, query_vec, in_effect, visible) for r in refs}
            except Exception as exc:  # hop 2 la phan bo sung: loi thi bo qua, khong hong ket qua chinh
                log.warning("Hop sửa đổi lỗi: %s", exc)
                sp.update(output={"loi": str(exc)[:200]})
                return []
            hops = select_amendment_hops(passages, fetched)
            sp.update(output={"doan_hop_2": [h.id for h in hops]})
        return hops

    def annotate_amendments(self, passages: list[Passage], at: date) -> None:
        """Tra graph sua doi TAI NGAY HOI cho tung doan: sua_doi_boi = lan sua moi nhat da hieu luc (buoc multi-hop
        dung no), kem lich su sua doi va sua doi sap hieu luc. Khong co graph -> giu payload tinh trong Qdrant."""
        if self.amendments is None:
            return
        with span("rag.amendment_graph", input={"at": at.isoformat(), "doan": [p.id for p in passages]}) as sp:
            found = []
            for p in passages:
                m = _ARTICLE_NO.match(p.muc.strip())
                done, upcoming = self.amendments.lookup(p.so_hieu, int(m.group(1)) if m else None, at)
                p.sua_doi_boi = done[-1].ref if done else None
                p.lich_su_sua_doi = [e.to_dict() for e in done] or None
                p.sua_doi_sap_hieu_luc = [e.to_dict() for e in upcoming] or None
                if done or upcoming:
                    found.append({"doan": p.muc, "sua_boi": [e.van_ban_sua for e in done],
                                  "sap_hieu_luc": [e.van_ban_sua for e in upcoming]})
            sp.update(output={"so_canh_graph": len(self.amendments.edges), "doan_bi_sua": found})

    async def search(self, query: str, at: date, top_k: int = 4, include_doc: str | None = None,
                     verify: bool = True, hops: bool = True) -> dict:
        """Chi tim trong van ban da duyet (published); include_doc cho phep them van ban nhap (dung khi eval)."""
        t0, cc = time.perf_counter(), CacheCounter()
        with span("rag.search", as_type="retriever",
                  input={"query": query, "at": at.isoformat(), "top_k": top_k}) as root:
            rewrites = await self._rewrite(query, cc)
            queries = [query, *rewrites]
            d, in_effect, visible = self._filters(at, include_doc)
            in_effect_flt = models.Filter(must=in_effect, should=visible)
            rerank_query = f"{query}\n{rewrites[0]}" if rewrites else query

            candidates, vectors = await self._retrieve_round(1, queries, in_effect_flt, cc)
            passages = await self._rerank(rerank_query, candidates, top_k, cc)
            rounds: list[dict] = [{"vong": 1, "truy_van": queries, "so_ung_vien": len(candidates)}]
            passages, candidates = await self._verify_loop(query, rerank_query, top_k, in_effect_flt, queries,
                                                           candidates, passages, rounds, cc,
                                                           enabled=verify and self.verifier is not None)

            self.annotate_amendments(passages, at)
            hop_passages = (await self._amendment_hop(vectors[0], passages, in_effect, visible)
                            if hops and self.amendment_hop else [])

            # Doan lien quan nhung KHONG con hieu luc tai ngay hoi -> bao la "da loai"
            unfiltered = await self._hybrid(queries, vectors, models.Filter(should=visible), 8)
            excluded = [p for p in unfiltered if not (p.hieu_luc_tu <= d <= p.hieu_luc_den)][:3]
            final = [*passages, *hop_passages]
            meta = {"so_vong": len(rounds), "so_doan_hop_2": len(hop_passages), "cache": cc.as_dict(),
                    "thoi_gian_ms": round((time.perf_counter() - t0) * 1000)}
            root.update(output={"passages": [p.id for p in final], "excluded": [p.id for p in excluded], **meta})
        return {"ngay_tra_cuu": at.isoformat(), "truy_van_viet_lai": rewrites,
                "passages": [p.to_dict() for p in final], "excluded": [p.to_dict() for p in excluded],
                "vong_truy_xuat": rounds, "metadata": meta}

    async def _verify_loop(self, query: str, rerank_query: str, top_k: int, flt: models.Filter,
                           queries: list[str], candidates: list[Passage], passages: list[Passage],
                           rounds: list[dict], cc: CacheCounter, enabled: bool) -> tuple[list[Passage], list[Passage]]:
        """Vong 2..max_rounds: chi chay khi model kiem tra noi CHUA du va de xuat truy van MOI."""
        asked = {normalize(q) for q in queries}
        for round_no in range(2, self.max_rounds + 1):
            if not enabled or not passages:
                break
            verdict = await self._verify(query, passages, cc)
            if verdict is None:
                rounds[-1]["kiem_tra"] = {"loi": True}
                break
            extra = (verdict.truy_van_bo_sung or "").strip()
            rounds[-1]["kiem_tra"] = {"du_can_cu": verdict.du_can_cu, "ly_do": verdict.ly_do,
                                      "truy_van_bo_sung": extra or None}
            if verdict.du_can_cu or not extra or normalize(extra) in asked:
                break
            asked.add(normalize(extra))
            found, _ = await self._retrieve_round(round_no, [extra], flt, cc)
            candidates, fresh = merge_candidates(candidates, found)
            rounds.append({"vong": round_no, "truy_van": [extra], "so_ung_vien": len(found), "ung_vien_moi": len(fresh)})
            if not fresh:
                break
            for c in fresh:
                c.vi_sao = f"tìm thêm ở vòng {round_no}: “{extra}”"
            passages = await self._rerank(rerank_query, candidates, top_k, cc)
        return passages, candidates


def _to_passage(point) -> Passage:
    p = point.payload
    return Passage(p["id"], p["so_hieu"], p["ten"], p["muc"], p["text"], p["hieu_luc_tu"], p["hieu_luc_den"],
                   p.get("nguon_url", ""), p.get("do_tin_cay", "B"), p.get("sua_doi_boi"), float(point.score or 0),
                   doc_id=p.get("doc_id"))


def _with_score(p: Passage, score: float) -> Passage:
    p.score = round(score, 3)
    return p

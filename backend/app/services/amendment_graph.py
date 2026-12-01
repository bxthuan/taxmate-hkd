"""Graph sua doi van ban (y tuong SAT-Graph RAG: tach Dieu luat khoi cac lan sua theo ngay).

    Nut  : (van ban, Dieu)
    Canh : su kien "Dieu X cua A bi sua boi B (Dieu Y), hieu luc tu ngay D"  -> bang `legal_amendments`

Nguon canh (tu dong, khong nhap tay):
    - he_thong : khai bao `sua_doi` trong data/legal/sources.yaml, dong bo moi lan khoi dong
    - upload   : buoc "Phan tich anh huong" cua pipeline upload (LLM doc van ban moi), gan khi van ban duoc nap,
                 tu go khi van ban bi xoa / xu ly lai (ON DELETE CASCADE + remove_upload)

Luc truy xuat: moi doan tim duoc tra graph TAI NGAY HOI -> sua doi da hieu luc (keo doan van ban sua doi, gan lich
su sua doi cho agent) va sua doi sap hieu luc (chi ghi chu, khong ap dung). Graph nho -> giu trong bo nho, nap lai
sau moi lan ghi.
"""
import uuid
from dataclasses import asdict, dataclass
from datetime import date

from sqlalchemy import delete, select

from app.db.models import LegalAmendment
from app.db.session import unit_of_work
from app.services.legal_impact import ref_keys


@dataclass(frozen=True)
class Edge:
    van_ban_bi_sua: str
    dieu: int | None
    van_ban_sua: str
    dieu_sua: int | None
    hieu_luc_tu: date
    noi_dung: str
    nguon: str

    def to_dict(self) -> dict:
        return {**asdict(self), "hieu_luc_tu": self.hieu_luc_tu.isoformat()}

    @property
    def ref(self) -> str:
        """Dang 'so hieu, Dieu n' ma buoc multi-hop dang dung (parse_amendment)."""
        return f"{self.van_ban_sua}, Điều {self.dieu_sua}" if self.dieu_sua else self.van_ban_sua


def _parse_ref(ref: str) -> tuple[str, int | None]:
    from app.services.retrieval import parse_amendment
    return parse_amendment(ref)


def manifest_edges(manifest: list[dict]) -> list[Edge]:
    """Canh tu sources.yaml. Ngay hieu luc = ngay hieu luc cua van ban sua doi (neu co trong kho)."""
    by_key = {}
    for d in manifest:
        for k in ref_keys(d["so_hieu"]):
            by_key.setdefault(k, d)
    out = []
    for d in manifest:
        for a in d.get("sua_doi", []):
            boi, dieu_sua = _parse_ref(a["boi"])
            src = next((by_key[k] for k in ref_keys(boi) if k in by_key), None)
            start = _as_date((src or d).get("hieu_luc_tu"))
            for n in a.get("dieu") or [None]:
                out.append(Edge(d["so_hieu"], n, boi, dieu_sua, start, a.get("noi_dung", ""), "he_thong"))
    return out


def _as_date(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


class AmendmentGraph:
    def __init__(self, sessions):
        self.sessions = sessions
        self.edges: list[Edge] = []

    # ----- doc -----
    def lookup(self, so_hieu: str, article: int | None, at: date) -> tuple[list[Edge], list[Edge]]:
        """(da hieu luc tai `at`, moi nhat cuoi; sap hieu luc). Khop so hieu theo ref_keys (vd '68/2026')."""
        keys = ref_keys(so_hieu)
        if not keys:
            return [], []
        hits = [e for e in self.edges if keys & ref_keys(e.van_ban_bi_sua) and (e.dieu is None or e.dieu == article)]
        hits.sort(key=lambda e: e.hieu_luc_tu)
        return [e for e in hits if e.hieu_luc_tu <= at], [e for e in hits if e.hieu_luc_tu > at]

    def all(self) -> list[dict]:
        return [e.to_dict() for e in sorted(self.edges, key=lambda e: (e.van_ban_bi_sua, e.dieu or 0, e.hieu_luc_tu))]

    # ----- ghi -----
    async def reload(self) -> None:
        async with unit_of_work(self.sessions) as s:
            rows = (await s.scalars(select(LegalAmendment))).all()
        self.edges = [Edge(r.van_ban_bi_sua, r.dieu, r.van_ban_sua, r.dieu_sua, r.hieu_luc_tu, r.noi_dung, r.nguon)
                      for r in rows]

    async def sync_manifest(self, manifest: list[dict]) -> int:
        """Thay toan bo canh he_thong bang khai bao hien tai cua sources.yaml (idempotent)."""
        edges = manifest_edges(manifest)
        async with unit_of_work(self.sessions) as s:
            await s.execute(delete(LegalAmendment).where(LegalAmendment.nguon == "he_thong"))
            s.add_all([LegalAmendment(**{k: v for k, v in asdict(e).items()}) for e in edges])
        await self.reload()
        return len(edges)

    async def add_upload(self, doc_id: uuid.UUID, new_so_hieu: str, start: date, targets: list[dict]) -> int:
        """targets: [{"so_hieu": "68/2026/NĐ-CP", "dieu": [3, 4]}] tu buoc phan tich anh huong."""
        await self.remove_upload(doc_id, reload=False)
        def ok(n) -> bool:
            return n is None or (isinstance(n, int) and 0 < n < 1000)
        rows = [LegalAmendment(van_ban_bi_sua=str(t["so_hieu"]).strip()[:120], dieu=n, van_ban_sua=new_so_hieu[:120],
                               dieu_sua=None,
                               hieu_luc_tu=start, noi_dung=f"Sửa đổi bởi {new_so_hieu} (tự nhận diện khi upload).",
                               nguon="upload", upload_doc_id=doc_id)
                for t in targets if t.get("so_hieu") for n in (t.get("dieu") or [None]) if ok(n)]
        async with unit_of_work(self.sessions) as s:
            s.add_all(rows)
        await self.reload()
        return len(rows)

    async def remove_upload(self, doc_id: uuid.UUID, reload: bool = True) -> None:
        async with unit_of_work(self.sessions) as s:
            await s.execute(delete(LegalAmendment).where(LegalAmendment.upload_doc_id == doc_id))
        if reload:
            await self.reload()

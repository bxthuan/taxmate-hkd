"""Kho van ban phap luat: manifest (sources.yaml) + toan van OCR (text/<id>.md) -> chunk theo Dieu.

Chunking theo ranh gioi phap ly: moi "Dieu N." la mot chunk; Dieu qua dai thi tach theo khoan nhung
van giu tieu de Dieu. Dieu da bi van ban khac sua doi duoc gan ghi chu sua doi ngay trong chunk.
"""
import re
import uuid
from datetime import date
from pathlib import Path

import yaml

from app.services.retrieval import date_key

LEGAL_DIR = Path(__file__).resolve().parents[2] / "data" / "legal"
MAX_CHARS = 1200  # ~300-400 token: doan ngan giu nghia ro hon cho embedding (thu nghiem 2500 -> truot Dieu 12 GTGT)
_ARTICLE = re.compile(r"^[#*\s]*(Điều\s+(\d+)\s*[.:]\s*.*?)[*\s]*$", re.MULTILINE)
_APPENDIX = re.compile(r"^[#*\s]*((?:PHỤ LỤC|Phụ lục)\b.*?)[*\s]*$", re.MULTILINE)
_CLAUSE = re.compile(r"^\s*\d+\.\s", re.MULTILINE)
_PARAGRAPH = re.compile(r"\n\s*\n")
_TAIL = re.compile(r"^[#*\s]*Nơi nhận\s*:", re.MULTILINE)


def load_manifest(folder: Path = LEGAL_DIR) -> list[dict]:
    return yaml.safe_load((folder / "sources.yaml").read_text(encoding="utf-8"))


def load_text(doc_id: str, folder: Path = LEGAL_DIR) -> str | None:
    path = folder / "text" / f"{doc_id}.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def split_articles(text: str) -> list[tuple[str, int | None, str]]:
    """Tach van ban thanh [(tieu_de, so_dieu, noi_dung)]. Phan truoc Dieu 1 la 'Phần mở đầu'."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # bo anh chen trong OCR
    tail = _TAIL.search(text)
    marks = sorted([(m.start(), m.group(1).strip(), int(m.group(2))) for m in _ARTICLE.finditer(text)]
                   + [(m.start(), m.group(1).strip(), None) for m in _APPENDIX.finditer(text)])
    if not marks:  # tai lieu khong chia theo Dieu (vd de cuong gioi thieu luat): mot phan, tach theo do dai
        return [("Nội dung", None, text.strip())] if text.strip() else []
    parts = []
    if marks[0][0] > 0:
        parts.append(("Phần mở đầu", None, text[: marks[0][0]]))
    for i, (start, title, num) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        if tail and start < tail.start() < end and num is not None:
            end = tail.start()  # cat phan "Noi nhan" o cuoi van ban
        body = text[start:end].split("\n", 1)[1] if "\n" in text[start:end] else ""
        parts.append((title, num, body))
    return [(t, n, b.strip()) for t, n, b in parts if b.strip()]


def _pieces(body: str) -> list[str]:
    """Dieu dai qua MAX_CHARS -> gop cac khoan thanh cac phan <= MAX_CHARS."""
    if len(body) <= MAX_CHARS:
        return [body]
    # Tach theo khoan "1. ", "2. "...; khong co khoan thi tach theo doan van (dong trong)
    starts = [m.start() for m in _CLAUSE.finditer(body)] or [m.end() for m in _PARAGRAPH.finditer(body)]
    clauses = [body[a:b] for a, b in zip([0, *starts], [*starts, len(body)], strict=False) if body[a:b].strip()]
    out, cur = [], ""
    for c in clauses:
        if cur and len(cur) + len(c) > MAX_CHARS:
            out.append(cur)
            cur = ""
        cur += c
    return [*out, cur] if cur else out


def to_chunks(src: dict, text: str, published: bool = True) -> list[dict]:
    amend = {d: a for a in src.get("sua_doi", []) for d in a["dieu"]}
    chunks = []
    for title, num, body in split_articles(text):
        note = f"[Sửa đổi bởi {amend[num]['boi']}: {amend[num]['noi_dung']}]\n" if num in amend else ""
        pieces = _pieces(body)
        for i, piece in enumerate(pieces):
            muc = title if len(pieces) == 1 else f"{title} (phần {i + 1}/{len(pieces)})"
            chunks.append({
                "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{src['id']}#{muc}")),
                "doc_id": src["id"], "so_hieu": src["so_hieu"], "ten": src["ten"], "muc": muc,
                "text": f"{src['so_hieu']} - {muc}\n{note}{piece.strip()}",
                "hieu_luc_tu": date_key(_d(src["hieu_luc_tu"])), "hieu_luc_den": date_key(_d(src.get("hieu_luc_den"))),
                "nguon_url": src["url"], "do_tin_cay": src.get("do_tin_cay", "B"),
                "sua_doi_boi": amend[num]["boi"] if num in amend else None, "published": published,
            })
    return chunks


def load_all_chunks() -> tuple[list[dict], list[str]]:
    """Tra ve (chunks, cac id con thieu file text)."""
    chunks, missing = [], []
    for src in load_manifest():
        text = load_text(src["id"])
        if text is None:
            missing.append(src["id"])
        else:
            chunks += to_chunks(src, text)
    return chunks, missing


def catalog() -> list[dict]:
    """Danh muc cho man hinh Kho van ban."""
    out = []
    for src in load_manifest():
        text = load_text(src["id"])
        out.append({k: src.get(k) for k in ("id", "so_hieu", "ten", "loai", "ngay_ban_hanh", "hieu_luc_tu",
                                            "hieu_luc_den", "url", "nguon", "do_tin_cay")}
                   | {"so_doan": len(to_chunks(src, text)) if text else 0, "da_ocr": text is not None,
                      "sua_doi": [a["boi"] for a in src.get("sua_doi", [])]})
    return out


def _d(v) -> date | None:
    return v if isinstance(v, date) or v is None else date.fromisoformat(str(v))

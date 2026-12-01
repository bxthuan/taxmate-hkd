"""Tai van ban goc (PDF) theo data/legal/sources.yaml va OCR thanh text.

Chay: docker compose exec api python -m scripts.fetch_legal [--only nd-68-2026] [--force]
Ket qua: data/legal/raw/<id>.pdf (ban goc de doi chieu), data/legal/text/<id>.md (text OCR).
"""
import argparse
import asyncio
import hashlib

import httpx

from app.core.config import get_settings
from app.services.legal_docs import LEGAL_DIR, load_manifest
from app.services.llm import OpenRouterClient

RAW, TEXT = LEGAL_DIR / "raw", LEGAL_DIR / "text"


async def fetch_one(src: dict, router: OpenRouterClient, force: bool) -> None:
    pdf_path, txt_path = RAW / f"{src['id']}.pdf", TEXT / f"{src['id']}.md"
    if txt_path.exists() and not force:
        print(f"[bỏ qua] {src['id']}: đã có text (dùng --force để làm lại)")
        return
    async with httpx.AsyncClient(follow_redirects=True, timeout=120,
                                 headers={"User-Agent": "Mozilla/5.0 TaxMate-HKD legal fetcher"}) as http:
        r = await http.get(src["url"])
        r.raise_for_status()
    pdf_path.write_bytes(r.content)
    text = await router.ocr_pdf(r.content, pdf_path.name)
    header = (f"<!-- nguồn: {src['url']}\n     sha256: {hashlib.sha256(r.content).hexdigest()}\n"
              f"     OCR: OpenRouter file-parser (mistral-ocr) -->\n\n")
    txt_path.write_text(header + text, encoding="utf-8")
    print(f"[xong] {src['id']}: {len(r.content) // 1024} KB PDF -> {len(text)} ký tự")


async def main(only: str | None, force: bool) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    TEXT.mkdir(parents=True, exist_ok=True)
    router = OpenRouterClient(get_settings())
    try:
        for src in load_manifest():
            if not only or src["id"] == only:
                await fetch_one(src, router, force)
    finally:
        await router.aclose()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--only")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    asyncio.run(main(a.only, a.force))

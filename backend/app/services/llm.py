"""Adapter cho OpenRouter: chat model (LangChain), embedding va rerank (HTTP).

Factory pattern: noi khac chi xin model theo VAI TRO ("main", "router", "vision"),
khong biet ten model cu the -> doi model chi can sua .env.
"""
import logging
from typing import Literal

import httpx
from langchain_openai import ChatOpenAI

from app.core.config import Settings

log = logging.getLogger(__name__)
Role = Literal["main", "router", "vision"]


class LLMFactory:
    def __init__(self, s: Settings):
        self.s = s

    def chat(self, role: Role = "main", streaming: bool = True, temperature: float = 0,
             model: str | None = None) -> ChatOpenAI:
        """model: ghi de model mac dinh cua vai tro."""
        model = model or {"main": self.s.model_main, "router": self.s.model_router, "vision": self.s.model_vision}[role]
        return ChatOpenAI(
            model=model,
            api_key=self.s.openrouter_api_key,
            base_url=self.s.openrouter_base_url,
            temperature=temperature,
            streaming=streaming,
            stream_usage=True,
            timeout=60,
            max_retries=2,
            # OpenRouter tu chuyen sang model du phong khi model chinh loi / qua tai; chon nha cung cap RE NHAT co tran gia
            extra_body=routing_body(self.s, [model, *self.s.model_fallbacks]),
            default_headers={"X-Title": "TaxMate HKD"},
        )


def routing_body(s: Settings, models: list[str]) -> dict:
    """Tham so dinh tuyen OpenRouter cho moi loi goi LLM.

    Do that 22/11 (Activity OpenRouter): DeepSeek V4.1 Flash co 36 nha cung cap, gia $0,05-1,5 (vao) / $0,2-6 (ra) moi
    trieu token; khong chi dinh thi OpenRouter can bang tai sang ca nha cung cap dat -> chi phi thuc gap nhieu lan gia
    niem yet. provider.sort=price: thu re truoc; provider.max_price: tran cung (dat hon -> khong dung);
    provider.quantizations: chi nhan fp8 tro len.
    reasoning.effort=none (tuy chon): tat token suy nghi (van tinh tien du bi an)."""
    body: dict = {"models": models, "provider": {"sort": "price", "allow_fallbacks": True}}
    if s.llm_max_price_prompt > 0 and s.llm_max_price_completion > 0:
        body["provider"]["max_price"] = {"prompt": s.llm_max_price_prompt, "completion": s.llm_max_price_completion}
    if s.llm_quantizations:  # chi nha cung cap chay dung do chinh xac (khong ban nen fp4)
        body["provider"]["quantizations"] = list(s.llm_quantizations)
    if s.llm_reasoning_effort:
        body["reasoning"] = {"effort": s.llm_reasoning_effort}
    return body


class OpenRouterClient:
    """Goi API embedding va rerank cua OpenRouter (tuong thich OpenAI / Cohere)."""

    def __init__(self, s: Settings):
        self.s = s
        self.http = httpx.AsyncClient(
            base_url=s.openrouter_base_url, timeout=60,
            headers={"Authorization": f"Bearer {s.openrouter_api_key}", "X-Title": "TaxMate HKD"},
        )
        # Dem loi goi khong qua LLM (rerank, embedding, OCR) + chi phi OpenRouter bao ve (usage.cost neu co):
        # de admin thay tien di dau (truoc day chi do duoc token LLM).
        self.usage: dict[str, dict] = {}

    def _count(self, kind: str, body: dict | None = None, n_items: int = 0) -> None:
        u = self.usage.setdefault(kind, {"so_lan": 0, "so_muc": 0, "chi_phi_usd": 0.0})
        u["so_lan"] += 1
        u["so_muc"] += n_items
        cost = ((body or {}).get("usage") or {}).get("cost")
        if isinstance(cost, int | float):
            u["chi_phi_usd"] = round(u["chi_phi_usd"] + cost, 6)
        log.info("OpenRouter %s: %d mục, usage=%s", kind, n_items, (body or {}).get("usage"))

    async def embed(self, texts: list[str]) -> list[list[float]]:
        r = await self.http.post("/embeddings", json={"model": self.s.model_embedding, "input": texts})
        r.raise_for_status()
        body = r.json()
        self._count("embedding", body, len(texts))
        return [d["embedding"] for d in sorted(body["data"], key=lambda d: d["index"])]

    async def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        """Tra ve [(index, score)]; None neu rerank loi (caller giu thu tu cu = graceful degradation)."""
        try:
            r = await self.http.post("/rerank", json={"model": self.s.model_rerank, "query": query,
                                                      "documents": documents, "top_n": top_n})
            r.raise_for_status()
            body = r.json()
            self._count("rerank", body, len(documents))
            return [(x["index"], x["relevance_score"]) for x in body["results"]]
        except httpx.HTTPError as exc:
            log.warning("Rerank lỗi, dùng thứ tự RRF: %s", exc)
            return None

    async def ocr_pdf(self, pdf: bytes, filename: str) -> str:
        """OCR PDF (ke ca ban scan) bang plugin file-parser engine mistral-ocr cua OpenRouter.

        Lay van ban tho tu `annotations` (ket qua parser), khong de LLM chep lai -> tranh bia noi dung.
        """
        import base64
        data_url = "data:application/pdf;base64," + base64.b64encode(pdf).decode()
        body = {"model": self.s.model_vision,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": "Trả lời đúng một từ: OK"},
                    {"type": "file", "file": {"filename": filename, "file_data": data_url}}]}],
                "plugins": [{"id": "file-parser", "pdf": {"engine": "mistral-ocr"}}],
                **{k: v for k, v in routing_body(self.s, [self.s.model_vision]).items() if k != "models"}}
        r = await self.http.post("/chat/completions", json=body, timeout=600)
        r.raise_for_status()
        parts = []
        for ann in r.json()["choices"][0]["message"].get("annotations") or []:
            for c in ann.get("file", {}).get("content", []):
                if c.get("type") == "text":
                    parts.append(c["text"])
        if not parts:
            raise RuntimeError(f"OCR không trả về nội dung cho {filename}")
        return "\n".join(parts)

    async def aclose(self) -> None:
        await self.http.aclose()

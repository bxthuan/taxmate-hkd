"""Composition root (Dependency Injection container).

Moi doi tuong dung chung (engine DB, Qdrant, OpenRouter, quy tac thue) duoc tao MOT LAN o day khi app khoi dong.
Cac lop khac nhan phu thuoc qua constructor -> de test, de thay.
"""
from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_engine, create_session_factory, create_tables
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry
from app.services.llm import LLMFactory, OpenRouterClient
from app.services.retrieval import LegalRetriever, QueryRewriter


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    rules: RuleRegistry
    llm: LLMFactory
    openrouter: OpenRouterClient
    retriever: LegalRetriever
    budget: object = None  # BudgetMonitor: han muc chi tieu AI theo ngay (OpenRouter)
    amendments: object = None  # AmendmentGraph: graph sua doi van ban (bang legal_amendments)

    async def aclose(self) -> None:
        await self.openrouter.aclose()
        await self.engine.dispose()


_container: Container | None = None


def get_container() -> Container:
    if _container is None:
        raise RuntimeError("Container chưa được khởi tạo")
    return _container


async def build_container() -> Container:
    global _container
    s = get_settings()
    engine = create_engine(s.sqlalchemy_url)
    await create_tables(engine)
    openrouter = OpenRouterClient(s)
    llm = LLMFactory(s)
    c = Container(
        settings=s, engine=engine, sessions=create_session_factory(engine),
        rules=RuleRegistry.from_yaml(DEFAULT_RULES_PATH), llm=llm, openrouter=openrouter,
        retriever=LegalRetriever(AsyncQdrantClient(url=s.qdrant_url), openrouter, s.qdrant_collection,
                                 rewriter=QueryRewriter(llm)),
    )
    from app.services.budget import BudgetMonitor
    c.budget = BudgetMonitor(openrouter)
    await _amendment_graph(c)
    _container = c
    return c


async def _amendment_graph(c: Container) -> None:
    """Dong bo canh he thong tu sources.yaml + nap canh upload; loi thi chay tiep voi payload tinh (log canh bao)."""
    import logging

    from app.services.amendment_graph import AmendmentGraph
    from app.services.legal_docs import load_manifest
    graph = AmendmentGraph(c.sessions)
    try:
        await graph.sync_manifest(load_manifest())
        c.amendments = c.retriever.amendments = graph
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Không nạp được graph sửa đổi")

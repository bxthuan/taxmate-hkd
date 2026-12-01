"""Cau hinh tap trung (12-factor): moi gia tri doc tu bien moi truong / file .env."""
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WEAK_SECRETS = {"change-me", "change-me-too", "", "secret", "changeme"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Ha tang (container)
    database_url: str = "postgresql://taxmate:taxmate@postgres:5432/taxmate"
    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "legal_chunks"

    # OpenRouter: mot gateway cho chat, vision, embedding, rerank
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    model_main: str = "deepseek/deepseek-v4.1-flash"
    model_router: str = "deepseek/deepseek-v4.1-flash"
    model_vision: str = "deepseek/deepseek-v4.1-flash"
    # Du phong toan DeepSeek (23/11): 4.1 Flash ban 1017 (co tool + doc anh), roi V4 Flash (chi van ban, tool)
    model_fallbacks: list[str] = ["deepseek/deepseek-v4.1-flash-1017", "deepseek/deepseek-v4-flash"]
    model_embedding: str = "baai/bge-m3"
    model_rerank: str = "cohere/rerank-4-fast"
    # Gia USD / 1 trieu token cua model chinh, dung de uoc tinh chi phi moi luot
    price_input_per_mtok: float = 0.05
    price_output_per_mtok: float = 0.199

    # Bao mat
    jwt_secret: str = "change-me"
    jwt_expire_minutes: int = 720

    # RAG multi-hop + cache trong tien trinh
    rag_verify_enabled: bool = True     # model re kiem tra "du can cu chua?" -> vong truy xuat thu 2
    rag_max_rounds: int = 2             # tong so vong truy xuat toi da
    rag_amendment_hop: bool = True      # keo dieu khoan cua van ban sua doi (hop 2)
    rag_cache_maxsize: int = 512
    rag_cache_ttl_seconds: float = 3600

    # Hang doi job nen (Postgres, SELECT ... FOR UPDATE SKIP LOCKED). job_workers = 0 -> khong chay worker.
    # Kho file chung tu cua cac ho (moi ho mot thu muc con, xem app/services/receipts.py)
    receipts_dir: str = "/app/receipts"
    receipts_max_mb: int = 10      # moi file
    receipts_quota_mb: int = 500   # tong dung luong moi ho

    job_workers: int = 2
    job_poll_seconds: float = 2.0
    job_max_attempts: int = 3
    job_stale_seconds: int = 300        # job "running" khong heartbeat qua lau -> tra ve hang doi
    job_heartbeat_seconds: int = 30

    # Gioi han tan suat API (token bucket theo user, trong tien trinh)
    rate_limit_uploads_per_minute: int = 10
    rate_limit_login_per_minute: int = 10  # moi IP / moi email (dang nhap, dang ky)
    # Dinh tuyen nha cung cap OpenRouter (USD / 1 trieu token): tran gia cung, 0 = khong gioi han
    # Do that 23/11: tran 0,12 / 0,45 chi con 2 nha cung cap DeepSeek -> qua tai thi roi han sang Gemini (Google AI Studio,
    # 429 lien tuc). Tran 0,21 / 0,70 + chi fp8 tro len: ~10 nha cung cap DeepSeek cung trong so; sort=price van chon re truoc.
    llm_max_price_prompt: float = 0.21
    llm_max_price_completion: float = 0.70
    # Do chinh xac nhan: bo ban nen fp4 / mxfp4 / int4 va "unknown" (chat luong co the kem hon ban goc)
    llm_quantizations: list[str] = ["fp8", "fp16", "bf16", "fp32"]
    llm_reasoning_effort: str = "none"  # tat suy nghi: re va nhanh hon
    rag_rerank_enabled: bool = True     # tat = giu thu tu RRF (re hon, kem chinh xac hon mot chut)
    rag_rerank_max_candidates: int = 20  # so doan toi da gui di rerank moi lan tim
    rag_rerank_mode: str = "llm"         # llm (DeepSeek, ~$0,0004/luot) | cohere (~$0,002/luot) | none (RRF)
    allow_public_register: bool = False  # tai khoan ho do admin tao (/admin/households); bat neu muon tu dang ky

    # Migration: tu chay `alembic upgrade head` khi khoi dong
    db_migrate_on_startup: bool = True

    # Langfuse (tuy chon): de trong thi tat tracing
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @model_validator(mode="after")
    def _production_secrets(self) -> "Settings":
        """APP_ENV=production: tu choi khoi dong voi bi mat mac dinh / ngan (ai cung ky duoc JWT admin)."""
        if self.app_env.lower() in ("prod", "production"):
            weak = [name for name in ("jwt_secret",)
                    if getattr(self, name) in WEAK_SECRETS or len(getattr(self, name)) < 32]
            if weak:
                raise ValueError(f"APP_ENV=production nhưng {', '.join(weak)} đang là giá trị mặc định hoặc ngắn hơn 32 ký tự. "
                                 "Đặt chuỗi ngẫu nhiên dài (vd: python -c \"import secrets;print(secrets.token_urlsafe(48))\").")
        return self

    @property
    def sqlalchemy_url(self) -> str:
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()

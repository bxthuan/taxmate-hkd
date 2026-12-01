"""Admin: quy tac tinh thue (de he thong tu van hanh khi luat thay doi, khong can lap trinh vien) va han muc AI."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import require_admin
from app.container import Container, get_container
from app.db.models import User
from app.services.tax_rules_admin import TaxRulesAdmin, reload_rules

router = APIRouter(prefix="/admin", tags=["admin-quality"])


# ----- Quy tac thue -----
class RuleSetIn(BaseModel):
    bo_quy_tac: dict
    ly_do: str = Field(min_length=1, max_length=500)


@router.get("/tax-rules")
async def tax_rules(_: User = Depends(require_admin)):
    return TaxRulesAdmin().view()


@router.post("/tax-rules", status_code=201)
async def add_rule_set(body: RuleSetIn, me: User = Depends(require_admin), c: Container = Depends(get_container)):
    TaxRulesAdmin().save(body.bo_quy_tac, me.email, body.ly_do)
    reload_rules(c)
    return TaxRulesAdmin().view()


@router.put("/tax-rules/{rule_id}")
async def update_rule_set(rule_id: str, body: RuleSetIn, me: User = Depends(require_admin),
                          c: Container = Depends(get_container)):
    TaxRulesAdmin().save(body.bo_quy_tac, me.email, body.ly_do, rule_id=rule_id)
    reload_rules(c)
    return TaxRulesAdmin().view()


# ----- Chi phi AI -----
@router.get("/usage")
async def usage(_: User = Depends(require_admin), c: Container = Depends(get_container)):
    """Han muc AI hom nay (OpenRouter effective_budget: gom LLM, OCR, embedding, rerank)."""
    st = await c.budget.status(fresh=True) if c.budget else None
    return {**(st or {"trang_thai": "khong_ro"}), "goi_ngoai_llm": getattr(c.openrouter, "usage", {})}

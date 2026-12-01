"""Man hinh admin: sua quy tac thue (kiem tra hop le, sao luu, nap lai)."""
import shutil

import pytest

from app.core.errors import AppError
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry
from app.services.tax_rules_admin import TaxRulesAdmin


@pytest.fixture
def admin(tmp_path):
    p = tmp_path / "tax_rules.yaml"
    shutil.copyfile(DEFAULT_RULES_PATH, p)
    return TaxRulesAdmin(p)


def _new(admin, **kw):
    base = dict(admin.raw()[0])
    base.update({"id": "hkd-2027", "ten": "Thử 2027", "hieu_luc_tu": "2027-01-01", **kw})
    return base


def test_add_rule_set_writes_backup_and_reloads(admin):
    admin.save(_new(admin, nguong_mien_thue=1_500_000_000), "admin@example.com", "Theo NĐ 200/2026")
    reg = RuleRegistry.from_yaml(admin.path)
    from datetime import date
    assert reg.for_date(date(2027, 6, 1)).nguong_mien_thue == 1_500_000_000
    assert reg.for_date(date(2026, 6, 1)).nguong_mien_thue == 1_000_000_000  # ky cu khong doi
    log = admin.log()
    assert log[-1]["bo_quy_tac"] == "hkd-2027" and (admin.history / log[-1]["sao_luu"]).exists()
    assert admin.path.read_text(encoding="utf-8").startswith("#")  # giu ghi chu dau file


@pytest.mark.parametrize("bad", [
    {"nguong_mien_thue": 5_000_000_000},                                    # mien thue > bat buoc thu nhap
    {"bac_thue_suat_thu_nhap": [{"den": 3_000_000_000, "ty_le": 0.15}]},    # bac cuoi phai khong gioi han
    {"bac_thue_suat_thu_nhap": [{"den": None, "ty_le": 1.5}]},              # thue suat > 100%
    {"hieu_luc_tu": "2026-01-01"},                                          # trung ngay hieu luc
])
def test_invalid_rule_sets_rejected(admin, bad):
    before = admin.path.read_text(encoding="utf-8")
    with pytest.raises(AppError):
        admin.save(_new(admin, **bad), "admin", "thử")
    assert admin.path.read_text(encoding="utf-8") == before


def test_reason_required(admin):
    with pytest.raises(AppError):
        admin.save(_new(admin), "admin", "  ")


def test_describe_llm_error_hides_provider_details():
    import httpx

    from app.core.errors import describe_llm_error

    class Budget(Exception):
        status_code = 403
    t, d = describe_llm_error(Budget("Budget limit exceeded (daily limit). $2.06 of $2.00 used"))
    assert "hạn mức" in t and "$" not in d
    req = httpx.Request("POST", "https://x")
    assert describe_llm_error(httpx.HTTPStatusError("x", request=req, response=httpx.Response(429, request=req)))[0] \
        == "Dịch vụ AI đang quá tải"
    assert describe_llm_error(httpx.ConnectError("down"))[0] == "Dịch vụ AI tạm gián đoạn"
    assert describe_llm_error(ValueError("khac")) is None


async def test_budget_monitor_blocks_when_exhausted():
    from types import SimpleNamespace

    from app.services.budget import BudgetExceeded, BudgetMonitor, summarize

    def key(spend):
        return {"effective_budget": {"limit_usd": 2, "spend_usd": spend, "reset_interval": "daily",
                                     "resets_at": "2026-11-23T00:00:00.000Z"}, "usage_monthly": 4.6}
    assert summarize(key(1.0))["trang_thai"] == "ok"
    assert summarize(key(1.7))["trang_thai"] == "canh_bao"

    class Resp:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": self.data}

    class Http:
        def __init__(self, data):
            self.data = data

        async def get(self, path, timeout):
            if self.data is None:
                raise OSError("mat mang")
            return Resp(self.data)

    m = BudgetMonitor(SimpleNamespace(http=Http(key(2.06))))
    with pytest.raises(BudgetExceeded) as e:
        await m.guard()
    assert "07:00 ngày 23/11/2026" in e.value.detail and "$" not in e.value.detail
    await BudgetMonitor(SimpleNamespace(http=Http(None))).guard()  # loi mang -> khong chan


def test_rule_gap_and_bad_id_rejected(admin):
    admin.save(_new(admin, hieu_luc_tu="2026-08-01"), "admin", "bo moi")  # bo cu chua co ngay het -> khong trong
    first = dict(admin.raw()[0])
    first["hieu_luc_den"] = "2026-06-30"
    with pytest.raises(AppError, match="Khoảng trống"):
        admin.save(first, "admin", "dong bo cu", rule_id=first["id"])
    with pytest.raises(AppError):
        admin.save(_new(admin, id="a/b?c"), "admin", "id xau")


def test_production_refuses_default_secrets():
    from pydantic import ValidationError

    from app.core.config import Settings
    with pytest.raises(ValidationError, match="jwt_secret"):
        Settings(app_env="production", jwt_secret="change-me")
    ok = Settings(app_env="production", jwt_secret="a" * 48)
    assert ok.app_env == "production"
    assert Settings(app_env="dev", jwt_secret="change-me").jwt_secret == "change-me"  # dev van chay duoc


def test_routing_body_prefers_cheapest_with_price_cap():
    from app.core.config import Settings
    from app.services.llm import routing_body
    b = routing_body(Settings(), ["deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v4.1-flash-1017"])
    assert b["provider"]["sort"] == "price" and b["provider"]["max_price"] == {"prompt": 0.21, "completion": 0.70}
    assert b["provider"]["quantizations"] == ["fp8", "fp16", "bf16", "fp32"]  # khong nhan ban nen fp4 / unknown
    assert b["reasoning"] == {"effort": "none"}  # mac dinh tat suy nghi (do that: re 3x, nhanh 3-6x)
    b2 = routing_body(Settings(llm_reasoning_effort="", llm_max_price_prompt=0), ["m"])
    assert "reasoning" not in b2 and "max_price" not in b2["provider"]
    assert all(m.startswith("deepseek/") for m in Settings(_env_file=None).model_fallbacks)  # toan bo LLM la DeepSeek

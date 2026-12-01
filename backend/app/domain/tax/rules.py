"""Quy tac thue theo thoi gian hieu luc. Domain thuan: khong goi DB, khong goi mang."""
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml


@dataclass(frozen=True)
class IndustryRate:
    ten: str
    gtgt: float
    tncn: float


@dataclass(frozen=True)
class TaxRuleSet:
    """Value object: mot bo quy tac co hieu luc trong [hieu_luc_tu, hieu_luc_den]."""
    id: str
    ten: str
    hieu_luc_tu: date
    hieu_luc_den: date | None
    nguong_mien_thue: int
    nguong_bat_buoc_thu_nhap: int
    bac_thue_suat_thu_nhap: tuple[tuple[int | None, float], ...]
    nhom_nganh: dict[str, IndustryRate]
    can_cu: dict[str, dict]
    nguong_thanh_toan_khong_tien_mat: int = 5_000_000  # NĐ 68/2026 Dieu 6 khoan 1

    def applies_on(self, d: date) -> bool:
        return self.hieu_luc_tu <= d and (self.hieu_luc_den is None or d <= self.hieu_luc_den)

    def industry(self, nhom: str) -> IndustryRate:
        if nhom not in self.nhom_nganh:
            raise ValueError(f"Nhóm ngành không hợp lệ: {nhom}")
        return self.nhom_nganh[nhom]

    def income_tax_rate(self, doanh_thu: int) -> float:
        """Thue suat theo bac doanh thu nam (15% / 17% / 20%)."""
        for den, ty_le in self.bac_thue_suat_thu_nhap:
            if den is None or doanh_thu <= den:
                return ty_le
        raise ValueError("Bảng thuế suất thiếu bậc cuối")

    def to_dict(self) -> dict:
        """Dang JSON (API, phan tich anh huong van ban)."""
        return {"id": self.id, "ten": self.ten, "hieu_luc_tu": self.hieu_luc_tu.isoformat(),
                "hieu_luc_den": self.hieu_luc_den.isoformat() if self.hieu_luc_den else None,
                "nguong_mien_thue": self.nguong_mien_thue, "nguong_bat_buoc_thu_nhap": self.nguong_bat_buoc_thu_nhap,
                "bac_thue_suat_thu_nhap": [{"den": d, "ty_le": t} for d, t in self.bac_thue_suat_thu_nhap],
                "nhom_nganh": {k: vars(v) for k, v in self.nhom_nganh.items()}, "can_cu": self.can_cu,
                "nguong_thanh_toan_khong_tien_mat": self.nguong_thanh_toan_khong_tien_mat}


class RuleRegistry:
    """Repository cho quy tac thue, nap tu file YAML."""

    def __init__(self, rule_sets: list[TaxRuleSet]):
        self._rules = sorted(rule_sets, key=lambda r: r.hieu_luc_tu)

    @classmethod
    def from_yaml(cls, path: Path) -> "RuleRegistry":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls([_parse(item) for item in raw])

    def for_date(self, d: date) -> TaxRuleSet:
        matches = [r for r in self._rules if r.applies_on(d)]
        if not matches:
            raise LookupError(f"Không có quy tắc thuế hiệu lực tại {d.isoformat()}")
        return matches[-1]  # bo quy tac moi nhat dang hieu luc

    def all(self) -> list[TaxRuleSet]:
        return list(self._rules)


def _parse(item: dict) -> TaxRuleSet:
    return TaxRuleSet(
        id=item["id"],
        ten=item["ten"],
        hieu_luc_tu=item["hieu_luc_tu"],
        hieu_luc_den=item.get("hieu_luc_den"),
        nguong_mien_thue=int(item["nguong_mien_thue"]),
        nguong_bat_buoc_thu_nhap=int(item["nguong_bat_buoc_thu_nhap"]),
        bac_thue_suat_thu_nhap=tuple((b["den"], float(b["ty_le"])) for b in item["bac_thue_suat_thu_nhap"]),
        nhom_nganh={k: IndustryRate(**v) for k, v in item["nhom_nganh"].items()},
        can_cu=item.get("can_cu", {}),
        nguong_thanh_toan_khong_tien_mat=int(item.get("nguong_thanh_toan_khong_tien_mat", 5_000_000)),
    )


DEFAULT_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "tax_rules.yaml"

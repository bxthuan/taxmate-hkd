"""Man hinh "Quy tac thue" cua admin: sua / them bo quy tac tinh thue ma khong can lap trinh vien.

Quy tac van la DU LIEU trong data/tax_rules.yaml (volume Docker, ben vung). Moi lan luu:
    1. kiem tra hop le (so duong, ty le 0-1, bac thue tang dan, du 4 nhom nganh, ngay hieu luc khong trung)
    2. sao luu file cu vao data/tax_rules_history/<thoi diem>.yaml + ghi nhat ky (ai, luc nao, ly do)
    3. ghi file moi (giu khoi ghi chu dau file) va nap lai RuleRegistry cho container -> tool tinh thue dung ngay
Khong xoa bo quy tac: muon thay doi tu mot ngay thi them bo moi co hieu_luc_tu moi (lich su tinh thue cu van dung).
"""
import json
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from app.core.errors import AppError, NotFound
from app.domain.tax.rules import DEFAULT_RULES_PATH, RuleRegistry, _parse

INDUSTRIES = ("hang_hoa", "dich_vu", "san_xuat_van_tai", "khac")


class TaxRulesAdmin:
    def __init__(self, path: Path = DEFAULT_RULES_PATH):
        self.path = path
        self.history = path.parent / "tax_rules_history"

    # ----- doc -----
    def raw(self) -> list[dict]:
        return yaml.safe_load(self.path.read_text(encoding="utf-8")) or []

    def view(self) -> dict:
        return {"bo_quy_tac": [_jsonable(r) for r in self.raw()], "lich_su": self.log()[-20:][::-1],
                "file": "backend/data/tax_rules.yaml"}

    def log(self) -> list[dict]:
        f = self.history / "log.jsonl"
        if not f.exists():
            return []
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]

    # ----- ghi -----
    def save(self, item: dict, actor: str, reason: str, rule_id: str | None = None) -> list[dict]:
        """rule_id None = them bo moi; co = sua bo da co. Tra ve danh sach moi (da kiem tra)."""
        if not reason.strip():
            raise AppError("Ghi rõ lý do thay đổi (ví dụ: theo NĐ 200/2026 Điều 1).")
        items = self.raw()
        item = normalize(item)
        if rule_id is None:
            if any(r["id"] == item["id"] for r in items):
                raise AppError(f"Mã bộ quy tắc '{item['id']}' đã có.")
            items.append(item)
        else:
            idx = next((i for i, r in enumerate(items) if r["id"] == rule_id), None)
            if idx is None:
                raise NotFound(f"Không có bộ quy tắc '{rule_id}'.")
            item["id"] = rule_id
            items[idx] = item
        validate(items)
        items.sort(key=lambda r: r["hieu_luc_tu"])
        self._write(items, actor, reason, rule_id or item["id"], "sua" if rule_id else "them")
        return items

    def _write(self, items: list[dict], actor: str, reason: str, rule_id: str, action: str) -> None:
        self.history.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")  # micro giay: 2 lan luu cung giay khong de ban sao luu
        backup = self.history / f"{stamp}.yaml"
        shutil.copyfile(self.path, backup)
        header = "".join(line + "\n" for line in self.path.read_text(encoding="utf-8").splitlines()
                         if line.startswith("#"))
        body = yaml.safe_dump(items, allow_unicode=True, sort_keys=False, width=200)
        self.path.write_text(header + "\n" + body, encoding="utf-8")
        with (self.history / "log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"luc": datetime.now().isoformat(timespec="seconds"), "boi": actor, "hanh_dong": action,
                                "bo_quy_tac": rule_id, "ly_do": reason.strip(), "sao_luu": backup.name},
                               ensure_ascii=False) + "\n")


def normalize(item: dict) -> dict:
    """Chuan hoa du lieu tu form (chuoi ngay -> date, so -> int/float, bo truong la)."""
    try:
        out = {
            "id": str(item.get("id") or "").strip(),
            "ten": str(item.get("ten") or "").strip(),
            "hieu_luc_tu": _date(item["hieu_luc_tu"]),
            "hieu_luc_den": _date(item.get("hieu_luc_den")) if item.get("hieu_luc_den") else None,
            "nguong_mien_thue": int(item["nguong_mien_thue"]),
            "nguong_bat_buoc_thu_nhap": int(item["nguong_bat_buoc_thu_nhap"]),
            "nguong_thanh_toan_khong_tien_mat": int(item.get("nguong_thanh_toan_khong_tien_mat") or 5_000_000),
            "bac_thue_suat_thu_nhap": [{"den": int(b["den"]) if b.get("den") not in (None, "") else None,
                                        "ty_le": float(b["ty_le"])} for b in item["bac_thue_suat_thu_nhap"]],
            "nhom_nganh": {k: {"ten": str(v.get("ten", k)), "gtgt": float(v["gtgt"]), "tncn": float(v["tncn"])}
                           for k, v in item["nhom_nganh"].items()},
            "can_cu": {k: {"van_ban": str(v.get("van_ban", "")), "do_tin_cay": str(v.get("do_tin_cay", "B"))}
                       for k, v in (item.get("can_cu") or {}).items()},
        }
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise AppError(f"Dữ liệu quy tắc không hợp lệ: {exc}") from exc
    if not out["id"] or not out["ten"]:
        raise AppError("Cần mã và tên bộ quy tắc.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,60}", out["id"]):
        raise AppError("Mã bộ quy tắc chỉ gồm chữ không dấu, số, dấu chấm, gạch ngang, gạch dưới.")
    return out


def validate(items: list[dict]) -> None:
    starts = [r["hieu_luc_tu"] for r in items]
    if len(starts) != len(set(starts)):
        raise AppError("Hai bộ quy tắc không được có cùng ngày hiệu lực.")
    ordered = sorted(items, key=lambda r: r["hieu_luc_tu"])
    for prev, nxt in zip(ordered, ordered[1:], strict=False):
        if prev["hieu_luc_den"] and prev["hieu_luc_den"] + timedelta(days=1) < nxt["hieu_luc_tu"]:
            raise AppError(f"Khoảng trống hiệu lực: {prev['id']} hết {prev['hieu_luc_den']} nhưng {nxt['id']} "
                           f"bắt đầu {nxt['hieu_luc_tu']}; các ngày giữa sẽ không tính được thuế.")
    if ordered[-1]["hieu_luc_den"] and ordered[-1]["hieu_luc_den"] < date.today():
        raise AppError("Bộ quy tắc mới nhất đã hết hiệu lực: hôm nay sẽ không tính được thuế.")
    for r in items:
        name = r["id"]
        if r["hieu_luc_den"] and r["hieu_luc_den"] < r["hieu_luc_tu"]:
            raise AppError(f"{name}: ngày hết hiệu lực trước ngày hiệu lực.")
        if not 0 < r["nguong_mien_thue"] < r["nguong_bat_buoc_thu_nhap"]:
            raise AppError(f"{name}: cần 0 < ngưỡng miễn thuế < ngưỡng bắt buộc theo thu nhập.")
        if not 0 < r["nguong_thanh_toan_khong_tien_mat"] <= 1_000_000_000:
            raise AppError(f"{name}: ngưỡng thanh toán không dùng tiền mặt phải lớn hơn 0 và không quá 1 tỷ.")
        tiers = r["bac_thue_suat_thu_nhap"]
        if not tiers or tiers[-1]["den"] is not None:
            raise AppError(f"{name}: bậc thuế suất cuối cùng phải không giới hạn (để trống 'đến').")
        bounds = [t["den"] for t in tiers[:-1]]
        if any(b is None for b in bounds) or bounds != sorted(bounds) or len(set(bounds)) != len(bounds):
            raise AppError(f"{name}: các bậc thuế suất phải tăng dần.")
        if any(not 0 < t["ty_le"] < 1 for t in tiers):
            raise AppError(f"{name}: thuế suất phải trong khoảng 0-100%.")
        if set(r["nhom_nganh"]) != set(INDUSTRIES):
            raise AppError(f"{name}: cần đủ 4 nhóm ngành {', '.join(INDUSTRIES)}.")
        for k, v in r["nhom_nganh"].items():
            if not (0 <= v["gtgt"] < 0.2 and 0 <= v["tncn"] < 0.2):
                raise AppError(f"{name}: tỷ lệ ngành {k} phải trong khoảng 0-20%.")
        _parse(r)  # dung dung ham doc cua domain -> chac chan RuleRegistry nap duoc


def reload_rules(container, path: Path = DEFAULT_RULES_PATH) -> None:
    container.rules = RuleRegistry.from_yaml(path)


def _date(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _jsonable(r: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()}

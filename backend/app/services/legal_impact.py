"""Phan tich anh huong khi nap van ban phap luat moi (buoc "impact" cua pipeline upload).

Van ban moi sua doi / thay the van ban cu; quy tac tinh thue (data/tax_rules.yaml) khong tu doi theo PDF.
LLM doc van ban -> danh sach van ban bi sua doi / thay the + cac quy tac tinh thue van ban neu khac hien hanh
(chi giu thay doi co so lieu xuat hien THAT trong van ban: chong bia).
"""
import re

from pydantic import BaseModel, Field

TAX_RULES_FILE = "backend/data/tax_rules.yaml"
_DIEU = re.compile(r"Điều\s+(\d+)")


# Ten goi tat cua van ban <-> so hieu / ten day du cua van ban.
ALIASES = {
    "Luật TNCN": ("109/2025", "112/VBHN", "thu nhập cá nhân"),
    "Luật GTGT": ("48/2024", "12/VBHN", "giá trị gia tăng"),
    "Luật 09/2026": ("09/2026", "9/2026"),
}
_NUM = re.compile(r"(\d+)\s*/\s*(\d{4}|VBHN)", re.IGNORECASE)


class RuleChange(BaseModel):
    quy_tac: str = Field(description="Quy tắc tính thuế bị ảnh hưởng, ví dụ 'Ngưỡng doanh thu không phải nộp thuế'")
    gia_tri_hien_tai: str = Field(description="Giá trị hệ thống đang dùng (lấy từ phần QUY TẮC HIỆN HÀNH)")
    gia_tri_trong_van_ban: str = Field(description="Giá trị văn bản mới quy định, chép đúng con số trong văn bản")
    can_cu: str = Field(description="Điều, khoản trong văn bản mới")


class Amended(BaseModel):
    so_hieu: str = Field(description="Số hiệu hoặc tên văn bản bị sửa đổi/thay thế, ví dụ '68/2026/NĐ-CP', "
                                     "'Luật Thuế thu nhập cá nhân'")
    dieu: list[int] = Field(default_factory=list, description="Các Điều bị sửa, bãi bỏ; rỗng nếu thay cả văn bản")


class ImpactAnalysis(BaseModel):
    van_ban_bi_sua: list[Amended] = Field(default_factory=list, description=(
        "Các văn bản mà văn bản này sửa đổi, bổ sung, thay thế hoặc bãi bỏ. Rỗng nếu không có."))
    thay_doi_quy_tac: list[RuleChange] = Field(default_factory=list, description=(
        "Chỉ liệt kê quy tắc mà văn bản quy định KHÁC giá trị hiện hành. Rỗng nếu không có hoặc không chắc."))


def ref_keys(ref: str) -> set[str]:
    """Cac chuoi dung de nhan dien van ban: '68/2026/NĐ-CP' -> {'68/2026', 'NĐ 68'}; ten luat -> alias."""
    keys, low = set(), ref.lower()
    for num, year in _NUM.findall(ref):
        keys.add(f"{int(num)}/{year.upper() if year.isalpha() else year}")
        if "nđ" in low or "nghị định" in low:
            keys.add(f"NĐ {int(num)}")
    for alias, needles in ALIASES.items():
        if any(n.lower() in low for n in needles):
            keys.add(alias)
    return keys


_NUM_TOKEN = re.compile(r"\d[\d.,]*\d|\d")


def norm_number(token: str) -> str:
    """'1.500.000.000' / '1500000000' -> '1500000000'; '1,5' / '1.5' -> '1,5' (dau thap phan kieu Viet Nam)."""
    t = token.strip(".,")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        return re.sub(r"\D", "", t)
    return t.replace(".", ",")


def grounded_changes(changes: list[RuleChange], text: str) -> list[dict]:
    """Chi giu thay doi ma MOI con so 'trong van ban' xuat hien NGUYEN VEN trong toan van (chong LLM bia so):
    '15%' khong khop '1,5%' hay '2015'."""
    from app.services.legal_docs import split_articles
    articles = {n: title + "\n" + body for title, n, body in split_articles(text) if n is not None}

    def numbers(chunk: str) -> set[str]:
        return {norm_number(t) for t in _NUM_TOKEN.findall(chunk)}
    everywhere, keep = numbers(text), []
    for ch in changes:
        nums = [norm_number(t) for t in _NUM_TOKEN.findall(ch.gia_tri_trong_van_ban)]
        cited = [int(x) for x in _DIEU.findall(ch.can_cu) if int(x) in articles]
        scope = set().union(*(numbers(articles[n]) for n in cited)) if cited else everywhere  # dung Dieu duoc dan
        if nums and all(n in scope for n in nums):
            keep.append(ch.model_dump())
    return keep


AMEND_WORDS = re.compile(r"sửa đổi|bổ sung|bãi bỏ|thay thế|hết hiệu lực|thay cụm từ", re.IGNORECASE)


def focus_text(text: str, limit: int = 24000) -> str:
    """Phan dau van ban + cac Dieu co tu 'sua doi / bo sung / bai bo / thay the / het hieu luc' + Dieu hieu luc:
    van ban dai van khong sot dieu khoan bai bo nam o cuoi."""
    from app.services.legal_docs import split_articles
    if len(text) <= limit:
        return text
    head = text[: limit // 3]
    picked, used = [], len(head)
    for title, _, body in split_articles(text):
        if AMEND_WORDS.search(title + body[:400]) or "hiệu lực" in title.lower():
            piece = f"\n\n{title}\n{body[:3000]}"
            if used + len(piece) > limit:
                break
            picked.append(piece)
            used += len(piece)
    return head + "\n\n--- CÁC ĐIỀU LIÊN QUAN SỬA ĐỔI, BÃI BỎ, HIỆU LỰC ---" + "".join(picked)


def rules_summary(rule_set: dict) -> str:
    """Tom tat quy tac hien hanh cho LLM so sanh."""
    def vn(n) -> str:
        return f"{n:,}".replace(",", ".") if isinstance(n, int) else "không giới hạn"
    lines = [f"- Ngưỡng doanh thu không phải nộp thuế: {vn(rule_set.get('nguong_mien_thue'))} đồng/năm",
             f"- Ngưỡng bắt buộc phương pháp thu nhập: {vn(rule_set.get('nguong_bat_buoc_thu_nhap'))} đồng/năm"]
    for b in rule_set.get("bac_thue_suat_thu_nhap", []):
        lines.append(f"- Thuế suất TNCN theo thu nhập (doanh thu đến {vn(b.get('den'))}): {b.get('ty_le', 0):.0%}")
    for k, v in (rule_set.get("nhom_nganh") or {}).items():
        lines.append(f"- Ngành {v.get('ten', k)}: GTGT {v.get('gtgt', 0):.1%}, TNCN {v.get('tncn', 0):.1%}")
    return "\n".join(lines)


async def analyze(llm, text: str, so_hieu: str, rule_set: dict) -> dict:
    """Ket qua luu vao report buoc 'impact' (UI hien canh bao quy tac tinh thue can xem lai)."""
    prompt = ("Đọc văn bản pháp luật dưới đây. (1) Liệt kê các văn bản nó sửa đổi, bổ sung, thay thế, bãi bỏ, "
              "kèm số các Điều bị sửa của từng văn bản. "
              "(2) So với QUY TẮC HIỆN HÀNH, chỉ liệt kê quy tắc mà văn bản quy định khác, chép đúng con số. "
              "Không đoán.\n\n--- QUY TẮC HIỆN HÀNH ---\n" + rules_summary(rule_set) +
              f"\n\n--- VĂN BẢN {so_hieu} ---\n" + focus_text(text))
    m: ImpactAnalysis = await llm.with_structured_output(ImpactAnalysis, method="function_calling").ainvoke(prompt)
    changes = grounded_changes(m.thay_doi_quy_tac, text)
    return {"van_ban_bi_sua": [f"{a.so_hieu}" + (f" (Điều {', '.join(map(str, a.dieu))})" if a.dieu else "")
                               for a in m.van_ban_bi_sua],
            "thay_doi_quy_tac": changes, "file_quy_tac": TAX_RULES_FILE if changes else None,
            "sua_doi_chi_tiet": [a.model_dump() for a in m.van_ban_bi_sua]}

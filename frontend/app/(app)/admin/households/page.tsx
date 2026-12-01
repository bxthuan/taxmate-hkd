"use client";
// Admin: danh sach ho kinh doanh. Bam mot dong de xem chi tiet; nut "Thêm hộ" mo trang tao day du.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { NGANH } from "@/components/HouseholdForm";
import { PageHead } from "@/components/Shell";
import { Empty, ErrorNote, Skeleton } from "@/components/States";
import { api, vnd } from "@/lib/api";

type Row = { id: string; ten_ho: string; chu_ho: string | null; email: string; nhom_nganh: string; is_active: boolean;
  created_at: string; doanh_thu_nam: number; so_to_khai: number };

export default function HouseholdsPage() {
  const router = useRouter();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");

  const load = useCallback(() => {
    setError(""); setRows(null);
    api<Row[]>("/admin/households").then(setRows).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  const shown = (rows ?? []).filter((r) => `${r.ten_ho} ${r.chu_ho ?? ""} ${r.email}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHead title="Quản lý hộ kinh doanh" desc="Danh sách hộ đang dùng TaxMate. Bấm vào một hộ để xem hồ sơ, sổ sách, tờ khai và hoạt động."
        actions={<Link className="btn-sm dark" href="/admin/households/new"><i className="ph ph-plus" />Thêm hộ</Link>} />
      <AiBudget />
      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-storefront" />Hộ kinh doanh</h3>
          <input className="inline-input" style={{ maxWidth: 260 }} placeholder="Tìm theo tên hộ, chủ hộ, email" value={q}
            onChange={(e) => setQ(e.target.value)} aria-label="Tìm hộ" /></div>
        {error ? <ErrorNote message={error} onRetry={load} />
          : rows === null ? <Skeleton rows={4} height={20} />
          : rows.length === 0 ? (
            <Empty icon="ph-storefront" title="Chưa có hộ kinh doanh"
              action={<Link className="btn-sm dark" href="/admin/households/new"><i className="ph ph-plus" />Thêm hộ đầu tiên</Link>}>
              Tạo tài khoản cho hộ để chủ hộ đăng nhập và sử dụng.</Empty>
          ) : (
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th>Hộ kinh doanh</th><th>Nhóm ngành</th><th className="r">Doanh thu năm nay</th><th className="r">Tờ khai</th>
                <th>Trạng thái</th><th>Ngày tạo</th><th /></tr></thead>
              <tbody>{shown.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => router.push(`/admin/households/${r.id}`)}>
                  <td><p className="t">{r.ten_ho}</p><p className="muted small">{r.chu_ho ? `${r.chu_ho} · ` : ""}{r.email}</p></td>
                  <td className="small">{NGANH[r.nhom_nganh] ?? r.nhom_nganh}</td>
                  <td className="r num">{vnd(r.doanh_thu_nam)}</td>
                  <td className="r num">{r.so_to_khai}</td>
                  <td><span className={`pill ${r.is_active ? "ok" : "bad"}`}>{r.is_active ? "Đang hoạt động" : "Đã khóa"}</span></td>
                  <td className="num small">{new Date(r.created_at).toLocaleDateString("vi-VN")}</td>
                  <td className="r"><Link className="btn-sm btn-xs" href={`/admin/households/${r.id}`} onClick={(e) => e.stopPropagation()}>
                    <i className="ph ph-eye" />Chi tiết</Link></td>
                </tr>))}
              </tbody></table></div>
          )}
      </div>
    </>
  );
}

type Usage = { trang_thai: string; han_muc_usd?: number; da_dung_usd?: number; ty_le?: number; reset_luc?: string; dung_thang_usd?: number;
  goi_ngoai_llm?: Record<string, { so_lan: number; so_muc: number; chi_phi_usd: number }> };
const KIND: Record<string, string> = { rerank: "Rerank", embedding: "Embedding", ocr: "OCR" };

/** Han muc AI hom nay (OpenRouter): canh bao tu 80%, het han muc thi tro ly tam dung. */
function AiBudget() {
  const [u, setU] = useState<Usage | null>(null);
  useEffect(() => { api<Usage>("/admin/usage").then(setU).catch(() => setU(null)); }, []);
  if (!u || u.trang_thai === "khong_ro" || u.han_muc_usd == null) return null;
  const pct = Math.min(100, Math.round((u.ty_le ?? 0) * 100));
  const reset = u.reset_luc ? new Date(u.reset_luc).toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" }) : "—";
  const cls = u.trang_thai === "het" ? "bad" : u.trang_thai === "canh_bao" ? "warn" : "";
  return (
    <div className="grid g-12">
      <div className={`tile c-4 ${cls}`}><div className="lab">Chi phí AI hôm nay</div>
        <h4 className="num">${u.da_dung_usd?.toFixed(2)} / ${u.han_muc_usd.toFixed(2)}</h4>
        <div className="line" style={{ marginTop: 8 }}><i style={{ width: `${pct}%` }} /></div></div>
      <div className="tile c-4"><div className="lab">Làm mới hạn mức</div><h4 className="num">{reset}</h4></div>
      <div className="tile c-4"><div className="lab">Đã dùng tháng này</div><h4 className="num">${u.dung_thang_usd?.toFixed(2)}</h4></div>
      {u.goi_ngoai_llm && Object.keys(u.goi_ngoai_llm).length > 0 && (
        <p className="muted small" style={{ gridColumn: "1 / -1" }}>Lời gọi ngoài LLM từ lúc máy chủ khởi động:{" "}
          {Object.entries(u.goi_ngoai_llm).map(([k, v]) => `${KIND[k] ?? k} ${v.so_lan} lần (${v.so_muc} mục${v.chi_phi_usd ? `, $${v.chi_phi_usd.toFixed(3)}` : ""})`).join(" · ")}</p>)}
      {u.trang_thai !== "ok" && <div className="notice warn c-12" style={{ gridColumn: "1 / -1" }}><i className="ph-duotone ph-warning" />
        {u.trang_thai === "het" ? "Đã hết hạn mức AI hôm nay: Điền bằng AI và xử lý văn bản tạm dừng đến khi hạn mức làm mới. Tăng hạn mức ở trang Guardrails của OpenRouter nếu cần."
          : `Đã dùng ${pct}% hạn mức AI hôm nay.`}</div>}
    </div>
  );
}

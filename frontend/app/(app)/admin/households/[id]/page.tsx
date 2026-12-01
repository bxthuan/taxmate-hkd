"use client";
// Admin: chi tiet mot ho kinh doanh: ho so (sua duoc), so sach trong nam, to khai.
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import HouseholdForm, { EMPTY_HOUSEHOLD, type HouseholdValues, NGANH, toPayload } from "@/components/HouseholdForm";
import RevenueChart from "@/components/RevenueChart";
import { PageHead } from "@/components/Shell";
import { ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { api, vnd } from "@/lib/api";

type Profile = HouseholdValues & { id: string; email: string; is_active: boolean; created_at: string; nam_chon_phuong_phap: number | null };
type Detail = {
  ho_so: Profile;
  so_sach: { doanh_thu_theo_thang: Record<string, number>; doanh_thu_luy_ke: number; doanh_thu_uoc_ca_nam: number;
    chi_phi_hop_le_luy_ke: number; chi_phi_thieu_chung_tu: number; so_khoan_thieu_chung_tu: number };
  to_khai: { id: string; mau: string; nam: number; quy: number; phuong_phap: string; doanh_thu: number; thue_gtgt: number; thue_tncn: number | null }[];
};

const toValues = (p: Profile): HouseholdValues => {
  const v = { ...EMPTY_HOUSEHOLD };
  for (const k of Object.keys(v) as (keyof HouseholdValues)[]) {
    if (k !== "email" && k !== "password") v[k] = ((p[k] as string | null) ?? "") as string;
  }
  return v;
};

export default function HouseholdDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [values, setValues] = useState<HouseholdValues>(EMPTY_HOUSEHOLD);
  const [busy, setBusy] = useState<"save" | "lock" | "delete" | null>(null);

  const load = useCallback(() => {
    setError("");
    api<Detail>(`/admin/households/${id}`).then((r) => { setD(r); setValues(toValues(r.ho_so)); })
      .catch((e: Error) => setError(e.message));
  }, [id]);
  useEffect(() => { load(); }, [load]);

  async function save() {
    setBusy("save");
    try { await api(`/admin/households/${id}`, { method: "PATCH", body: toPayload(values, false) }); toast.ok("Đã lưu hồ sơ hộ."); load(); }
    catch (e) { toast.err(`Lưu thất bại: ${(e as Error).message}`); } finally { setBusy(null); }
  }

  async function toggleLock() {
    if (!d) return;
    const lock = d.ho_so.is_active;
    if (lock && !window.confirm(`Khóa tài khoản hộ "${d.ho_so.ten_ho}"? Chủ hộ sẽ không đăng nhập được.`)) return;
    setBusy("lock");
    try { await api(`/admin/households/${id}`, { method: "PATCH", body: { is_active: !lock } }); toast.ok(lock ? "Đã khóa tài khoản." : "Đã mở khóa."); load(); }
    catch (e) { toast.err((e as Error).message); } finally { setBusy(null); }
  }

  async function remove() {
    if (!d || !window.confirm(`Xóa hộ "${d.ho_so.ten_ho}" và TOÀN BỘ dữ liệu (sổ sách, tờ khai, hội thoại)? Không thể hoàn tác.`)) return;
    setBusy("delete");
    try { await api(`/admin/households/${id}`, { method: "DELETE" }); toast.ok("Đã xóa hộ."); router.push("/admin/households"); }
    catch (e) { toast.err((e as Error).message); setBusy(null); }
  }

  if (error) return <ErrorNote message={error} onRetry={load} />;
  if (!d) return <div className="card"><Skeleton rows={8} height={20} /></div>;
  const p = d.ho_so, sm = d.so_sach;

  return (
    <>
      <PageHead title={p.ten_ho}
        desc={<>{p.chu_ho ? `${p.chu_ho} · ` : ""}{p.email} · {NGANH[p.nhom_nganh] ?? p.nhom_nganh} · tạo ngày {new Date(p.created_at).toLocaleDateString("vi-VN")}</>}
        actions={<>
          <Link className="btn-sm" href="/admin/households"><i className="ph ph-arrow-left" />Danh sách</Link>
          <span className={`pill ${p.is_active ? "ok" : "bad"}`}>{p.is_active ? "Đang hoạt động" : "Đã khóa"}</span>
          <button className="btn-sm" onClick={toggleLock} disabled={!!busy}>{busy === "lock" ? <Spin /> : <i className={`ph ${p.is_active ? "ph-lock" : "ph-lock-open"}`} />}{p.is_active ? "Khóa" : "Mở khóa"}</button>
          <button className="btn-sm danger" onClick={remove} disabled={!!busy}>{busy === "delete" ? <Spin /> : <i className="ph ph-trash" />}Xóa</button>
        </>} />

      <div className="grid g-12">
        <div className="tile c-3"><div className="lab">Doanh thu lũy kế {new Date().getFullYear()}</div><h4 className="num">{vnd(sm.doanh_thu_luy_ke)}</h4></div>
        <div className="tile c-3"><div className="lab">Ước cả năm</div><h4 className="num">{vnd(sm.doanh_thu_uoc_ca_nam)}</h4></div>
        <div className="tile c-3"><div className="lab">Chi phí hợp lệ</div><h4 className="num">{vnd(sm.chi_phi_hop_le_luy_ke)}</h4></div>
        <div className={`tile c-3 ${sm.so_khoan_thieu_chung_tu ? "warn" : ""}`}><div className="lab">Thiếu chứng từ ({sm.so_khoan_thieu_chung_tu} khoản)</div><h4 className="num">{vnd(sm.chi_phi_thieu_chung_tu)}</h4></div>
      </div>

      <div className="grid g-12">
        <div className="col c-7">
          <HouseholdForm values={values} onChange={setValues} onSubmit={save} withAccount={false} footer={(
            <div className="row"><button className="btn-sm dark" type="submit" disabled={!!busy}>{busy === "save" ? <Spin /> : <i className="ph ph-floppy-disk" />}Lưu hồ sơ</button>
              <button className="btn-sm" type="button" onClick={() => setValues(toValues(p))}>Hoàn tác</button></div>
          )} />
        </div>
        <div className="col c-5">
          <div className="card"><div className="card-head"><h3><i className="ph-duotone ph-chart-bar" />Doanh thu theo tháng</h3></div>
            <RevenueChart monthly={sm.doanh_thu_theo_thang} /></div>
          <div className="card"><div className="card-head"><h3><i className="ph-duotone ph-pulse" />Hoạt động</h3></div>
            <div className="kv">
              <span>Phương pháp TNCN</span><span>{p.phuong_phap_tncn === "ty_le" ? "Tỷ lệ" : p.phuong_phap_tncn === "thu_nhap" ? "Thu nhập" : "Chưa chọn"}{p.nam_chon_phuong_phap ? ` (từ ${p.nam_chon_phuong_phap})` : ""}</span>
            </div></div>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-file-text" />Tờ khai đã lập</h3><span className="pill">{d.to_khai.length}</span></div>
        {d.to_khai.length === 0 ? <p className="muted">Hộ chưa lập tờ khai nào.</p> : (
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Kỳ</th><th className="r">Doanh thu</th><th className="r">GTGT</th><th>Cách tính TNCN</th><th className="r">TNCN quý</th></tr></thead>
            <tbody>{d.to_khai.map((f) => (
              <tr key={f.id}><td className="t">{f.mau} · Quý {f.quy}/{f.nam}</td><td className="r num">{vnd(f.doanh_thu)}</td><td className="r num">{vnd(f.thue_gtgt)}</td>
                <td>{f.phuong_phap === "ty_le" ? "Tỷ lệ" : "Thu nhập"}</td><td className="r num">{f.phuong_phap === "ty_le" ? vnd(f.thue_tncn) : "quyết toán năm"}</td></tr>))}
            </tbody></table></div>)}
      </div>
    </>
  );
}

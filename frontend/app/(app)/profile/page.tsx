"use client";
// Ho so ho kinh doanh: thong tin ho + bieu do doanh thu va so sach luy ke trong nam.
import { type FormEvent, useCallback, useEffect, useState } from "react";
import RevenueChart from "@/components/RevenueChart";
import { type Household, PageHead } from "@/components/Shell";
import { ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { api, vnd } from "@/lib/api";

type Summary = { doanh_thu_theo_thang: Record<string, number>; doanh_thu_luy_ke: number; doanh_thu_uoc_ca_nam: number;
  chi_phi_hop_le_luy_ke: number; chi_phi_thieu_chung_tu: number; so_khoan_thieu_chung_tu: number };
const YEAR = new Date().getFullYear();

export default function ProfilePage() {
  const toast = useToast();
  const [h, setH] = useState<Household | null>(null);
  const [hError, setHError] = useState("");
  const [sm, setSm] = useState<Summary | null>(null);
  const [smError, setSmError] = useState("");
  const [saving, setSaving] = useState(false);

  const loadHousehold = useCallback(() => {
    setHError("");
    api<Household>("/household").then(setH).catch((e: Error) => setHError(e.message));
  }, []);
  const loadSummary = useCallback(() => {
    setSmError(""); setSm(null);
    api<Summary>(`/ledger/summary?nam=${YEAR}`).then(setSm).catch((e: Error) => setSmError(e.message));
  }, []);
  useEffect(() => { loadHousehold(); loadSummary(); }, [loadHousehold, loadSummary]);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!h || saving) return;
    setSaving(true);
    try {
      setH(await api<Household>("/household", { method: "PUT", body: { ten_ho: h.ten_ho, nhom_nganh: h.nhom_nganh,
        dia_ban: h.dia_ban, ky_ke_khai: h.ky_ke_khai, phuong_phap_tncn: h.phuong_phap_tncn || null } }));
      toast.ok("Đã lưu hồ sơ hộ kinh doanh.");
    } catch (err) { toast.err(`Lưu hồ sơ thất bại: ${(err as Error).message}`); }
    finally { setSaving(false); }
  }

  const set = (k: keyof Household) => (e: { target: { value: string } }) => h && setH({ ...h, [k]: e.target.value });

  return (
    <>
      <PageHead title="Hồ sơ hộ kinh doanh" desc="Thông tin này dùng để tính thuế đúng cho hộ của bạn: nhóm ngành quyết định tỷ lệ thuế, cách tính TNCN quyết định công thức." />
      <div className="grid g-12">
        <div className="card c-5">
          <div className="card-head"><h3><i className="ph-duotone ph-storefront" />Thông tin hộ</h3></div>
          {hError ? <ErrorNote message={hError} onRetry={loadHousehold} />
            : !h ? <Skeleton rows={6} height={32} />
            : (
            <form className="form" onSubmit={save}>
              <div><label htmlFor="ten">Tên hộ</label><input id="ten" type="text" value={h.ten_ho} onChange={set("ten_ho")} required /></div>
              <div><label htmlFor="mst">Mã số thuế <span className="hint">· chỉ xem</span></label><input id="mst" type="text" value={h.mst_masked ?? "Chưa có"} readOnly /></div>
              <div><label htmlFor="nganh">Nhóm ngành</label><select id="nganh" value={h.nhom_nganh} onChange={set("nhom_nganh")}>
                <option value="hang_hoa">Phân phối, cung cấp hàng hóa</option><option value="dich_vu">Dịch vụ</option>
                <option value="san_xuat_van_tai">Sản xuất, vận tải</option><option value="khac">Hoạt động khác</option></select></div>
              <div className="row2">
                <div><label htmlFor="dia">Địa bàn</label><input id="dia" type="text" value={h.dia_ban ?? ""} onChange={set("dia_ban")} /></div>
                <div><label htmlFor="ky">Kỳ kê khai</label><select id="ky" value={h.ky_ke_khai} onChange={set("ky_ke_khai")}>
                  <option value="quy">Theo quý</option><option value="thang">Theo tháng</option></select></div>
              </div>
              <div><label htmlFor="pp">Cách tính thuế TNCN {h.nam_chon_phuong_phap && <span className="hint">· chọn từ năm {h.nam_chon_phuong_phap}</span>}</label>
                <select id="pp" value={h.phuong_phap_tncn ?? ""} onChange={set("phuong_phap_tncn")}>
                  <option value="">Chưa chọn</option><option value="ty_le">(a) Tỷ lệ trên doanh thu</option>
                  <option value="thu_nhap">(b) Theo thu nhập: doanh thu − chi phí</option></select></div>
              <div className="row"><button className="btn-sm dark" type="submit" disabled={saving}>
                {saving ? <Spin /> : <i className="ph ph-floppy-disk" />}{saving ? "Đang lưu…" : "Lưu hồ sơ"}</button></div>
            </form>
          )}
        </div>

        <div className="col c-7">
          <div className="card">
            <div className="card-head"><h3><i className="ph-duotone ph-chart-bar" />Doanh thu {YEAR} theo tháng</h3>
              {sm && <span className="pill new">Ước cả năm {vnd(sm.doanh_thu_uoc_ca_nam)}</span>}</div>
            {smError ? <ErrorNote message={smError} onRetry={loadSummary} />
              : !sm ? <Skeleton rows={5} height={24} />
              : <RevenueChart monthly={sm.doanh_thu_theo_thang} />}
          </div>
          {sm && (
            <div className="card">
              <div className="card-head"><h3><i className="ph-duotone ph-notebook" />Sổ sách lũy kế</h3></div>
              <div className="tiles">
                <div className="tile"><div className="lab">Doanh thu lũy kế</div><h4 className="num">{vnd(sm.doanh_thu_luy_ke)}</h4></div>
                <div className="tile"><div className="lab">Chi phí hợp lệ lũy kế</div><h4 className="num">{vnd(sm.chi_phi_hop_le_luy_ke)}</h4></div>
                <div className={`tile ${sm.so_khoan_thieu_chung_tu ? "warn" : ""}`}>
                  <div className="lab">Chi phí thiếu chứng từ ({sm.so_khoan_thieu_chung_tu} khoản)</div>
                  <h4 className="num">{vnd(sm.chi_phi_thieu_chung_tu)}</h4></div>
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
